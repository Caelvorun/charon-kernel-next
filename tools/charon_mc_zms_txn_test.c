// SPDX-License-Identifier: GPL-2.0-only
/* Isolated ZMS transaction model. The completion result is injected by tests.
 * No block device writes, live MC16 hooks, or claims of durable storage.
 */
#include <kunit/test.h>
#include <linux/err.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/refcount.h>
#include <linux/slab.h>
#include "charon_wb_pack.h"

#define ZMS_SLOTS 4
#define ZMS_CODECS 2

struct zms_block {
	refcount_t refs;
	u64 domain;
	u8 bytes[CHARON_PACK_BLOCK];
};
struct zms_slot {
	u64 generation;
	u64 domain;
	struct zms_block *block;
	u16 len;
	u8 codec;
};
struct zms_owner {
	struct mutex lock;
	struct zms_slot slots[ZMS_SLOTS];
};
struct zms_expected {
	u32 index;
	u64 generation;
	struct zms_block *old; /* pinned by the caller, if non-NULL */
	u16 len;
	u8 codec;
};

static void zms_put(struct zms_block *b)
{
	if (b && refcount_dec_and_test(&b->refs))
		kfree_sensitive(b);
}

static struct zms_block *zms_prepare(u64 domain,
				    const struct charon_pack_item *items,
				    unsigned int n)
{
	struct zms_block *b;
	int ret;

	if (!domain)
		return ERR_PTR(-EINVAL);
	b = kzalloc(sizeof(*b), GFP_KERNEL);
	if (!b)
		return ERR_PTR(-ENOMEM);
	ret = charon_pack_encode(b->bytes, sizeof(b->bytes), items, n, ZMS_CODECS);
	if (ret) {
		kfree_sensitive(b);
		return ERR_PTR(ret);
	}
	b->domain = domain;
	refcount_set(&b->refs, 1);
	return b;
}

/* Publish after successful completion only. All slot comparisons and all
 * pointer exchanges are protected by the same owner lock. Caller pins the
 * candidate and expected blocks. This lock is fixture-local, not MC16's.
 */
static int zms_complete(struct zms_owner *owner, struct zms_block *b,
			const struct zms_expected *expected, unsigned int n,
			int io_error)
{
	struct zms_block *retired[ZMS_SLOTS];
	unsigned int i, j;
	const u8 *data;
	int ret = 0;

	if (io_error)
		return io_error;
	if (!b || n < 2 || n > ZMS_SLOTS || b->bytes[4] != n)
		return -EINVAL;
	mutex_lock(&owner->lock);
	for (i = 0; i < n; i++) {
		const struct zms_expected *e = &expected[i];
		struct zms_slot *s;

		if (e->index >= ZMS_SLOTS) {
			ret = -EINVAL;
			goto unlock;
		}
		for (j = 0; j < i; j++)
			if (expected[j].index == e->index) {
				ret = -EINVAL;
				goto unlock;
			}
		s = &owner->slots[e->index];
		if (s->domain != b->domain) {
			ret = -EXDEV;
			goto unlock;
		}
		if (s->generation != e->generation || s->block != e->old) {
			ret = -ESTALE;
			goto unlock;
		}
		if (s->generation == U64_MAX) {
			ret = -EOVERFLOW;
			goto unlock;
		}
		ret = charon_pack_lookup(b->bytes, sizeof(b->bytes), e->index,
					 e->len, e->codec, ZMS_CODECS, &data);
		if (ret)
			goto unlock;
	}
	for (i = 0; i < n; i++) {
		const struct zms_expected *e = &expected[i];
		struct zms_slot *s = &owner->slots[e->index];

		refcount_inc(&b->refs);
		retired[i] = s->block;
		s->block = b;
		s->len = e->len;
		s->codec = e->codec;
		s->generation++;
	}
unlock:
	mutex_unlock(&owner->lock);
	if (!ret)
		for (i = 0; i < n; i++)
			zms_put(retired[i]);
	return ret;
}

static struct zms_block *zms_pin(struct zms_owner *owner, u32 index,
				struct zms_expected *e)
{
	struct zms_slot *s = &owner->slots[index];

	mutex_lock(&owner->lock);
	*e = (struct zms_expected) { index, s->generation, s->block, s->len, s->codec };
	if (e->old)
		refcount_inc(&e->old->refs);
	mutex_unlock(&owner->lock);
	return e->old;
}

static void zms_clear(struct zms_owner *owner, u32 index)
{
	struct zms_block *b;
	struct zms_slot *s = &owner->slots[index];

	mutex_lock(&owner->lock);
	b = s->block;
	s->block = NULL;
	s->len = 0;
	s->generation++;
	mutex_unlock(&owner->lock);
	zms_put(b);
}

