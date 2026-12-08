/* Opt-in QNX target experiment, not an F1/F2 driver or production policy. */
#ifndef __QNXNTO__
#error "Use the host order test; this adapter requires QNX."
#endif
#if !defined(EDU_F4_BAR0) || !defined(EDU_F4_IRQ) || !defined(EDU_F4_IDENTITY)
#error "Bind BAR0, IRQ and dedicated numeric UID/GID to an approved stock fixture."
#endif

#include <sys/dispatch.h>
#include <sys/iofunc.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/procmgr.h>
#include <sys/resmgr.h>
#include <sys/stat.h>
#include <grp.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include "edu_f4_flow.h"

#define NODE "/dev/edu-f4-lesson"
#define PAGE_BYTES UINT64_C(4096)
#define BAR ((uint64_t)EDU_F4_BAR0)
#define IRQ ((uint64_t)EDU_F4_IRQ)
#define RUN_ID ((uint64_t)EDU_F4_IDENTITY)
#define ALLOW (PROCMGR_AOP_ALLOW | PROCMGR_AOP_LOCK)
#define DENY (PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK)
#define ROOT PROCMGR_ADN_ROOT
#define USER PROCMGR_ADN_NONROOT
#define RANGE (ALLOW | PROCMGR_AOP_SUBRANGE)

_Static_assert(BAR > 0 && BAR % PAGE_BYTES == 0 &&
               BAR <= INT64_MAX - 2 * PAGE_BYTES, "Invalid two-page BAR fixture");
_Static_assert(IRQ > 0 && IRQ < 256, "Expected stock x86 IRQ line");
_Static_assert(RUN_ID > 0 && RUN_ID < 65535, "Expected dedicated non-root UID/GID");

struct f4_context {
    dispatch_t *dpp;
    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_attr_t attr;
    int attach_id;
};

static int seal(int wrong)
{
    /* PATHSPACE has no subrange. Allow only for bootstrap, or deny it
     * immediately in the trap. EOL denies/locks unlisted unlocked abilities. */
    return procmgr_ability(0,
        ROOT | (wrong ? DENY : ALLOW) | PROCMGR_AID_PATHSPACE,
        USER | DENY | PROCMGR_AID_PATHSPACE,
        ROOT | RANGE | PROCMGR_AID_SETGID, RUN_ID, RUN_ID,
        ROOT | RANGE | PROCMGR_AID_SETUID, RUN_ID, RUN_ID,
        USER | RANGE | PROCMGR_AID_IO, UINT64_C(0), UINT64_C(0),
        USER | RANGE | PROCMGR_AID_MEM_PHYS, BAR, BAR + PAGE_BYTES - 1,
        USER | RANGE | PROCMGR_AID_INTERRUPT, IRQ, IRQ,
        ROOT | USER | DENY | PROCMGR_AID_EOL);
}

static int drop_identity(void)
{
    /* setgroups with no members, then primary GID, then UID. QNX setuid
     * with SETUID changes the real, effective and saved IDs. */
    if (setgroups(0, NULL) < 0 || setgid((gid_t)RUN_ID) < 0 ||
        setuid((uid_t)RUN_ID) < 0)
        return errno;
    if (getuid() != RUN_ID || geteuid() != RUN_ID ||
        getgid() != RUN_ID || getegid() != RUN_ID ||
        getgroups(0, NULL) != 0)
        return EIO;
    return 0;
}

static int read_bar(int outside)
{
    uint64_t phys = outside ? BAR + PAGE_BYTES : BAR;
    void *page = mmap(NULL, PAGE_BYTES, PROT_READ | PROT_NOCACHE,
                      MAP_PHYS | MAP_SHARED, NOFD, (off_t)phys);
    if (page == MAP_FAILED) return errno;
    /* Never dereference a mapping that should have been denied. */
    int result = outside ? 0 :
        (*(const volatile uint32_t *)page == UINT32_C(0x010000ed) ? 0 : ENODEV);
    if (munmap(page, PAGE_BYTES) < 0) {
        perror("munmap");
        return EIO; /* never mistake cleanup errno for a denied mmap */
    }
    return result;
}

