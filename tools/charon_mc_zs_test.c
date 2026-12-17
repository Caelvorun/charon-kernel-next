// SPDX-License-Identifier: GPL-2.0-only
/*
 * Native zsmalloc ownership research fixture. No live memcomp hooks.
 * Pool must outlive every object. Domain is a trusted fixture-local ID,
 * not a task PID, UID, or evidence of an application security boundary.
 */
#include <kunit/test.h>
#include <linux/crc32.h>
#include <linux/completion.h>
#include <linux/kthread.h>
#include <linux/jiffies.h>
#include <linux/err.h>
#include <linux/delay.h>
#include <linux/mm.h>
#include <linux/mutex.h>
#include <linux/refcount.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/zsmalloc.h>
#include <crypto/acompress.h>
#include "charon_sddc_delta.h"

struct charon_zs_object {
	struct zs_pool *pool;
	unsigned long handle;
	refcount_t refs;
	u64 domain;
	unsigned int len;
	u32 crc;
};

struct charon_zs_slot {
	struct mutex lock;
	u64 generation, domain;
	struct charon_zs_object *obj;
};

static struct charon_zs_object *new_object(struct zs_pool *pool, u64 domain,
					  const u8 *payload, unsigned int len, u32 crc)
{
	struct charon_zs_object *o;

	if (!domain || !len || len >= PAGE_SIZE)
		return ERR_PTR(-EINVAL);
	o = kzalloc(sizeof(*o), GFP_KERNEL);
	if (!o)
		return ERR_PTR(-ENOMEM);
	o->handle = zs_malloc(pool, len, GFP_KERNEL, NUMA_NO_NODE);
	if (IS_ERR_VALUE(o->handle)) {
		long err = (long)o->handle;
		kfree(o);
		return ERR_PTR(err);
	}
	if (!o->handle) {
		kfree(o);
		return ERR_PTR(-ENOMEM);
	}
	o->pool = pool;
	o->domain = domain;
	o->len = len;
	o->crc = crc;
	refcount_set(&o->refs, 1);
	zs_obj_write(pool, o->handle, (void *)payload, len);
	return o;
}

static void put_object(struct charon_zs_object *o)
{
	if (o && refcount_dec_and_test(&o->refs)) {
		zs_free(o->pool, o->handle);
		kfree(o);
	}
}

/* zs_free() can defer releasing empty zspages when a page is locked.
 * The test must wait for the allocator to reach its measured target,
 * rather than accepting a transient page count or assuming compaction
 * synchronously flushes deferred work. Never flush a global workqueue. */
static unsigned long settle_pages(struct zs_pool *pool, unsigned long target)
{
	unsigned int i;
	unsigned long pages;

	for (i = 0; i < 200; i++) {
		zs_compact(pool);
		pages = zs_get_total_pages(pool);
		if (pages == target)
			return pages;
		msleep(10);
	}
	return zs_get_total_pages(pool);
}

static void slot_init(struct charon_zs_slot *s, u64 domain)
{
	mutex_init(&s->lock);
	s->generation = 1;
	s->domain = domain;
	s->obj = NULL;
}

static struct charon_zs_object *snapshot(struct charon_zs_slot *s, u64 *gen)
{
	struct charon_zs_object *o;

	mutex_lock(&s->lock);
	*gen = s->generation;
	o = s->obj;
	if (o)
		refcount_inc(&o->refs);
	mutex_unlock(&s->lock);
	return o;
}

/* Transfer only after checking generation, identity and domain under lock.
 * Candidate must remain pinned throughout; no allocator calls under lock.
 */
static int publish(struct charon_zs_slot *s, u64 expected,
		   struct charon_zs_object *old, struct charon_zs_object *candidate)
{
	struct charon_zs_object *retired = NULL;
	int ret = 0;

	mutex_lock(&s->lock);
	if (candidate && candidate->domain != s->domain)
		ret = -EXDEV;
	else if (s->generation != expected || s->obj != old)
		ret = -ESTALE;
	else if (s->generation == U64_MAX)
		ret = -EOVERFLOW;
	else {
		if (candidate)
			refcount_inc(&candidate->refs);
		retired = s->obj;
		s->obj = candidate;
		s->generation++;
	}
	mutex_unlock(&s->lock);
	put_object(retired);
	return ret;
}