static void transaction_rollback(struct kunit *test)
{
	struct zms_owner owner;
	struct zms_block *first = NULL, *second = NULL, *reader = NULL;
	struct zms_expected e[2] = {
		{ .index = 0, .generation = 1, .len = 1000, .codec = 0 },
		{ .index = 1, .generation = 1, .len = 1500, .codec = 1 },
	};
	struct zms_expected pinned;
	u8 *a = kunit_kmalloc(test, 1000, GFP_KERNEL);
	u8 *b = kunit_kmalloc(test, 1500, GFP_KERNEL);
	struct charon_pack_item items[] = {
		{ .data = a, .index = 0, .size = 1000, .priority = 0 },
		{ .data = b, .index = 1, .size = 1500, .priority = 1 },
	};
	const u8 *data = NULL;
	int ret;
	unsigned int i;

	KUNIT_ASSERT_NOT_NULL(test, a);
	KUNIT_ASSERT_NOT_NULL(test, b);
	memset(&owner, 0, sizeof(owner));
	mutex_init(&owner.lock);
	for (i = 0; i < ZMS_SLOTS; i++) {
		owner.slots[i].generation = 1;
		owner.slots[i].domain = 7;
	}
	memset(a, 0x31, 1000);
	memset(b, 0x52, 1500);
	first = zms_prepare(7, items, ARRAY_SIZE(items));
	if (IS_ERR(first)) {
		first = NULL;
		KUNIT_FAIL(test, "first pack failed");
		goto out;
	}
	KUNIT_EXPECT_EQ(test, zms_complete(&owner, first, e, 2, -EIO), -EIO);
	KUNIT_EXPECT_PTR_EQ(test, owner.slots[0].block, NULL);
	KUNIT_EXPECT_EQ(test, owner.slots[0].generation, 1ULL);
	KUNIT_EXPECT_EQ(test, refcount_read(&first->refs), 1U);
	owner.slots[1].domain = 8;
	KUNIT_EXPECT_EQ(test, zms_complete(&owner, first, e, 2, 0), -EXDEV);
	KUNIT_EXPECT_PTR_EQ(test, owner.slots[0].block, NULL);
	owner.slots[1].domain = 7;
	ret = zms_complete(&owner, first, e, 2, 0);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret)
		goto out;
	KUNIT_EXPECT_EQ(test, refcount_read(&first->refs), 3U);
	reader = zms_pin(&owner, 0, &pinned);
	KUNIT_EXPECT_PTR_EQ(test, reader, first);
	if (!reader)
		goto out;
	memset(a, 0x61, 1000);
	second = zms_prepare(7, items, ARRAY_SIZE(items));
	if (IS_ERR(second)) {
		second = NULL;
		KUNIT_FAIL(test, "second pack failed");
		goto out;
	}
	for (i = 0; i < 2; i++) {
		e[i].generation = 2;
		e[i].old = first; /* local first pin covers both comparisons */
	}
	e[1].generation = 1;
	KUNIT_EXPECT_EQ(test, zms_complete(&owner, second, e, 2, 0), -ESTALE);
	KUNIT_EXPECT_PTR_EQ(test, owner.slots[0].block, first);
	KUNIT_EXPECT_EQ(test, owner.slots[0].generation, 2ULL);
	e[1].generation = 2;
	second->bytes[CHARON_PACK_HEADER + 2 * CHARON_PACK_ENTRY] ^= 1;
	KUNIT_EXPECT_EQ(test, zms_complete(&owner, second, e, 2, 0), -EILSEQ);
	KUNIT_EXPECT_PTR_EQ(test, owner.slots[1].block, first);
	second->bytes[CHARON_PACK_HEADER + 2 * CHARON_PACK_ENTRY] ^= 1;
	ret = zms_complete(&owner, second, e, 2, 0);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret)
		goto out;
	KUNIT_EXPECT_EQ(test, refcount_read(&first->refs), 2U);
	KUNIT_EXPECT_EQ(test, refcount_read(&second->refs), 3U);
	ret = charon_pack_lookup(reader->bytes, sizeof(reader->bytes), pinned.index,
				 pinned.len, pinned.codec, ZMS_CODECS, &data);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (!ret)
		KUNIT_EXPECT_PTR_EQ(test, memchr_inv(data, 0x31, 1000), NULL);
	zms_clear(&owner, 0);
	KUNIT_EXPECT_EQ(test, refcount_read(&second->refs), 2U);
	ret = charon_pack_lookup(second->bytes, sizeof(second->bytes), 1, 1500, 1,
				 ZMS_CODECS, &data);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (!ret)
		KUNIT_EXPECT_PTR_EQ(test, memchr_inv(data, 0x52, 1500), NULL);
	zms_clear(&owner, 1);
	KUNIT_EXPECT_EQ(test, refcount_read(&second->refs), 1U);
	kunit_info(test, "CHARON_ZMS_TXN tested I/O failure, stale generation, corruption, domain, reader pin and retirement\n");
out:
	for (i = 0; i < ZMS_SLOTS; i++)
		zms_clear(&owner, i);
	zms_put(reader);
	zms_put(first);
	zms_put(second);
}

static struct kunit_case cases[] = {
	KUNIT_CASE(transaction_rollback),
	{}
};
static struct kunit_suite suite = {
	.name = "charon-zms-transaction",
	.test_cases = cases,
};
kunit_test_suite(suite);
MODULE_LICENSE("GPL");
