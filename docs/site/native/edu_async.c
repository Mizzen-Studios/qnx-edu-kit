/* F2 candidate: separate from the accepted F1 path; QNX build/run pending. */
#include <sys/iofunc.h>
#include <sys/resmgr.h>
#include <sys/dispatch.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <pthread.h>
#include <limits.h>
#include "edu_async_queue.h"
#include <pci/pci.h>
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define MAP_BYTES 0x1000U
static volatile uint32_t *regs = MAP_FAILED;
#ifdef EDU_F3_RECOVERY
#include "edu_f3_quiescence.h"
static uint32_t f3_mmio_read(void *ctx, unsigned offset)
{
    (void)ctx;
    return offset == F3_DMA_CMD
        ? (uint32_t)*(volatile uint64_t *)(regs + offset / 4)
        : regs[offset / 4];
}

static void f3_mmio_ack(void *ctx, uint32_t mask)
{
    (void)ctx;
    regs[F3_ACK / 4] = mask;
}
#endif

#define INPUT_MAX 3U
#define RESULT_MAX 16U
#define DEADLINE_NS UINT64_C(1000000000)
#define WAKE_NS UINT64_C(100000000)

/* Dispatch owns the queue, OCBs, result snapshots and all client replies. */
static struct edu_queue queue;
static char latest[RESULT_MAX];
static size_t latest_len;
static int failed, sequence;
static int trap_once, trap_held;
static void start_next(void);
static int pulse_coid = -1, pulse_code = -1;

/* The lock serializes register launch against IST ack, and protects the
 * one-entry mailbox. No device waiting, logging or reply under this lock. */
static pthread_mutex_t irq_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t startup = PTHREAD_COND_INITIALIZER;
static int ist_started, ist_error, stopping;
static struct {
    int seq, armed, ready, error, fatal;
    uint64_t deadline;
    uint32_t result, ack;
} irq_job;

typedef struct {
    iofunc_ocb_t base; /* Must be first: library uses the standard OCB. */
    char result[RESULT_MAX];
    size_t length;
    int snapshot;
} edu_ocb_t;

static iofunc_ocb_t *edu_ocb_alloc(resmgr_context_t *ctp, iofunc_attr_t *attr)
{
    edu_ocb_t *ocb;
    (void)ctp;
    (void)attr;
    ocb = calloc(1, sizeof(*ocb));
    return ocb == NULL ? NULL : &ocb->base;
}

static void edu_ocb_free(iofunc_ocb_t *ocb)
{
    for (size_t i = 0; i < queue.count;) {
        if (queue.slots[i].ocb == ocb) {
            int was_active = i == 0 && queue.active;
            (void)edu_cancel(&queue, i);
            if (was_active && trap_held) {
                trap_held = 0;
                (void)edu_retire(&queue);
                start_next();
                continue;
            }
            if (!was_active) continue;
        }
        ++i;
    }
    free(ocb);
}

static int monotonic_ns(uint64_t *value)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) < 0)
        return errno;
    *value = (uint64_t)now.tv_sec * UINT64_C(1000000000) +
             (uint64_t)now.tv_nsec;
    return EOK;
}

