/* POSIX observer for F2 and F3. No retries on EINTR. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

enum { DEATH_WRITE_FAILED = 3, DEATH_UNEXPECTED_WRITE = 4 };

static int observe_death_write(int fd, const char *command, size_t length)
{
    ssize_t rc = write(fd, command, length);
    int saved_errno = rc == -1 ? errno : 0;
    printf("EDU F3 write pid=%ld rc=%zd errno=%d interrupted=%d\n",
           (long)getpid(), rc, saved_errno, saved_errno == EINTR);
    close(fd);
    return rc == -1 ? DEATH_WRITE_FAILED : DEATH_UNEXPECTED_WRITE;
}

static void on_int(int signal_number)
{
    (void)signal_number;
}

int main(int argc, char **argv)
{
    struct sigaction action = {0};
    if (argc != 3 || strlen(argv[1]) == 0 || strlen(argv[1]) > 2) {
        fputs("usage: edu_async_client DIGITS RESULT|EINTR|EAGAIN|PROCESS_DEATH\n", stderr);
        return 2;
    }
    int death = strcmp(argv[2], "PROCESS_DEATH") == 0;
    if (death && strcmp(argv[1], "10") != 0) {
        fputs("PROCESS_DEATH requires input 10\n", stderr);
        return 2;
    }
    action.sa_handler = on_int;
    if (!death && (sigemptyset(&action.sa_mask) < 0 ||
                   sigaction(SIGINT, &action, NULL) < 0)) {
        perror("sigaction");
        return 2;
    }
    int fd = open("/dev/edu", O_RDWR);
    if (fd < 0) {
        perror("open");
        return 2;
    }
    char command[4], result[16];
    int length = snprintf(command, sizeof(command), "%s\n", argv[1]);
    printf("EDU CLIENT waiting pid=%ld input=%s\n", (long)getpid(), argv[1]);
    if (fflush(stdout) == EOF) {
        close(fd);
        return 2;
    }
    if (death)
        return observe_death_write(fd, command, (size_t)length);
    ssize_t wrote = write(fd, command, (size_t)length);
    if (wrote < 0) {
        int status = errno;
        const char *name = status == EINTR ? "EINTR" : status == EAGAIN ? "EAGAIN" : NULL;
        if (name != NULL && strcmp(argv[2], name) == 0) {
            printf("EDU CLIENT %s input=%s\n", name, argv[1]);
            close(fd);
            return 0;
        }
        perror("write");
    } else if (wrote == length) {
        ssize_t got = read(fd, result, sizeof(result));
        size_t expected = strlen(argv[2]);
        if (got > 0 && (size_t)got == expected + 1 &&
            result[expected] == '\n' && memcmp(result, argv[2], expected) == 0) {
            printf("EDU CLIENT result=%s input=%s write_bytes=%zd\n",
                   argv[2], argv[1], wrote);
            close(fd);
            return 0;
        }
        fputs("EDU CLIENT unexpected result\n", stderr);
    } else {
        fputs("EDU CLIENT short write\n", stderr);
    }
    close(fd);
    return 1;
}
