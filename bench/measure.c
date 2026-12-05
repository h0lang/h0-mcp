#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc < 2) return 125;
    struct timespec start, end;
    if (clock_gettime(CLOCK_MONOTONIC, &start) != 0) {
        perror("measure clock start"); return 125;
    }
    pid_t child = vfork();
    if (child < 0) { perror("measure vfork"); return 125; }
    if (child == 0) { execvp(argv[1], argv + 1); _exit(127); }
    int status = 0;
    struct rusage usage = {0};
    pid_t waited;
    do { waited = wait4(child, &status, 0, &usage); } while (waited < 0 && errno == EINTR);
    if (waited != child) { perror("measure wait4"); return 125; }
    if (clock_gettime(CLOCK_MONOTONIC, &end) != 0) {
        perror("measure clock end"); return 125;
    }
    int rc;
    if (WIFEXITED(status)) rc = WEXITSTATUS(status);
    else if (WIFSIGNALED(status)) rc = 128 + WTERMSIG(status);
    else { fputs("measure unexpected wait status\n", stderr); return 125; }
    int64_t elapsed = (int64_t)(end.tv_sec - start.tv_sec) * 1000000000LL
                      + (int64_t)end.tv_nsec - start.tv_nsec;
    if (elapsed < 0 || usage.ru_maxrss < 0) return 125;
    fprintf(stderr, "H0_WAIT4_SAMPLE\t{\"wall_ns\":%lld,\"peak_rss_KiB\":%ld,\"exit_code\":%d}\n",
            (long long)elapsed, usage.ru_maxrss, rc);
    return rc;
}