static void *edu_ist(void *arg)
{
    int irq = *(const int *)arg;
    int id = InterruptAttachThread(irq, 0);
    pthread_mutex_lock(&irq_lock);
    ist_error = id < 0 ? errno : EOK;
    ist_started = 1;
    pthread_cond_signal(&startup);
    pthread_mutex_unlock(&irq_lock);
    if (id < 0) return NULL;

    for (;;) {
        uint64_t interval = WAKE_NS, now;
        int woke = 0, error = EOK, notify = 0;
        if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_INTR, NULL,
                         &interval, NULL) < 0) {
            error = errno;
        } else if (InterruptWait(0, NULL) != -1) {
            woke = 1;
        } else if (errno != ETIMEDOUT && errno != EINTR) {
            error = errno;
        }

        pthread_mutex_lock(&irq_lock);
        if (stopping) {
            pthread_mutex_unlock(&irq_lock);
            break;
        }
        int completed = 0;
        if (woke) {
            uint32_t pending = regs[0x24/4];
            completed = (pending & 1U) && !(regs[8] & 1U);
#ifdef EDU_F3_RECOVERY
            if (pending & ~UINT32_C(1)) error = EIO;
            if (!error && completed) regs[0x64/4] = 1U;
#else
            if (pending) regs[0x64/4] = pending;
#endif
            if (InterruptUnmask(0, id) < 0) error = errno;
        }
        if (error != EOK) irq_job.fatal = error;
        if (irq_job.armed) {
            if (error == EOK) {
                error = monotonic_ns(&now);
                if (error == EOK && now >= irq_job.deadline) error = ETIMEDOUT;
            }
            if (completed || error != EOK) {
                irq_job.error = error;
                irq_job.result = completed ? regs[2] : 0;
                irq_job.ack = regs[0x24/4];
                if (error == EOK && (irq_job.ack & 1U)) irq_job.error = EIO;
                irq_job.ready = 1;
                irq_job.armed = 0;
                notify = irq_job.seq;
            }
        }
        int fatal = irq_job.fatal;
        pthread_mutex_unlock(&irq_lock);
        if (notify && MsgSendPulse(pulse_coid, -1, pulse_code, notify) < 0) {
            /* No delivery means no deferred reply can be guaranteed.
             * End the service so the kernel releases every waiting client. */
            perror("EDU completion pulse");
            _Exit(EXIT_FAILURE);
        }
        if (fatal) break;
    }
    InterruptDetach(id);
    return NULL;
}

/* Never retain a resmgr context or reuse a canceled request's rcvid. */
static int same_sender(const struct edu_request *req, struct _msg_info *info)
{
    return req->rcvid > 0 && MsgInfo_r(req->rcvid, info) == EOK &&
           info->pid == req->pid && info->tid == req->tid &&
           info->scoid == req->scoid && info->coid == req->coid;
}

static void reply_error(const struct edu_request *req, int error)
{
    struct _msg_info info;
    if (same_sender(req, &info)) (void)MsgError(req->rcvid, error);
}

static void start_next(void)
{
    struct edu_request *req = edu_begin(&queue);
    if (!req) return;
    pthread_mutex_lock(&irq_lock);
    uint64_t now;
    int error = irq_job.fatal ? irq_job.fatal : monotonic_ns(&now);
    if (error == EOK && (regs[8] & 1U)) error = EBUSY;
    if (error == EOK) {
        sequence = sequence == INT_MAX ? 1 : sequence + 1;
        irq_job.seq = sequence;
        irq_job.deadline = now + DEADLINE_NS;
        irq_job.armed = 1;
        regs[0x64/4] = 0xffffffffU;
        regs[8] = 0x80U;
        regs[2] = req->input;
    }
    pthread_mutex_unlock(&irq_lock);
    if (error != EOK) {
        failed = 1;
        latest_len = 0;
        while (queue.count) {
            struct edu_request doomed = edu_retire(&queue);
            reply_error(&doomed, error);
        }
    }
}

