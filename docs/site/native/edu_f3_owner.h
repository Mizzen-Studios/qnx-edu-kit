#ifndef EDU_F3_OWNER_H
#define EDU_F3_OWNER_H

/* Single-threaded parent only: no other child reaper, no SIGCHLD autoreap.
 * The unreaped child reserves its PID, even if it has already exited.
 * Never reconstruct a handle from pidin or a caller-supplied PID. */
#include <errno.h>
#include <signal.h>
#include <spawn.h>
#include <sys/wait.h>

struct f3_child { pid_t pid; int status; };
#define F3_CHILD_INIT {0, 0}

static inline int f3_start(struct f3_child *child, const char *path,
                           char *const argv[], char *const env[],
                           const posix_spawn_file_actions_t *actions,
                           const posix_spawnattr_t *attr)
{
    if (child->pid != 0) return EBUSY;
    pid_t pid;
    int error = posix_spawn(&pid, path, actions, attr, argv, env);
    if (!error) child->pid = pid;
    return error;
}

/* 0 collected, EAGAIN still running, anything else ownership failure.
 * After any wait error other than EINTR, poison the handle rather than
 * risk signalling a reused PID. Successful handles also cannot be reused. */
static inline int f3_collect(struct f3_child *child)
{
    if (child->pid <= 1) return EINVAL;
    pid_t waited = waitpid(child->pid, &child->status, WNOHANG);
    if (!waited) return EAGAIN;
    if (waited < 0) {
        int error = errno;
        if (error != EINTR) child->pid = -1;
        return error;
    }
    child->pid = -1;
    return 0;
}

/* Caller has checked the held write and ACK. Never signal the observer
 * through this interface; pass only the retained driver slot. */
static inline int f3_stop_driver(struct f3_child *driver)
{
    if (driver->pid <= 1) return EINVAL;
    return kill(driver->pid, SIGKILL) == 0 ? 0 : errno;
}
#endif