static int do_step(void *opaque, enum f4_step step, int wrong)
{
    struct f4_context *ctx = opaque;
    int error;
    const char *label;
    switch (step) {
    case F4_SEAL: label = "ability_seal"; error = seal(wrong); break;
    case F4_ATTACH:
        label = "resmgr_attach";
        ctx->attach_id = resmgr_attach(ctx->dpp, NULL, NODE, _FTYPE_ANY, 0,
                                       &ctx->connect, &ctx->io, &ctx->attr);
        error = ctx->attach_id < 0 ? errno : 0;
        break;
    case F4_DROP: label = "credential_drop"; error = drop_identity(); break;
    case F4_IO:
        label = "thread_io_level_1";
        error = ThreadCtl(_NTO_TCTL_IO_LEVEL,
                          (void *)(uintptr_t)_NTO_IO_LEVEL_1) < 0 ? errno : 0;
        if (!error && ThreadCtl(_NTO_TCTL_IO_LEVEL,
                                 (void *)(uintptr_t)_NTO_IO_LEVEL_NONE) < 0) {
            label = "thread_io_level_none";
            error = errno;
        }
        break;
    case F4_MAP: label = "bar0_page"; error = read_bar(0); break;
    case F4_DENIED_MAP: label = "adjacent_page"; error = read_bar(1); break;
    case F4_OBSERVE:
        /* Registration only: no client I/O. An independent serial observer
         * captures pidin while this process stays alive as non-root. */
        printf("EDU F4 OBSERVE pid=%ld uid=%lu euid=%lu gid=%lu egid=%lu\n",
               (long)getpid(), (unsigned long)getuid(),
               (unsigned long)geteuid(), (unsigned long)getgid(),
               (unsigned long)getegid());
        return sleep(5) == 0 ? 0 : EINTR;
    default: return EINVAL;
    }
    printf("EDU F4 %s errno=%d\n", label, error);
    return error;
}

int main(int argc, char **argv)
{
    if (argc != 2 || (strcmp(argv[1], "--wrong-order") &&
                      strcmp(argv[1], "--correct-order"))) return 2;
    if (getuid() != 0 || geteuid() != 0 ||
        sysconf(_SC_PAGESIZE) != (long)PAGE_BYTES) return 2;
    if ((uint64_t)(off_t)(BAR + PAGE_BYTES) != BAR + PAGE_BYTES)
        return 2;
    struct stat existing;
    if (lstat(NODE, &existing) == 0 || errno != ENOENT) {
        fputs("EDU F4 preflight: lesson node is present or not observable\n", stderr);
        return 2;
    }
    setvbuf(stdout, NULL, _IONBF, 0);
    printf("EDU F4 BEGIN mode=%s bar=%#llx irq=%llu run_id=%llu\n", argv[1],
           (unsigned long long)BAR, (unsigned long long)IRQ,
           (unsigned long long)RUN_ID);
    struct f4_context ctx = {.attach_id = -1};
    ctx.dpp = dispatch_create();
    if (!ctx.dpp) { perror("dispatch_create"); return 2; }
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &ctx.connect, _RESMGR_IO_NFUNCS, &ctx.io);
    iofunc_attr_init(&ctx.attr, S_IFCHR, NULL, NULL);
    ctx.attr.uid = RUN_ID;
    ctx.attr.gid = RUN_ID;
    int result = f4_run(do_step, &ctx, !strcmp(argv[1], "--wrong-order"));
    if (ctx.attach_id >= 0 &&
        resmgr_detach(ctx.dpp, ctx.attach_id, _RESMGR_DETACH_ALL) < 0) {
        perror("resmgr_detach");
        result = 2;
    }
    if (dispatch_destroy(ctx.dpp) < 0) { perror("dispatch_destroy"); result = 2; }
    printf("EDU F4 END result=%d\n", result);
    return result;
}
