/* Guest-side child custody for the F3 controller. No admission or PCI work.
 * Run only in a fresh private staging directory under an admitted controller.
 * The controller must validate observations before advancing this protocol. */
#define _POSIX_C_SOURCE 200809L
#include "edu_f3_owner.h"
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

static long long ms(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) < 0) return -1;
    return 1000LL * now.tv_sec + now.tv_nsec / 1000000;
}

static int start(struct f3_child *child, char *const args[], const char *log)
{
    posix_spawn_file_actions_t actions;
    int error = posix_spawn_file_actions_init(&actions);
    if (error) return error;
    error = posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, log,
                                             O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (!error) error = posix_spawn_file_actions_adddup2(&actions, STDOUT_FILENO, STDERR_FILENO);
    if (!error) error = posix_spawn_file_actions_addopen(&actions, STDIN_FILENO, "/dev/null", O_RDONLY, 0);
    posix_spawnattr_t attr;
    if (!error) {
        error = posix_spawnattr_init(&attr);
        if (!error) {
            sigset_t defaults;
            if (sigemptyset(&defaults) < 0 || sigaddset(&defaults, SIGPIPE) < 0)
                error = errno;
            if (!error) error = posix_spawnattr_setsigdefault(&attr, &defaults);
            if (!error) error = posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETSIGDEF);
            if (!error) error = f3_start(child, args[0], args, environ, &actions, &attr);
            posix_spawnattr_destroy(&attr);
        }
    }
    posix_spawn_file_actions_destroy(&actions);
    return error;
}

static int wait_child(struct f3_child *child, long long end)
{
    long long now;
    while ((now = ms()) >= 0 && now < end) {
        int error = f3_collect(child);
        if (error != EINTR && error != EAGAIN) return error;
        nanosleep(&(struct timespec){0, 1000000}, NULL);
    }
    return ETIMEDOUT;
}

static int take(char *line, size_t len, long long end)
{
    long long now;
    size_t i = 0;
    while (i + 1 < len && (now = ms()) >= 0 && now < end) {
        struct pollfd p = {STDIN_FILENO, POLLIN, 0};
        int rc = poll(&p, 1, (int)(end - now));
        if (rc < 0 && errno == EINTR) continue;
        if (rc <= 0 || !(p.revents & POLLIN)) return 0;
        if (read(STDIN_FILENO, line + i, 1) != 1) return 0;
        if (line[i] == '\n') {
            line[i] = 0;
            return 1;
        }
        if (line[i] < ' ' || line[i] > '~') return 0;
        ++i;
    }
    return 0;
}

/* Keep the real wait outcome independently of the live reply transport. */
static int record(FILE *receipt, const char *row)
{
    return fputs(row, receipt) == EOF || fflush(receipt) == EOF ||
           fsync(fileno(receipt)) < 0 ? EIO : 0;
}

static void outcome(int status, const char **kind, int *code)
{
    if (WIFEXITED(status)) {
        *kind = "exit";
        *code = WEXITSTATUS(status);
    } else if (WIFSIGNALED(status)) {
        *kind = "signal";
        *code = WTERMSIG(status);
    }
}

static int finish(struct f3_child *child, long long end, int stop,
                  const char **kind, int *code, int *send_errno)
{
    if (stop) *send_errno = f3_stop_driver(child);
    int error = wait_child(child, end);
    if (error) return error;
    outcome(child->status, kind, code);
    if (stop && *send_errno && *send_errno != ESRCH) return *send_errno;
    return stop && (!WIFSIGNALED(child->status) || *code != SIGKILL) ? EIO : 0;
}

static int record_cleanup(FILE *receipt, const char *step, struct f3_child *child,
                          int stop, long long deadline)
{
    if (child->pid <= 1) return 0;
    pid_t pid = child->pid;
    int code = 0, send_errno = 0;
    const char *kind = "unconfirmed";
    int error = finish(child, deadline, stop, &kind, &code, &send_errno);
    char row[160];
    snprintf(row, sizeof(row),
             "EDU F3 OWNER step=%s pid=%ld kind=%s code=%d errno=%d send_errno=%d\n",
             step, (long)pid, kind, code, error, send_errno);
    int saved = record(receipt, row);
    return error || saved;
}

