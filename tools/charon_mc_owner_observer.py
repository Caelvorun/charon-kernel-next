#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Research-only native memcomp ownership observer; no payload sharing."""
import sys
from pathlib import Path
c = Path(sys.argv[1])
def insert(path, anchor, replacement):
    p = c / path
    s = p.read_text()
    if s.count(anchor) != 1:
        raise RuntimeError(f"{path}: expected exactly one anchor: {anchor}")
    p.write_text(s.replace(anchor, replacement, 1))

# No pointers, data, identifiers, allocation or extra locks in observation.
insert("mm/memcomp.c", '#include "memcomp/access.h"',
'''#ifdef CONFIG_CHARON_MC_SDDC_OBSERVER
static atomic64_t charon_mc_publish = ATOMIC64_INIT(0);
static atomic64_t charon_mc_abort = ATOMIC64_INIT(0);
static atomic64_t charon_mc_replaced = ATOMIC64_INIT(0);
static atomic64_t charon_mc_restore = ATOMIC64_INIT(0);
static atomic64_t charon_mc_final = ATOMIC64_INIT(0);
#define CHARON_MC_NOTE(event) atomic64_inc(&charon_mc_##event)
#else
#define CHARON_MC_NOTE(event) do { } while (0)
#endif
#include "memcomp/access.h"''')
insert("mm/memcomp/payload.h",
'''	if (payload->bytes && payload->word)
		memcomp_zs_free(0, payload->word);''',
'''	if (payload->bytes && payload->word) {
		CHARON_MC_NOTE(abort);
		memcomp_zs_free(0, payload->word);
	}''')
insert("mm/memcomp/payload.h",
'''	*view.word = payload->word;
	*view.length = length;''',
'''	if (new_state == MC16_STORED && payload->bytes < PAGE_SIZE)
		CHARON_MC_NOTE(publish);
	*view.word = payload->word;
	*view.length = length;''')
insert("mm/memcomp/payload.h",
'''	if (state == MC16_STORED) {
		memcomp_zs_free(0, tail->word);''',
'''	if (state == MC16_STORED) {
		CHARON_MC_NOTE(replaced);
		memcomp_zs_free(0, tail->word);''')
insert("mm/memcomp/load.h",
'''	ret = memcomp_decompress_payload(src, bytes, dst);''',
'''	ret = memcomp_decompress_payload(src, bytes, dst);
	if (!ret && bytes < PAGE_SIZE)
		CHARON_MC_NOTE(restore);''')
insert("mm/memcomp/access.h",
'''	if (state == MC16_STORED || state == MC16_WRITEBACK) {
		memcomp_zs_free(0, *view.word);''',
'''	if (state == MC16_STORED || state == MC16_WRITEBACK) {
		CHARON_MC_NOTE(final);
		memcomp_zs_free(0, *view.word);''')
insert("mm/memcomp.c", "static struct attribute *memcomp_attrs[] = {",
'''#ifdef CONFIG_CHARON_MC_SDDC_OBSERVER
static ssize_t charon_owner_events_show(struct kobject *kobj,
				       struct kobj_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%lld %lld %lld %lld %lld\\n",
		(long long)atomic64_read(&charon_mc_publish),
		(long long)atomic64_read(&charon_mc_abort),
		(long long)atomic64_read(&charon_mc_replaced),
		(long long)atomic64_read(&charon_mc_restore),
		(long long)atomic64_read(&charon_mc_final));
}
static struct kobj_attribute charon_owner_events_attr =
	__ATTR_RO(charon_owner_events);
#endif

static struct attribute *memcomp_attrs[] = {
#ifdef CONFIG_CHARON_MC_SDDC_OBSERVER
	&charon_owner_events_attr.attr,
#endif''')
with (c / "mm/Kconfig").open("a") as f:
    f.write("""
config CHARON_MC_SDDC_OBSERVER
	bool "Observe native memcomp payload ownership (research only)"
	depends on CHARON_MC_SDDC && SYSFS
	default n
	help
	  Count native payload publication, abort, replacement, restore and
	  final release. Never changes a payload, owner, reference or charge.
""")
print("NATIVE_OWNER_OBSERVER_INSTALLED")
