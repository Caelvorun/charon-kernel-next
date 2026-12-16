// SPDX-License-Identifier: GPL-2.0-only
/* Isolated QEMU PID 1: exercise the actual memcomp reclaim and restore path. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <unistd.h>

#ifndef MADV_PAGEOUT
#define MADV_PAGEOUT 21
#endif
#ifndef MADV_COLD
#define MADV_COLD 20
#endif

#define PAGE 4096UL
#define BYTES (32UL * 1024 * 1024)
#define DIR "/sys/kernel/mm/memcomp/"

struct stat_mc { unsigned long long stored, compressed, pool; };

static int stat_read(struct stat_mc *s)
{
    FILE *f = fopen(DIR "stat", "r");
    if (!f) return -1;
    int n = fscanf(f, "%llu %llu %llu", &s->stored, &s->compressed, &s->pool);
    fclose(f);
    return n == 3 ? 0 : -1;
}

struct owner_mc {
    unsigned long long publish, abort, replaced, restore, final;
};

static int owner_read(struct owner_mc *s)
{
    FILE *f = fopen(DIR "charon_owner_events", "r");
    if (!f) return -1;
    int n = fscanf(f, "%llu %llu %llu %llu %llu",
                   &s->publish, &s->abort, &s->replaced, &s->restore, &s->final);
    fclose(f);
    return n == 5 ? 0 : -1;
}

/* mincore treats special non-swap entries as resident. Pagemap flags
 * distinguish an actual non-present swap PTE from a mapped resident page.
 * Do not read or disclose PFNs or swap offsets. */
static int pte_count(const void *addr, unsigned int *present, unsigned int *swapped)
{
    uint64_t entries[256];
    const off_t start = (off_t)((uintptr_t)addr / PAGE) * sizeof(uint64_t);
    int fd = open("/proc/self/pagemap", O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -1;
    *present = *swapped = 0;
    for (size_t i = 0; i < BYTES / PAGE; i += 256) {
        size_t count = BYTES / PAGE - i;
        if (count > 256) count = 256;
        size_t bytes = count * sizeof(uint64_t);
        if (pread(fd, entries, bytes, start + (off_t)(i * sizeof(uint64_t))) != (ssize_t)bytes) {
            close(fd);
            return -1;
        }
        for (size_t j = 0; j < count; j++) {
            int p = !!(entries[j] & (UINT64_C(1) << 63));
            int w = !!(entries[j] & (UINT64_C(1) << 62));
            if (p && w) { close(fd); return -1; }
            *present += p;
            *swapped += w;
        }
    }
    close(fd);
    return 0;
}

static unsigned char pattern(size_t i)
{
    /* Vary by page and byte position; do not produce a same-filled page. */
    return (unsigned char)(((i / PAGE) * 17 + (i % 127) * 3) & 255);
}

static void finish(int ok)
{
    puts(ok ? "CHARON_MEMCOMP_GUEST_PASS" : "CHARON_MEMCOMP_GUEST_FAIL");
    fflush(stdout);
    sync();
    reboot(RB_POWER_OFF);
    for (;;) pause();
}

int main(void)
{
    char want[32] = {0}, selected[32] = {0}, cmdline[4096] = {0};
    struct stat_mc before, after;
    struct owner_mc initial, stored, end;
    unsigned char *p;
    FILE *f;
    int i;
    unsigned int present, swapped, reclaimed;

    setvbuf(stdout, NULL, _IONBF, 0);
    if ((mkdir("/proc", 0755) && errno != EEXIST) ||
        (mkdir("/sys", 0755) && errno != EEXIST) ||
        mount("proc", "/proc", "proc", 0, NULL) ||
        mount("sysfs", "/sys", "sysfs", 0, NULL)) {
        perror("guest mounts");
        finish(0);
    }
    f = fopen("/proc/cmdline", "r");
    if (!f || !fgets(cmdline, sizeof(cmdline), f)) finish(0);
    fclose(f);
    char *arg = strstr(cmdline, "memcomp.compressor=");
    if (!arg || sscanf(arg + strlen("memcomp.compressor="), "%31s", want) != 1)
        finish(0);
    if (strcmp(want, "lz4") && strcmp(want, "lz4kd")) finish(0);
    for (i = 0; i < 20; i++) {
        f = fopen(DIR "compressor", "r");
        if (f) {
            int n = fscanf(f, "%31s", selected);
            fclose(f);
            if (n == 1 && !strcmp(want, selected) && !stat_read(&before))
                break;
        }
        sleep(1);
    }
    printf("CHARON_COMPRESSOR requested=%s actual=%s\n", want, selected);
    if (i == 20) finish(0);
    if (sysconf(_SC_PAGESIZE) != PAGE) finish(0);
    p = mmap(NULL, BYTES, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED) finish(0);
    if (madvise(p, BYTES, MADV_NOHUGEPAGE)) { perror("NOHUGEPAGE"); finish(0); }
    for (size_t j = 0; j < BYTES; j++) p[j] = pattern(j);
    if (pte_count(p, &present, &swapped) || present != BYTES / PAGE || swapped) finish(0);
    if (stat_read(&before) || owner_read(&initial)) finish(0);
    if (madvise(p, BYTES, MADV_COLD)) { perror("COLD"); finish(0); }
    for (i = 0; i < 5; i++) {
        if (madvise(p, BYTES, MADV_PAGEOUT)) { perror("PAGEOUT"); finish(0); }
        sleep(1);
        if (stat_read(&after)) finish(0);
        if (after.stored > before.stored && after.compressed > before.compressed) break;
    }
    if (pte_count(p, &present, &swapped)) { perror("pagemap"); finish(0); }
    reclaimed = swapped;
    printf("CHARON_RECLAIM before=%llu,%llu,%llu after=%llu,%llu,%llu present=%u swap_pte=%u\n",
        before.stored, before.compressed, before.pool, after.stored,
        after.compressed, after.pool, present, swapped);
    if (i == 5 || !reclaimed || present + swapped != BYTES / PAGE) finish(0);
    if (owner_read(&stored) || stored.publish <= initial.publish) finish(0);
    for (size_t j = 0; j < BYTES; j++)
        if (p[j] != pattern(j)) {
            printf("CHARON_CORRUPTION offset=%zu\n", j);
            finish(0);
        }
    if (pte_count(p, &present, &swapped) || present != BYTES / PAGE || swapped) finish(0);
    printf("CHARON_PTE_RESTORED reclaimed=%u present=%u swapped=%u\n", reclaimed, present, swapped);
    printf("CHARON_RESTORE bytes=%lu exact=1\n", BYTES);
    if (munmap(p, BYTES)) finish(0);
    for (i = 0; i < 5; i++) {
        if (owner_read(&end)) finish(0);
        if (end.restore > stored.restore && end.final > initial.final) break;
        sleep(1);
    }
    printf("CHARON_NATIVE_OWNER publish=%llu restore=%llu final=%llu abort=%llu replaced=%llu\n",
        stored.publish - initial.publish, end.restore - stored.restore,
        end.final - initial.final, end.abort - initial.abort,
        end.replaced - initial.replaced);
    if (i == 5) finish(0);
    puts("CHARON_NATIVE_OWNER_PASS");
    finish(1);
}
