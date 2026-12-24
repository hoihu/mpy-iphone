// Thousands of pyramids: every open cell can be reached, every diamond too.
#include "../src/maze.h"
int main(int argc, char **argv) {
    static Level l;
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc > 2) { level_make(&l, atoi(argv[1]), atoi(argv[2])); level_print(&l); return 0; }
    int bad = 0;
    for (int s = 1; s <= 150; s++) for (int i = 1; i < 10; i++) {
        level_make(&l, i, s);
        for (int q = 0; q < l.n * l.n; q++) if (l.c[q].kind && l.c[q].dark != 3 && l.dist[q] < 0) { printf("unreachable: seed %d pyramid %d\n", s, i); bad++; break; }
        if (l.ngem < 3) bad++, printf("few gems\n");
    }
    printf("maze_test: %s\n", bad ? "FAILED" : "ok");
    return bad != 0;
}
