// SPDX-License-Identifier: GPL-2.0-only
#include <kunit/test.h>
#include <linux/err.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/string.h>
#include "charon_mc_sddc.h"
#include "charon_sddc_delta.h"

static int compress(struct acomp_req *req, const u8 *src, u8 *dst,
		    unsigned int *len)
{
	int ret;
	acomp_request_set_callback(req, 0, NULL, NULL);
	acomp_request_set_src_nondma(req, src, PAGE_SIZE);
	acomp_request_set_dst_nondma(req, dst, 2 * PAGE_SIZE);
	ret = crypto_acomp_compress(req);
	*len = req->dlen;
	return ret;
}

static void alias_delta_transactions(struct kunit *test)
{
	struct charon_sddc_pool pool;
	struct charon_sddc_budget budget;
	struct charon_sddc_slot slot = { .generation = 1, .domain = 7 };
	struct charon_sddc_base *base = NULL;
	struct charon_sddc_record *alias = NULL, *delta = NULL, *old = NULL;
	struct charon_sddc_record *reader = NULL, *wrong = NULL;
	struct charon_mc_sddc_workspace ws;
	struct crypto_acomp *tfm;
	struct acomp_req *req;
	u8 *src, *target, *compressed, *output;
	u32 rng = 0x1234abcd;
	unsigned int i, len, target_len;
	int ret;

	src = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	target = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	compressed = kunit_kmalloc(test, 2 * PAGE_SIZE, GFP_KERNEL);
	output = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	ws.raw = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	ws.scratch = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	ws.verify = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	ws.trial = kunit_kmalloc(test, 2 * PAGE_SIZE, GFP_KERNEL);
	ws.frame = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, src);
	KUNIT_ASSERT_NOT_NULL(test, target);
	KUNIT_ASSERT_NOT_NULL(test, compressed);
	KUNIT_ASSERT_NOT_NULL(test, output);
	KUNIT_ASSERT_NOT_NULL(test, ws.raw);
	KUNIT_ASSERT_NOT_NULL(test, ws.scratch);
	KUNIT_ASSERT_NOT_NULL(test, ws.verify);
	KUNIT_ASSERT_NOT_NULL(test, ws.trial);
	KUNIT_ASSERT_NOT_NULL(test, ws.frame);
	for (i = 0; i < 1024; i++) {
		rng ^= rng << 13;
		rng ^= rng >> 17;
		rng ^= rng << 5;
		src[i] = rng;
	}
	for (i = 1024; i < PAGE_SIZE; i += 1024)
		memcpy(src + i, src, 1024);
	memcpy(target, src, PAGE_SIZE);
	target[100] ^= 1;
	target[3100] ^= 2;
	tfm = crypto_alloc_acomp("lz4kd", 0, CRYPTO_ALG_ASYNC);
	KUNIT_ASSERT_FALSE(test, IS_ERR(tfm));
	req = acomp_request_alloc(tfm);
	if (!req) {
		KUNIT_FAIL(test, "request allocation failed");
		crypto_free_acomp(tfm);
		return;
	}
	charon_sddc_pool_init(&pool, 64 * 1024);
	ret = charon_sddc_budget_init(&budget, 64 * 1024);
	if (ret) {
		KUNIT_FAIL(test, "budget initialization failed");
		goto out;
	}
	ret = compress(req, src, compressed, &len);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret) goto out;
	ret = charon_mc_sddc_admit(&pool, req, 7, 1, src, compressed,
				  len, ws.raw, &base);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret) goto out;
	ret = charon_mc_sddc_prepare(&pool, &budget, req, 7, 1, 1,
				    src, len, 64, 32, &ws, &alias);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret) goto out;
	ret = charon_mc_sddc_restore(alias, req, &ws, output);
	KUNIT_EXPECT_EQ(test, ret, 0);
	KUNIT_EXPECT_EQ(test, memcmp(src, output, PAGE_SIZE), 0);
	ret = charon_sddc_slot_publish(&slot, alias, &old);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret) goto out;
	KUNIT_EXPECT_PTR_EQ(test, old, NULL);
	ret = compress(req, target, compressed, &target_len);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret) goto out;
	ret = charon_mc_sddc_prepare(&pool, &budget, req, 8, 1, 2,
				    target, target_len, 64, 32, &ws, &wrong);
	KUNIT_EXPECT_EQ(test, ret, -ENOSPC);
	KUNIT_EXPECT_PTR_EQ(test, wrong, NULL);
	ret = charon_mc_sddc_prepare(&pool, &budget, req, 7, 1, 2,
				    target, target_len, 64, 32, &ws, &delta);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret) goto out;
	reader = charon_sddc_slot_snapshot(&slot);
	ret = charon_sddc_slot_publish(&slot, delta, &old);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret) goto out;
	charon_sddc_record_put(old);
	old = NULL;
	KUNIT_EXPECT_EQ(test, charon_sddc_slot_publish(&slot, alias, &old), -ESTALE);
	KUNIT_EXPECT_EQ(test, charon_mc_sddc_restore(reader, req, &ws, output), 0);
	KUNIT_EXPECT_EQ(test, memcmp(src, output, PAGE_SIZE), 0);
	KUNIT_EXPECT_EQ(test, charon_mc_sddc_restore(delta, req, &ws, output), 0);
	KUNIT_EXPECT_EQ(test, memcmp(target, output, PAGE_SIZE), 0);
	/* Insufficient byte budget must never publish a new record. */
	KUNIT_EXPECT_EQ(test, charon_mc_sddc_prepare(&pool, &budget, req,
		7, 1, 3, target, target_len, target_len, 1, &ws, &wrong), -ENOSPC);
out:
	charon_sddc_record_put(old);
	old = NULL;
	charon_sddc_slot_invalidate(&slot, 7, &old);
	charon_sddc_record_put(old);
	charon_sddc_record_put(wrong);
	charon_sddc_record_put(reader);
	charon_sddc_record_put(delta);
	charon_sddc_record_put(alias);
	charon_sddc_base_put(base);
	KUNIT_EXPECT_EQ(test, charon_sddc_pool_close(&pool), 0);
	KUNIT_EXPECT_EQ(test, atomic_long_read(&budget.bytes), 0L);
	acomp_request_free(req);
	crypto_free_acomp(tfm);
}

static struct kunit_case cases[] = {
	KUNIT_CASE(alias_delta_transactions),
	{}
};
static struct kunit_suite suite = {
	.name = "charon-memcomp-sddc",
	.test_cases = cases,
};
kunit_test_suite(suite);
MODULE_LICENSE("GPL");
