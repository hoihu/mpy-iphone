// The packs: everything baked, mapped into memory. Two files at most: the
// large one, and a small one beside it (more.pak) that changes more often.
#include "render.h"
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

typedef struct { char name[32]; uint32_t type, a, b, c; uint64_t off, size; } Ent;
static const uint8_t *pak[2];
static uint32_t count[2];
static int npak;

int pak_open(const char *path) {
    int fd = open(path, O_RDONLY);
    struct stat st;
    if (fd < 0 || npak == 2 || fstat(fd, &st)) return -1;
    const uint8_t *p = mmap(NULL, st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);
    close(fd);
    if (p == MAP_FAILED || memcmp(p, "PYR1", 4)) return -1;
    memcpy(&count[npak], p + 4, 4);
    pak[npak++] = p;
    return 0;
}

const void *pak_find(const char *name, int *a, int *b, int *c, size_t *size) {
    for (int k = 0; k < npak; k++) {
        const Ent *e = (const Ent *)(pak[k] + 16);
        for (uint32_t i = 0; i < count[k]; i++) if (!strncmp(e[i].name, name, 32)) {
            if (a) *a = e[i].a;
            if (b) *b = e[i].b;
            if (c) *c = e[i].c;
            if (size) *size = e[i].size;
            return pak[k] + e[i].off;
        }
    }
    return NULL;
}
