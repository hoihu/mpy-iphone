#include "render.h"
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

typedef struct { char name[32]; uint32_t type, a, b, c; uint64_t off, size; } Ent;
static const uint8_t *pak;
static uint32_t count;

int pak_open(const char *path) {
    int fd = open(path, O_RDONLY);
    struct stat st;
    if (fd < 0 || fstat(fd, &st)) return -1;
    pak = mmap(NULL, st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);
    close(fd);
    if (pak == MAP_FAILED || memcmp(pak, "PYR1", 4)) return -1;
    memcpy(&count, pak + 4, 4);
    return 0;
}

const void *pak_find(const char *name, int *a, int *b, int *c, size_t *size) {
    const Ent *e = (const Ent *)(pak + 16);
    for (uint32_t i = 0; i < count; i++) if (!strncmp(e[i].name, name, 32)) {
        if (a) *a = e[i].a;
        if (b) *b = e[i].b;
        if (c) *c = e[i].c;
        if (size) *size = e[i].size;
        return pak + e[i].off;
    }
    return NULL;
}