static int completion_pulse(message_context_t *ctp, int code, unsigned flags,
                            void *handle)
{
    (void)code;
    (void)flags;
    (void)handle;
    if (ctp->rcvid != 0 || !queue.active) return 0;
    int seq = ctp->msg->pulse.value.sival_int;
    pthread_mutex_lock(&irq_lock);
    if (!irq_job.ready || irq_job.seq != seq) {
        pthread_mutex_unlock(&irq_lock);
        return 0;
    }
    int error = irq_job.error;
    uint32_t result = irq_job.result, ack = irq_job.ack;
    irq_job.ready = 0;
    pthread_mutex_unlock(&irq_lock);

    /* Step 8: withhold exactly one success reply, retaining the same
     * reservation so unblock (or OCB teardown) can recover it. */
    struct _msg_info info;
    const struct edu_request *front = &queue.slots[0];
    if (error == EOK && trap_once && same_sender(front, &info) &&
        !(info.flags & _NTO_MI_UNBLOCK_REQ)) {
        trap_once = 0;
        trap_held = 1;
        printf("EDU ASYNC trap missing MsgReply seq=%d result=%" PRIu32
               " ack=%08" PRIx32 "\n", seq, result, ack);
        return 0;
    }

    struct edu_request req = edu_retire(&queue);
    if (error != EOK) {
        failed = 1;
        latest_len = 0;
        fprintf(stderr, "EDU ASYNC error seq=%d errno=%d\n", seq, error);
        reply_error(&req, error);
        while (queue.count) {
            struct edu_request doomed = edu_retire(&queue);
            reply_error(&doomed, EIO);
        }
        return 0;
    }
    printf("EDU ASYNC IRQ pulse seq=%d result=%" PRIu32 " ack=%08" PRIx32 "\n",
           seq, result, ack);
    if (same_sender(&req, &info)) {
        if (info.flags & _NTO_MI_UNBLOCK_REQ) {
            (void)MsgError(req.rcvid, EINTR);
        } else if (MsgReply(req.rcvid, (long)req.bytes, NULL, 0) == 0) {
            edu_ocb_t *ocb = req.ocb;
            latest_len = (size_t)snprintf(latest, sizeof(latest), "%" PRIu32 "\n", result);
            memcpy(ocb->result, latest, latest_len);
            ocb->length = latest_len;
            ocb->snapshot = 1;
            ocb->base.offset = 0;
            ocb->base.attr->flags |= IOFUNC_ATTR_MTIME | IOFUNC_ATTR_CTIME;
        }
    }
    start_next();
    return 0;
}

static int edu_unblock(resmgr_context_t *ctp, io_pulse_t *msg, iofunc_ocb_t *base)
{
    int status = iofunc_unblock_default(ctp, msg, base);
    if (status != _RESMGR_DEFAULT) return status;
    int rcvid = ctp->rcvid;
    for (size_t i = 0; i < queue.count; ++i) {
        const struct edu_request *req = &queue.slots[i];
        struct _msg_info info;
        if (req->rcvid == rcvid && req->ocb == base && same_sender(req, &info) &&
            (info.flags & _NTO_MI_UNBLOCK_REQ)) {
            (void)edu_cancel(&queue, i);
            (void)MsgError(rcvid, EINTR);
            printf("EDU ASYNC unblock active=%d held=%d\n",
                   i == 0 && queue.active, i == 0 && trap_held);
            if (i == 0 && trap_held) {
                trap_held = 0;
                (void)edu_retire(&queue);
                start_next();
            }
            return _RESMGR_NOREPLY;
        }
    }
    return _RESMGR_NOREPLY;
}

/* Exactly one complete command per write: 1-2 ASCII digits, optional LF.
 * Split commands are not buffered; each write is an independent transaction. */
static int parse_command(const char *input, size_t length, unsigned *value)
{
    unsigned n = 0;
    if (length != 0 && input[length - 1] == '\n')
        --length;
    if (length == 0 || length > 2)
        return EINVAL;
    for (size_t i = 0; i < length; ++i) {
        if (input[i] < '0' || input[i] > '9')
            return EINVAL;
        n = n * 10U + (unsigned)(input[i] - '0');
    }
    if (n > 12)
        return ERANGE;
    *value = n;
    return EOK;
}

