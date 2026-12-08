/* SYNTHETIC_HOST only: route /dev/edu to an inherited host pipe.
 * No write wrapper: both return values and errno come from Linux write().
 */
#include <assert.h>
#include <fcntl.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int __wrap_open(const char *path, int flags, ...)
{
    assert(strcmp(path, "/dev/edu") == 0 && flags == O_RDWR);
    assert(signal(SIGPIPE, SIG_IGN) != SIG_ERR);
    const char *fd = getenv("EDU_F3_TEST_PIPE");
    assert(fd != NULL);
    return atoi(fd);
}

ssize_t __wrap_read(int fd, void *buf, size_t length)
{
    (void)fd;
    (void)buf;
    (void)length;
    abort(); /* PROCESS_DEATH must never attempt a read. */
}
