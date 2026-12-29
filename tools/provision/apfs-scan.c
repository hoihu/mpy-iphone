/* SPDX-License-Identifier: GPL-2.0-only */
/* Read-only: list an APFS container's volumes, copy small unencrypted ones to a directory. */
#include "apfs_ro.c"
#include <sys/stat.h>
struct ent { char name[256]; uint64_t oid; uint8_t dt; };
struct lst { struct ent *e; size_t n, cap; };
static int on_e(const char *name, uint64_t oid, uint8_t dt, void *c) {
	struct lst *l = c;
	if (l->n == l->cap) { l->cap = l->cap ? l->cap * 2 : 64; l->e = realloc(l->e, l->cap * sizeof *l->e); if (!l->e) return -ENOMEM; }
	snprintf(l->e[l->n].name, 256, "%s", name); l->e[l->n].oid = oid; l->e[l->n++].dt = dt; return 0;
}
static int files, bad;
static void walk(struct apfs_vol *v, uint64_t oid, const char *path, const char *out, int depth, const char *only) {
	struct lst l = {0};
	int rc = vol_list_dir(v, oid, on_e, &l);
	if (rc < 0) { printf("  DIR ERROR %s: %s\n", path, strerror(-rc)); bad++; }
	for (size_t i = 0; i < l.n; i++) {
		char p[1024], o[1400];
		if (strchr(l.e[i].name, '/') || !strcmp(l.e[i].name, "..")) continue;
		snprintf(p, sizeof p, "%s/%s", path, l.e[i].name);
		snprintf(o, sizeof o, "%s%s", out, p);
		if (l.e[i].dt == 4) { if (depth < 14) { mkdir(o, 0700); walk(v, l.e[i].oid, p, out, depth + 1, only); } continue; }
		if (l.e[i].dt != 8) continue;
		if (only && !strstr(p, only)) continue;
		uint8_t *d = NULL; size_t n = 0;
		rc = vol_read_oid(v, l.e[i].oid, &d, &n);
		size_t nz = 0; for (size_t k = 0; rc >= 0 && k < n; k++) nz += d[k] != 0;
		printf("  %-8s %9zu nonzero %9zu %s\n", rc < 0 ? "FAILED" : "ok", n, nz, p);
		if (rc < 0) { bad++; continue; }
		files++;
		int fd = open(o, O_WRONLY | O_CREAT | O_TRUNC, 0600);
		if (fd >= 0) { size_t w = 0; while (w < n) { ssize_t r = write(fd, d + w, n - w); if (r <= 0) { printf("  WRITE ERROR\n"); break; } w += r; } close(fd); }
		free(d);
	}
	free(l.e);
}
int main(int argc, char **argv) {
	struct apfs_nx nx;
	setvbuf(stdout, NULL, _IOLBF, 0);
	g_base = strtoull(argv[2], NULL, 0);
	int rc = nx_open(&nx, argv[1]);
	if (rc < 0) { printf("open: %s\n", strerror(-rc)); return 1; }
	printf("container xid %llu, %zu volumes\n", (unsigned long long)nx.xid, nx.n_volumes);
	for (size_t i = 0; i < nx.n_volumes; i++) {
		uint64_t a = 0; rc = omap_lookup(&nx, nx.omap_tree, nx.volumes[i], nx.xid, &a);
		const uint8_t *sb = rc < 0 ? NULL : nx_block(&nx, a);
		if (!sb || memcmp(sb + 32, "APSB", 4)) { printf("volume %zu: superblock unreadable (rc %d, block %llu)\n", i, rc, (unsigned long long)a); continue; }
		char nm[256]; memcpy(nm, sb + 704, 255); nm[255] = 0;
		printf("volume %zu '%s' block %llu flags %#llx files %llu used %llu blocks\n", i, nm, (unsigned long long)a, (unsigned long long)rd64(sb + 264), (unsigned long long)rd64(sb + 184), (unsigned long long)rd64(sb + 88));
	}
	if (argc > 3) for (int k = 4; k < argc; k++) {
		struct apfs_vol v; char o[600]; char *only = strchr(argv[k], ':'); if (only) *only++ = 0; char *st = strchr(argv[k], '@'); if (st) *st++ = 0;
		rc = vol_open_by_name(&nx, argv[k], &v);
		printf("== %s: %s\n", argv[k], rc < 0 ? strerror(-rc) : "opened");
		if (rc < 0) continue;
		mkdir(argv[3], 0700); snprintf(o, sizeof o, "%s/%s", argv[3], argv[k]); for (char *c = o; *c; c++) if (*c == ' ') *c = '_';
		mkdir(o, 0700);
		uint64_t oid = 2;
		if (st) { rc = vol_lookup(&v, st, &oid); printf("  start %s: %s\n", st, rc < 0 ? strerror(-rc) : "found"); if (rc < 0) continue;
			char t[900]; snprintf(t, sizeof t, "%s%s", o, st); for (char *c = t + strlen(o) + 1; *c; c++) if (*c == '/') { *c = 0; mkdir(t, 0700); *c = '/'; } mkdir(t, 0700); }
		walk(&v, oid, st ? st : "", o, 0, only);
	}
	printf("copied %d files, %d errors\n", files, bad);
	return 0;
}