static int edu_write(resmgr_context_t *ctp, io_write_t *msg, iofunc_ocb_t *base)
{
    char input[INPUT_MAX];
    uint64_t requested;
    unsigned value;
    ssize_t received;
    int nonblock, error;
    error = iofunc_write_verify(ctp, msg, base, &nonblock);
    if (error != EOK)
        return error;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    requested = _IO_WRITE_GET_NBYTES(msg);
    if (requested == 0) {
        _IO_SET_WRITE_NBYTES(ctp, 0);
        return _RESMGR_NPARTS(0);
    }
    if (requested > INPUT_MAX)
        return EMSGSIZE;
    received = resmgr_msgread(ctp, input, (size_t)requested, sizeof(msg->i));
    if (received < 0)
        return errno;
    if ((uint64_t)received != requested)
        return EBADMSG;
    error = parse_command(input, (size_t)requested, &value);
    if (error != EOK)
        return error;
    if (nonblock) return EAGAIN;
    if (failed) return EIO;
    /* The deferred reply must correspond to a standalone write. */
    if (ctp->rcvid <= 0 || (msg->i.combine_len & _IO_COMBINE_FLAG)) return ENOSYS;
    error = edu_enqueue(&queue, (struct edu_request){
        .rcvid = ctp->rcvid, .pid = ctp->info.pid, .tid = ctp->info.tid,
        .scoid = ctp->info.scoid, .coid = ctp->info.coid, .ocb = base,
        .input = value, .bytes = (size_t)requested,
    });
    if (error != EOK) return error;
    if (trap_held) printf("EDU ASYNC queued depth=%zu\n", queue.count);
    start_next();
    return _RESMGR_NOREPLY;
}

static int edu_read(resmgr_context_t *ctp, io_read_t *msg, iofunc_ocb_t *base)
{
    edu_ocb_t *ocb = (edu_ocb_t *)base;
    uint64_t requested;
    size_t offset, count;
    int error = iofunc_read_verify(ctp, msg, base, NULL);
    if (error != EOK)
        return error;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    requested = _IO_READ_GET_NBYTES(msg);
    _IO_SET_READ_NBYTES(ctp, 0);
    if (requested == 0)
        return _RESMGR_NPARTS(0);
    if (!ocb->snapshot) {
        if (failed)
            return EIO;
        if (latest_len == 0)
            return EAGAIN;
        memcpy(ocb->result, latest, latest_len);
        ocb->length = latest_len;
        ocb->snapshot = 1;
    }
    if (base->offset < 0)
        return EINVAL;
    if ((uint64_t)base->offset >= ocb->length)
        return _RESMGR_NPARTS(0);
    offset = (size_t)base->offset;
    count = ocb->length - offset;
    if (requested < count)
        count = (size_t)requested;
    SETIOV(ctp->iov, ocb->result + offset, count);
    _IO_SET_READ_NBYTES(ctp, count);
    base->offset += (off_t)count;
    base->attr->flags |= IOFUNC_ATTR_ATIME;
    return _RESMGR_NPARTS(1);
}

