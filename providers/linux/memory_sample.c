// Linux transport for a bounded MNCS byte sequence and base page size.
// No interpretation of the kernel text or decisions about available memory.
#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

int main(int argc, char **argv) {
    unsigned char bytes[4097];
    long page = sysconf(_SC_PAGESIZE);
    if (page <= 0 || argc > 2) return 2;
    int copy = argc == 2 && !strcmp(argv[1], "--copy-to-fd3");
    if (argc == 2 && !copy) return 2;
#ifdef MNCS_SAMPLE_FIXTURE
    FILE *source = stdin;
#else
    struct stat st;
    int fd = open("/proc/meminfo", O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode)) return 1;
    FILE *source = fdopen(fd, "rb");
    if (!source) return 1;
#endif
    size_t n = fread(bytes, 1, sizeof bytes, source);
    int complete = feof(source) && !ferror(source);
    if (fclose(source) || !complete || !n || n == sizeof bytes) return 1;
    if (copy && write(3, bytes, n) != (ssize_t)n) return 1;
    fputs("[{\"sequence\":{\"values\":[", stdout);
    for (size_t i = 0; i < n; i++)
        printf("%s{\"byte\":{\"value\":%u}}", i ? "," : "", (unsigned)bytes[i]);
    printf("]}},{\"integer\":{\"type\":{\"bits\":64,\"signed\":false},\"value\":%ld}}]\n", page);
    return fflush(stdout) || ferror(stdout) ? 1 : 0;
}