static int run_codec(struct acomp_req *req, bool encode, const u8 *src,
		     unsigned int n, u8 *dst, unsigned int *len)
{
	int ret;

	acomp_request_set_callback(req, 0, NULL, NULL);
	acomp_request_set_src_nondma(req, src, n);
	acomp_request_set_dst_nondma(req, dst, *len);
	ret = encode ? crypto_acomp_compress(req) : crypto_acomp_decompress(req);
	*len = req->dlen;
	return ret;
}

static int restore(struct charon_zs_object *o, struct acomp_req *req,
		   u8 *local, u8 *encoded, u8 *page)
{
	void *p;
	unsigned int len = PAGE_SIZE;
	int ret;

	/* Copy while mapped; decode only after releasing allocator mapping. */
	p = zs_obj_read_begin(o->pool, o->handle, local);
	memcpy(encoded, p, o->len);
	zs_obj_read_end(o->pool, o->handle, p);
	ret = run_codec(req, false, encoded, o->len, page, &len);
	if (ret)
		return ret;
	if (len != PAGE_SIZE || (crc32_le(~0U, page, PAGE_SIZE) ^ ~0U) != o->crc)
		return -EIO;
	return 0;
}

/* A fingerprint is never sufficient: both immutable payloads are decoded
 * and compared exactly before publishing a shared reference.
 */
static int alias_prepare(struct charon_zs_object *a, struct charon_zs_object *b,
			 struct acomp_req *req, u8 *local, u8 *encoded,
			 u8 *page_a, u8 *page_b)
{
	int ret;

	if (a->domain != b->domain)
		return -EXDEV;
	if (a->crc != b->crc)
		return -ENOENT;
	ret = restore(a, req, local, encoded, page_a);
	if (!ret)
		ret = restore(b, req, local, encoded, page_b);
	if (ret)
		return ret;
	return memcmp(page_a, page_b, PAGE_SIZE) ? -ENOENT : 0;
}