int main(int argc, char **argv)
{
    int pci_line = 0;
    for (int i = 1; i < argc; ++i) {
        if (!pci_line && strcmp(argv[i], "--pci-line") == 0)
            pci_line = 1;
        else if (!trap_once && strcmp(argv[i], "--lesson-missing-reply") == 0)
            trap_once = 1;
        else {
            fputs("usage: edu_async [--pci-line] [--lesson-missing-reply]\n", stderr);
            return EXIT_FAILURE;
        }
    }
    pci_err_t error = PCI_ERR_OK;
    pci_devhdl_t device = NULL;
    pci_ba_t bars[6] = {0};
    int_t count = 6;
    int rc = EXIT_FAILURE, attach_id = -1, chid = -1;
    pthread_t ist;
    int worker_created = 0, irq_number;
    dispatch_t *dispatch = NULL;
    dispatch_context_t *context = NULL;
    resmgr_attr_t config = {0};
    resmgr_connect_funcs_t connect_funcs;
    resmgr_io_funcs_t io_funcs;
    iofunc_attr_t attr;
    iofunc_mount_t mount;
    iofunc_funcs_t mount_funcs = {
        .nfuncs = _IOFUNC_NFUNCS,
        .ocb_calloc = edu_ocb_alloc,
        .ocb_free = edu_ocb_free
    };
    setvbuf(stdout, NULL, _IONBF, 0);
    /* PCI setup on main; the separate IST needs interrupt ability. */
    if (ThreadCtl(_NTO_TCTL_IO_LEVEL,
                  (void *)(uintptr_t)_NTO_IO_LEVEL_1) < 0) {
        perror("ThreadCtl(IO_LEVEL_1)");
        return rc;
    }
    pci_bdf_t bdf = pci_device_find(0, 0x1234, 0x11e8, PCI_CCODE_ANY);
    if (bdf == PCI_BDF_NONE) {
        fputs("EDU absent\n", stderr);
        goto done;
    }
    device = pci_device_attach(bdf, pci_attachFlags_e_EXCLUSIVE, &error);
    if (device == NULL)
        goto pci_error;
    error = pci_device_read_ba(device, &count, bars, pci_reqType_e_UNSPECIFIED);
    if (error != PCI_ERR_OK)
        goto pci_error;
    if (count < 0 || count > 6)
        goto done;
    for (int i = 0; i < count; ++i) {
        if (bars[i].bar_num == 0 && bars[i].type == pci_asType_e_MEM &&
            bars[i].size >= MAP_BYTES) {
            regs = mmap_device_memory(NULL, MAP_BYTES,
                       PROT_READ | PROT_WRITE | PROT_NOCACHE, 0, bars[i].addr);
            break;
        }
    }
    if (regs == MAP_FAILED) {
        perror("EDU BAR0 mapping");
        goto done;
    }
    if (regs[0] != UINT32_C(0x010000ed)) {
        fputs("Unexpected EDU identification\n", stderr);
        goto done;
    }
    pci_irq_t irq = -1;
    count = 1;
    error = pci_device_read_irq(device, &count, &irq);
    if (error != PCI_ERR_OK || count != 1 || irq < 0) goto pci_error;
    /* Read-only opt-in for the stock x86 legacy PIC; no routing writes. */
    uint8_t config_line = 0, config_pin = 0;
    error = pci_device_cfg_rd8(bdf, 0x3c, &config_line);
    if (error != PCI_ERR_OK) goto pci_error;
    error = pci_device_cfg_rd8(bdf, 0x3d, &config_pin);
    if (error != PCI_ERR_OK) goto pci_error;
    printf("EDU IRQ metadata api=%d config=%u pin=%u mode=%s\n",
           irq, config_line, config_pin, pci_line ? "pci-line" : "pci-api");
    if (pci_line) {
        if (config_line == 0 || config_line >= 16 || config_pin == 0 || config_pin > 4)
            goto done; /* Reject invalid legacy metadata; never guess or rewrite. */
        irq = config_line;
    }
#ifdef EDU_F3_RECOVERY
    struct f3_sample before, after;
    int quiet = f3_quiesce(NULL, f3_mmio_read, f3_mmio_ack, &before, &after);
    printf("EDU F3 QUIESCENCE pid=%ld before=%08" PRIx32 ",%08" PRIx32 ",%08" PRIx32
           " after=%08" PRIx32 ",%08" PRIx32 ",%08" PRIx32 " ok=%d\n",
           (long)getpid(), before.status, before.dma, before.pending,
           after.status, after.dma, after.pending, quiet);
    if (!quiet) goto done;
#else
    regs[0x64/4] = 0xffffffffU;
#endif
    chid = ChannelCreate(_NTO_CHF_UNBLOCK | _NTO_CHF_DISCONNECT);
    if (chid < 0) {
        perror("ChannelCreate");
        goto done;
    }
    dispatch = dispatch_create_channel(chid, 0);
    if (dispatch == NULL) {
        perror("dispatch_create_channel");
        goto done;
    }
    pulse_code = pulse_attach(dispatch, MSG_FLAG_ALLOC_PULSE, 0, completion_pulse, NULL);
    if (pulse_code < 0) {
        perror("pulse_attach");
        goto done;
    }
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs,
                     _RESMGR_IO_NFUNCS, &io_funcs);
    io_funcs.read = edu_read;
    io_funcs.write = edu_write;
    io_funcs.unblock = edu_unblock;
    iofunc_attr_init(&attr, S_IFCHR | 0660, NULL, NULL);
    attr.uid = geteuid();
    attr.gid = getegid();
    if (iofunc_mount_init(&mount, sizeof(mount)) < 0) {
        perror("iofunc_mount_init");
        goto done;
    }
    mount.funcs = &mount_funcs;
    attr.mount = &mount;
    config.nparts_max = 1;
    config.msg_max_size = 2048;
