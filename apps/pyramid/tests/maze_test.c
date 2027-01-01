// Hundreds of pyramids: is everything in reach, do the guardians really stand
// in the way, and is there always enough gold before each of them?
//   maze_test SEED     draws one
//   maze_test A B      checks these seeds (several at a time: tests/maze.sh)
#include "../src/maze.h"

// how far one comes with the first `open` guardians out of the way
static void reach(const Level *l, int open, uint8_t *o) {
    static int q[CELLS];
    int a = 0, b = 0, n = l->n;
    memset(o, 0, CELLS);
    o[q[b++] = at(l, l->sx, l->sz)] = 1;
    while (a < b) {
        int c = q[a++];
        for (int d = 0; d < 4; d++) {
            int x = c % n + DX[d], z = c / n + DZ[d], k = at(l, x, z);
            if (!walk_(l, x, z) || o[k] || (l->secret.x == x && l->secret.z == z)) continue;
            int shut = 0;
            for (int i = 0; i < l->ngate; i++) if (l->gate[i].x == x && l->gate[i].z == z && l->gate[i].price / 20 > open) shut = 1;
            if (!shut) { o[k] = 1; q[b++] = k; }
        }
    }
}

int main(int argc, char **argv) {
    static Level l;
    static uint8_t o[CELLS];
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc == 2) { level_make(&l, 1, atoi(argv[1])); level_print(&l); return 0; }
    int from = argc > 2 ? atoi(argv[1]) : 1, to = argc > 2 ? atoi(argv[2]) : 300;
    int bad = 0, lo[3] = {999, 999, 999}, hi[3] = {0};
#define NO(...) { printf("seed %d: ", s); printf(__VA_ARGS__); putchar('\n'); bad++; }
    for (int s = from; s <= to; s++) {
        level_make(&l, 1, s);
        int N = l.n * l.n;
        if (l.ngate != 2 || !l.secret.x || l.cat.y < 1 || l.door.x == 0) NO("not complete");
        for (int q = 0; q < N; q++) if (l.c[q].kind && l.c[q].dark != 3 && l.dist[q] < 0) { NO("unreachable"); break; }
        for (int open = 0; open < 3; open++) {
            reach(&l, open, o);
            int gold = 0;
            for (int q = 0; q < N; q++) if (l.c[q].kind && l.c[q].zone <= 3 && o[q] != (l.c[q].zone <= open + 1) && !(l.c[q].no == 1)) { NO("part %d with %d open: %d", l.c[q].zone, open, o[q]); break; }
            for (int i = 0; i < l.ncoin; i++) gold += o[l.coin[i].cell];
            for (int i = 0; i < l.njar; i++) gold += o[l.prop[l.jar[i].prop].cell] * l.jar[i].gold;
            if (open < 2) { lo[open] = mini(lo[open], gold); hi[open] = maxi(hi[open], gold); }
            if (open == 0 && gold < l.gate[1].price) NO("only %d gold", gold);
            if (open == 1 && gold + SECRET_GOLD < l.gate[0].price + l.gate[1].price) NO("only %d gold behind", gold);
        }
        for (int i = 0; i < l.nprop; i++) if (l.c[l.prop[i].cell].kind == SOLID && l.prop[i].kind != PK_TORCH && l.prop[i].kind != PK_LION) { NO("prop %d in the wall", l.prop[i].kind); break; }
        for (int i = 0; i < l.ncoin; i++) for (int k = 0; k < l.nprop; k++) if (l.prop[k].r > 0 && hypotf(l.prop[k].p.x - l.coin[i].p.x, l.prop[k].p.z - l.coin[i].p.z) < l.prop[k].r) { NO("a coin in a thing (%d)", l.prop[k].kind); k = l.nprop; i = l.ncoin; }
    }
    printf("gold before the first guardian %d..%d (20), before the second %d..%d with what is over (60, and %d in the chest)\n", lo[0], hi[0], lo[1], hi[1], SECRET_GOLD);
    printf("maze_test: %s\n", bad ? "FAILED" : "ok");
    return bad != 0;
}