#define N 1024
static void native_alias(struct kunit *test)
{
	struct charon_zs_slot *slots;
	struct charon_zs_object *base = NULL, *old = NULL, *reader = NULL;
	struct charon_zs_object *wrong = NULL;
	struct zs_pool *pool;
	struct crypto_acomp *tfm;
	struct acomp_req *req;
	u8 *src, *encoded, *local, *a, *b;
	unsigned int i, len, initialized = 0;
	u32 rng = 0x1234abcd;
	unsigned long before, after, single = 0;
	unsigned long object_charge = 0;
	u64 gen, reader_gen;
	u32 crc;
	int ret;

	slots = kunit_kcalloc(test, N, sizeof(*slots), GFP_KERNEL);
	src = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	encoded = kunit_kmalloc(test, 2 * PAGE_SIZE, GFP_KERNEL);
	local = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	a = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	b = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, slots);
	KUNIT_ASSERT_NOT_NULL(test, src);
	KUNIT_ASSERT_NOT_NULL(test, encoded);
	KUNIT_ASSERT_NOT_NULL(test, local);
	KUNIT_ASSERT_NOT_NULL(test, a);
	KUNIT_ASSERT_NOT_NULL(test, b);
	/* Repeat a pseudorandom 1 KiB region: compressible, but not an
	 * unrealistically tiny page that fits every owner in one zspage. */
	for (i = 0; i < 1024; i++) {
		rng ^= rng << 13;
		rng ^= rng >> 17;
		rng ^= rng << 5;
		src[i] = rng;
	}
	for (i = 1024; i < PAGE_SIZE; i += 1024)
		memcpy(src + i, src, 1024);
	crc = crc32_le(~0U, src, PAGE_SIZE) ^ ~0U;
	tfm = crypto_alloc_acomp("lz4kd", 0, CRYPTO_ALG_ASYNC);
	KUNIT_ASSERT_FALSE(test, IS_ERR(tfm));
	req = acomp_request_alloc(tfm);
	if (!req) {
		KUNIT_FAIL(test, "request allocation");
		goto free_tfm;
	}
	pool = zs_create_pool("charon-zs-alias-fixture");
	if (!pool) {
		KUNIT_FAIL(test, "pool allocation");
		goto free_req;
	}
	len = 2 * PAGE_SIZE;
	ret = run_codec(req, true, src, PAGE_SIZE, encoded, &len);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret || !len || len >= PAGE_SIZE)
		goto out;
	for (i = 0; i < N; i++) {
		struct charon_zs_object *o = new_object(pool, 1, encoded, len, crc);

		slot_init(&slots[i], 1);
		initialized++;
		if (IS_ERR(o)) {
			KUNIT_FAIL(test, "object allocation");
			goto out;
		}
		if (i == 0) {
			single = zs_get_total_pages(pool);
			object_charge = ksize(o);
		}
		ret = publish(&slots[i], 1, NULL, o);
		put_object(o);
		KUNIT_EXPECT_EQ(test, ret, 0);
		if (ret)
			goto out;
	}
	before = zs_get_total_pages(pool);
	kunit_info(test, "CHARON_ZS_BASELINE owners=%u compressed_bytes=%u single=%lu independent=%lu\n", N, len, single, before);
	KUNIT_EXPECT_GT(test, single, 0UL);
	KUNIT_EXPECT_GT(test, before, single);
	base = snapshot(&slots[0], &gen);
	KUNIT_EXPECT_NOT_NULL(test, base);
	if (!base)
		goto out;
	wrong = new_object(pool, 2, encoded, len, crc);
	if (IS_ERR(wrong)) {
		wrong = NULL;
		KUNIT_FAIL(test, "cross-domain fixture");
		goto out;
	}
	KUNIT_EXPECT_EQ(test, alias_prepare(base, wrong, req, local, encoded, a, b), -EXDEV);
	KUNIT_EXPECT_EQ(test, publish(&slots[0], gen, base, wrong), -EXDEV);
	put_object(wrong);
	wrong = NULL;
	reader = snapshot(&slots[1], &reader_gen);
	for (i = 1; i < N; i++) {
		old = snapshot(&slots[i], &gen);
		if (!old) {
			KUNIT_FAIL(test, "missing original");
			goto out;
		}
		ret = alias_prepare(base, old, req, local, encoded, a, b);
		KUNIT_EXPECT_EQ(test, ret, 0);
		if (ret)
			goto out;
		ret = publish(&slots[i], gen, old, base);
		KUNIT_EXPECT_EQ(test, ret, 0);
		if (ret)
			goto out;
		KUNIT_EXPECT_EQ(test, publish(&slots[i], gen, old, base), -ESTALE);
		put_object(old);
		old = NULL;
	}
	/* Reader retained an old independent payload across replacement. */
	KUNIT_EXPECT_EQ(test, restore(reader, req, local, encoded, a), 0);
	KUNIT_EXPECT_EQ(test, memcmp(src, a, PAGE_SIZE), 0);
	put_object(reader);
	reader = NULL;
	for (i = 0; i < N; i++) {
		old = snapshot(&slots[i], &gen);
		KUNIT_EXPECT_PTR_EQ(test, old, base);
		if (!old)
			goto out;
		KUNIT_EXPECT_EQ(test, restore(old, req, local, encoded, a), 0);
		KUNIT_EXPECT_EQ(test, memcmp(src, a, PAGE_SIZE), 0);
		put_object(old);
		old = NULL;
	}
	/* Every slot and this local base pin should own the same object. */
	KUNIT_EXPECT_EQ(test, refcount_read(&base->refs), N + 1U);
	after = settle_pages(pool, single);
	kunit_info(test, "CHARON_ZS_ALIAS pages_before=%lu pages_after=%lu owners=%u object_metadata=%zu slot_metadata=%zu single=%lu object_slab_charge=%lu\n",
		   before, after, N, sizeof(*base), sizeof(*slots), single, object_charge);
	KUNIT_EXPECT_EQ(test, after, single);
	KUNIT_EXPECT_LT(test, after, before);
out:
	put_object(old);
	put_object(reader);
	put_object(wrong);
	put_object(base);
	for (i = 0; i < initialized; i++) {
		old = snapshot(&slots[i], &gen);
		KUNIT_EXPECT_EQ(test, publish(&slots[i], gen, old, NULL), 0);
		put_object(old);
	}
	KUNIT_EXPECT_EQ(test, settle_pages(pool, 0), 0UL);
	zs_destroy_pool(pool);
free_req:
	acomp_request_free(req);
free_tfm:
	crypto_free_acomp(tfm);
}


/* Readers pin an object while a writer retires its slot and immediately
 * publishes a fresh allocation. Exercise real zsmalloc reads and final
 * frees on different guest CPUs. No live memcomp mutation in this fixture.
 */
#define RACE_LEN 1024
#define RACE_WRITES 256
struct charon_zs_race {
	struct charon_zs_slot *slot;
	struct completion first;
	atomic_t reads, errors;
	u8 *local;
};