#ifndef EDU_F3_RECOVERY
    attach_id = resmgr_attach(dispatch, &config, "/dev/edu", _FTYPE_ANY, 0,
                              &connect_funcs, &io_funcs, &attr);
    if (attach_id < 0) {
        perror("resmgr_attach");
        goto done;
    }
#endif
#ifndef EDU_F3_RECOVERY
    context = dispatch_context_alloc(dispatch);
    if (context == NULL) {
        perror("dispatch_context_alloc");
        goto done;
    }
#endif
    pulse_coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
    if (pulse_coid < 0) {
        perror("ConnectAttach");
        goto done;
    }
    irq_number = irq;
    int thread_error = pthread_create(&ist, NULL, edu_ist, &irq_number);
    if (thread_error) {
        fprintf(stderr, "EDU IST pthread_create: %s\n", strerror(thread_error));
        goto done;
    }
    worker_created = 1;
    pthread_mutex_lock(&irq_lock);
    while (!ist_started) pthread_cond_wait(&startup, &irq_lock);
    thread_error = ist_error;
    pthread_mutex_unlock(&irq_lock);
    if (thread_error) {
        fprintf(stderr, "EDU IST InterruptAttachThread: %s\n", strerror(thread_error));
        goto done;
    }
#ifdef EDU_F3_RECOVERY
    attach_id = resmgr_attach(dispatch, &config, "/dev/edu", _FTYPE_ANY, 0,
                              &connect_funcs, &io_funcs, &attr);
    if (attach_id < 0) {
        perror("resmgr_attach");
        goto done;
    }
    context = dispatch_context_alloc(dispatch);
    if (!context) {
        perror("dispatch_context_alloc");
        goto done;
    }
#endif
    printf("EDU ASYNC ready irq=%d capacity=%u\n", irq_number, EDU_QUEUE_CAPACITY);
    for (;;) {
        dispatch_context_t *next = dispatch_block(context);
        if (next == NULL) {
            if (errno == EINTR)
                continue;
            perror("dispatch_block");
            break;
        }
        context = next;
        dispatch_handler(context);
    }
    goto done;
pci_error:
    fprintf(stderr, "EDU PCI: %s\n", pci_strerror(error));
done:
    if (worker_created) {
        pthread_mutex_lock(&irq_lock);
        stopping = 1;
        pthread_mutex_unlock(&irq_lock);
        pthread_join(ist, NULL);
    }
    while (queue.count) {
        struct edu_request doomed = edu_retire(&queue);
        reply_error(&doomed, EIO);
    }
    if (pulse_coid >= 0) ConnectDetach(pulse_coid);
    if (attach_id >= 0)
        resmgr_detach(dispatch, attach_id, _RESMGR_DETACH_ALL);
    if (context != NULL)
        dispatch_context_free(context);
    if (dispatch != NULL)
        dispatch_destroy(dispatch); /* Also destroys chid. */
    else if (chid >= 0)
        ChannelDestroy(chid);
#ifndef EDU_F3_RECOVERY
    if (regs != MAP_FAILED) regs[0x64/4] = 0xffffffffU;
#endif
    if (regs != MAP_FAILED)
        munmap((void *)regs, MAP_BYTES);
    if (device != NULL)
        pci_device_detach(device);
    if (ThreadCtl(_NTO_TCTL_IO_LEVEL,
                  (void *)(uintptr_t)_NTO_IO_LEVEL_NONE) < 0)
        perror("ThreadCtl(IO_LEVEL_NONE)");
    return rc;
}
