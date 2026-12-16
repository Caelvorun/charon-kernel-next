/* SPDX-License-Identifier: GPL-2.0-only */
/* Minimal ARM64 guest PID 1; no vendor runtime, no actual swap device. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <unistd.h>

#define PAGE 4096UL
#define PAGES 8192UL
#define LEN (PAGES * PAGE)

struct stats { unsigned long long stored, compressed, physical; };

static int read_stats(struct stats *s)
{
    FILE *f = fopen("/sys/kernel/mm/memcomp/stat", "r");
    int n;
    if (!f) return -1;
    n = fscanf(f, "%llu %llu %llu", &s->stored, &s->compressed, &s->physical);
    fclose(f);
    return n == 3 ? 0 : -1;
}
static void show(const char *tag, struct stats s)
{
    printf("M18_STAT %s stored=%llu compressed=%llu physical=%llu\n",
           tag, s.stored, s.compressed, s.physical);
}
static void finish(int ok, const char *why)
{
    printf("M18_GUEST_%s %s\n", ok ? "PASS" : "FAIL", why);
    fflush(stdout);
    sync();
    reboot(RB_POWER_OFF);
    for (;;) pause();
}
/* Non-constant, distinct per-page, compressible contents. */
static unsigned char pattern(size_t p, size_t o)
{
    return (unsigned char)((p * 17 + (p >> 8) + (o % 127) * 3 + (o / 512)) & 255);
}
int main(void)
{
    struct stats before = {0}, after = {0}, restored = {0};
    char compressor[64] = {0};
    unsigned char *buf;
    uint64_t *pte;
    int pm;
    size_t p, o, nonresident = 0;
    FILE *f;
    int attempt;

    setvbuf(stdout, NULL, _IONBF, 0);
    if (mount("proc", "/proc", "proc", 0, NULL) ||
        mount("sysfs", "/sys", "sysfs", 0, NULL))
        finish(0, "mount proc/sys");
    if (sysconf(_SC_PAGESIZE) != PAGE)
        finish(0, "unexpected page size");
    f = fopen("/sys/kernel/mm/memcomp/compressor", "r");
    if (!f) finish(0, "memcomp sysfs absent");
    if (fscanf(f, "%63s", compressor) != 1) finish(0, "compressor unreadable");
    fclose(f);
    printf("M18_COMPRESSOR %s\n", compressor);
    if (strcmp(compressor, "lz4") && strcmp(compressor, "lz4kd"))
        finish(0, "unexpected compressor/fallback");

    buf = mmap(NULL, LEN, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (buf == MAP_FAILED) finish(0, "mmap");
    if (madvise(buf, LEN, MADV_NOHUGEPAGE)) finish(0, "MADV_NOHUGEPAGE");
    pte = calloc(PAGES, sizeof(*pte));
    if (!pte) finish(0, "pagemap buffer");
    for (p = 0; p < PAGES; p++)
        for (o = 0; o < PAGE; o++)
            buf[p * PAGE + o] = pattern(p, o);
    if (read_stats(&before)) finish(0, "initial stat");
    show("before", before);
    for (attempt = 0; attempt < 5; attempt++) {
        if (madvise(buf, LEN, MADV_PAGEOUT)) {
            printf("M18_PAGEOUT errno=%d\n", errno);
            finish(0, "MADV_PAGEOUT");
        }
        usleep(300000);
        if (read_stats(&after)) finish(0, "pageout stat");
        if (after.stored >= before.stored + 128 * PAGE &&
            after.compressed > before.compressed) break;
    }
    show("pageout", after);
    /* Inspect only this process's presence/swap bits, never PFNs. */
    pm = open("/proc/self/pagemap", O_RDONLY);
    if (pm < 0 || pread(pm, pte, PAGES * sizeof(*pte),
                       (off_t)((uintptr_t)buf / PAGE * sizeof(*pte))) !=
                       (ssize_t)(PAGES * sizeof(*pte)))
        finish(0, "own pagemap read");
    close(pm);
    for (p = 0; p < PAGES; p++)
        if ((pte[p] & (UINT64_C(1) << 62)) &&
            !(pte[p] & (UINT64_C(1) << 63))) nonresident++;
    printf("M18_NONRESIDENT %zu\n", nonresident);
    if (after.stored < before.stored + 128 * PAGE ||
        after.compressed <= before.compressed ||
        after.compressed - before.compressed >= after.stored - before.stored ||
        nonresident < 128)
        finish(0, "no attributable compressed reclaim");
    for (p = 0; p < PAGES; p++)
        for (o = 0; o < PAGE; o++)
            if (buf[p * PAGE + o] != pattern(p, o))
                finish(0, "byte mismatch after fault-in");
    if (read_stats(&restored)) finish(0, "restore stat");
    show("restored", restored);
    printf("M18_EXACT_BYTES %zu\n", (size_t)LEN);
    munmap(buf, LEN);
    free(pte);
    finish(1, "pageout and byte-exact fault-in");
    return 1;
}