int main(int argc, char **argv)
{
    if (argc != 2 || strcmp(argv[1], "--owned-f3")) return 2;
    struct sigaction action = {.sa_handler = SIG_DFL};
    if (sigemptyset(&action.sa_mask) < 0 || sigaction(SIGCHLD, &action, NULL) < 0) return 2;
    action.sa_handler = SIG_IGN;
    if (sigaction(SIGPIPE, &action, NULL) < 0) return 2;
    struct f3_child old = F3_CHILD_INIT, writer = F3_CHILD_INIT;
    struct f3_child replacement = F3_CHILD_INIT, reader = F3_CHILD_INIT;
    char *const trap[] = {"./edu_async", "--pci-line", "--lesson-missing-reply", NULL};
    char *const normal[] = {"./edu_async", "--pci-line", NULL};
    char *const death[] = {"./edu_async_client", "10", "PROCESS_DEATH", NULL};
    char *const success[] = {"./edu_async_client", "10", "3628800", NULL};
    const char *steps[] = {"start-trap", "start-observer", "stop-trap",
                           "collect-observer", "start-replacement", "start-reader",
                           "collect-reader", "stop-replacement"};
    struct f3_child *slots[] = {&old, &writer, &old, &writer, &replacement, &reader,
                                &reader, &replacement};
    char *const *commands[] = {trap, death, NULL, NULL, normal, success, NULL, NULL};
    const char *logs[] = {"old.log", "writer.log", NULL, NULL, "new.log", "reader.log"};
    if (setvbuf(stdout, NULL, _IONBF, 0)) return 2;
    long long begin = ms();
    if (begin < 0) return 2;
    long long end = begin + 120000;
    int fd = open("owner.log", O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (fd < 0) return 2;
    FILE *receipt = fdopen(fd, "w");
    if (!receipt) { close(fd); return 2; }
    int receipt_failed = 0;
    for (unsigned i = 0; i < sizeof(steps) / sizeof(*steps); ++i) {
        char line[32];
        if (!take(line, sizeof(line), end) || strcmp(line, steps[i])) break;
        struct f3_child *slot = slots[i];
        long long deadline = ms();
        if (deadline < 0 || deadline >= end) break;
        deadline += 15000;
        if (deadline > end) deadline = end;
        int error = 0, code = 0, send_errno = 0;
        pid_t pid = slot->pid;
        const char *kind = "spawn";
        if (commands[i]) {
            error = start(slot, commands[i], logs[i]);
            pid = slot->pid;
        } else {
            int stop = i == 2 || i == 7;
            kind = "unconfirmed";
            error = finish(slot, deadline, stop, &kind, &code, &send_errno);
            if (!error && !stop && (!WIFEXITED(slot->status) || code != (i == 3 ? 3 : 0)))
                error = EIO;
        }
        char row[160], journal[192];
        snprintf(row, sizeof(row), "EDU F3 OWNER step=%s pid=%ld kind=%s code=%d errno=%d",
                 steps[i], (long)pid, kind, code, error);
        snprintf(journal, sizeof(journal), "%s send_errno=%d\n", row, send_errno);
        if (record(receipt, journal)) { receipt_failed = 1; break; }
        if (printf("%s\n", row) < 0 || error) break;
        if (i == 7) return fclose(receipt) == 0 ? 0 : 5;
    }
    fputs("EDU F3 OWNER abort\n", stderr);
    receipt_failed |= record(receipt, "EDU F3 OWNER abort\n") != 0;
    /* Never kill either observer. If they do not finish after stopping the
     * driver, the outer controller must stop the disposable guest. */
    long long abort = ms();
    int cleanup = abort < 0;
    if (abort >= 0) {
        abort += 30000;
        cleanup |= record_cleanup(receipt, "abort-trap", &old, 1, abort);
        cleanup |= record_cleanup(receipt, "abort-replacement", &replacement, 1, abort);
        cleanup |= record_cleanup(receipt, "abort-observer", &writer, 0, abort);
        cleanup |= record_cleanup(receipt, "abort-reader", &reader, 0, abort);
    }
    if (cleanup || receipt_failed)
        record(receipt, "EDU F3 OWNER cleanup or receipt unconfirmed\n");
    cleanup |= fclose(receipt) != 0 || receipt_failed;
    if (cleanup) fputs("EDU F3 OWNER cleanup unconfirmed\n", stderr);
    return cleanup ? 5 : 2;
}