static int race_reader(void *arg)
{
	struct charon_zs_race *r = arg;

	while (!kthread_should_stop()) {
		struct charon_zs_object *o;
		void *p;
		u64 gen;
		u8 expected;

		o = snapshot(r->slot, &gen);
		if (o) {
			/* Object metadata and storage stay immutable while pinned. */
			expected = (u8)o->crc;
			cond_resched();
			p = zs_obj_read_begin(o->pool, o->handle, r->local);
			if (o->len != RACE_LEN ||
			    (expected != 0x55 && expected != 0xaa) ||
			    memchr_inv(p, expected, RACE_LEN))
				atomic_inc(&r->errors);
			zs_obj_read_end(o->pool, o->handle, p);
			put_object(o);
			if (atomic_inc_return(&r->reads) == 1)
				complete(&r->first);
		}
		cond_resched();
	}
	return 0;
}

static void native_concurrent_publish(struct kunit *test)
{
	struct charon_zs_slot slot;
	struct charon_zs_race r[2] = {};
	struct task_struct *threads[2] = {};
	struct charon_zs_object *o, *old;
	struct zs_pool *pool;
	u8 *payload;
	u64 gen;
	unsigned int i, started = 0, writes = 0;
	int ret;

	payload = kunit_kmalloc(test, RACE_LEN, GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, payload);
	for (i = 0; i < ARRAY_SIZE(r); i++) {
		r[i].local = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
		KUNIT_ASSERT_NOT_NULL(test, r[i].local);
		r[i].slot = &slot;
		init_completion(&r[i].first);
		atomic_set(&r[i].reads, 0);
		atomic_set(&r[i].errors, 0);
	}
	pool = zs_create_pool("charon-zs-concurrency");
	KUNIT_ASSERT_NOT_NULL(test, pool);
	slot_init(&slot, 1);
	memset(payload, 0x55, RACE_LEN);
	o = new_object(pool, 1, payload, RACE_LEN, 0x55);
	if (IS_ERR(o)) {
		KUNIT_FAIL(test, "initial object allocation");
		goto out;
	}
	ret = publish(&slot, 1, NULL, o);
	put_object(o);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret)
		goto out;
	for (i = 0; i < ARRAY_SIZE(r); i++) {
		threads[i] = kthread_run(race_reader, &r[i], "charon-zs-r%u", i);
		if (IS_ERR(threads[i])) {
			KUNIT_FAIL(test, "reader startup");
			goto stop;
		}
		started++;
		if (!wait_for_completion_timeout(&r[i].first, 5 * HZ)) {
			KUNIT_FAIL(test, "reader failed to run");
			goto stop;
		}
	}
	for (i = 0; i < RACE_WRITES; i++) {
		u8 value = i & 1 ? 0x55 : 0xaa;

		memset(payload, value, RACE_LEN);
		o = new_object(pool, 1, payload, RACE_LEN, value);
		if (IS_ERR(o)) {
			KUNIT_FAIL(test, "replacement allocation");
			break;
		}
		old = snapshot(&slot, &gen);
		ret = publish(&slot, gen, old, o);
		put_object(o);
		put_object(old);
		KUNIT_EXPECT_EQ(test, ret, 0);
		if (ret)
			break;
		writes++;
		cond_resched();
	}
	KUNIT_EXPECT_EQ(test, writes, (unsigned int)RACE_WRITES);
stop:
	for (i = 0; i < started; i++) {
		kthread_stop(threads[i]);
		KUNIT_EXPECT_GT(test, atomic_read(&r[i].reads), 0);
		KUNIT_EXPECT_EQ(test, atomic_read(&r[i].errors), 0);
	}
	kunit_info(test, "CHARON_ZS_RACE writes=%u reads=%d/%d errors=%d/%d\n",
		   writes, atomic_read(&r[0].reads), atomic_read(&r[1].reads),
		   atomic_read(&r[0].errors), atomic_read(&r[1].errors));
out:
	old = snapshot(&slot, &gen);
	KUNIT_EXPECT_EQ(test, publish(&slot, gen, old, NULL), 0);
	put_object(old);
	KUNIT_EXPECT_EQ(test, settle_pages(pool, 0), 0UL);
	zs_destroy_pool(pool);
}

static struct kunit_case cases[] = {
	KUNIT_CASE(native_alias),
	KUNIT_CASE(native_concurrent_publish),
	{}
};
static struct kunit_suite suite = {
	.name = "charon-sddc-native-zs",
	.test_cases = cases,
};
kunit_test_suite(suite);
MODULE_LICENSE("GPL");
