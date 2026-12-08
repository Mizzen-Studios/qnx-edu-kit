/* Small POSIX observer for the F2 native checklist. No retries on EINTR. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static void on_int(int signal_number)
{
    (void)signal_number;
}

int main(int argc, char **argv)
{
    struct sigaction action = {0};
    if (argc != 3 || strlen(argv[1]) == 0 || strlen(argv[1]) > 2) {
        fputs("usage: edu_async_client DIGITS RESULT|EINTR|EAGAIN\n", stderr);
        return 2;
    }
    action.sa_handler = on_int;
    if (sigemptyset(&action.sa_mask) < 0 || sigaction(SIGINT, &action, NULL) < 0) {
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
    fflush(stdout);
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
