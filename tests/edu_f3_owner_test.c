#define _POSIX_C_SOURCE 200809L
#include "edu_f3_owner.h"
#include <assert.h>
#include <time.h>
#include <unistd.h>

extern char **environ;
static int collect(struct f3_child *child)
{
    int error;
    do {
        error = f3_collect(child);
        if (error == EAGAIN) nanosleep(&(struct timespec){0, 1000000}, NULL);
    } while (error == EINTR || error == EAGAIN);
    return error;
}

int main(void)
{
    struct f3_child child = F3_CHILD_INIT, never = F3_CHILD_INIT;
    char *const sleep_args[] = {"sleep", "30", NULL};
    char *const exit_args[] = {"sh", "-c", "exit 3", NULL};
    assert(f3_stop_driver(&never) == EINVAL);
    assert(f3_start(&child, "/bin/sleep", sleep_args, environ, NULL, NULL) == 0);
    assert(f3_start(&child, "/bin/sleep", sleep_args, environ, NULL, NULL) == EBUSY);
    assert(f3_collect(&child) == EAGAIN);
    assert(f3_stop_driver(&child) == 0);
    assert(collect(&child) == 0);
    assert(WIFSIGNALED(child.status) && WTERMSIG(child.status) == SIGKILL);
    assert(f3_stop_driver(&child) == EINVAL);
    assert(f3_start(&child, "/bin/sleep", sleep_args, environ, NULL, NULL) == EBUSY);
    assert(f3_start(&never, "/bin/sh", exit_args, environ, NULL, NULL) == 0);
    assert(collect(&never) == 0);
    assert(WIFEXITED(never.status) && WEXITSTATUS(never.status) == 3);
}
