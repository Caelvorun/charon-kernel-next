// SPDX-License-Identifier: GPL-2.0-only
/*
 * Isolated MC16 research: packed writeback format and bounded codec choice.
 * No block I/O, no live memcomp hooks, no runtime switching of existing pages.
 */
#include <kunit/test.h>
#include <linux/err.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/zsmalloc.h>
#include <crypto/acompress.h>
#include "charon_wb_frame.h"
#include "charon_wb_pack.h"

enum charon_codec_id { CHARON_LZ4, CHARON_LZ4KD, CHARON_CODEC_NR };
struct charon_choice {
	u8 codec;
	unsigned int bytes, alloc_class;
};

/* Caller supplies actual codec results and a bounded background-work budget.
 * Never retry an expensive codec in foreground reclaim. Class must be
 * strictly smaller; shorter bytes alone do not imply allocator savings.
 */
static struct charon_choice choose_codec(struct charon_choice base,
					struct charon_choice alt,
					bool background, bool budget)
{
	if (!background || !budget || alt.codec != CHARON_LZ4KD ||
	    !alt.bytes || alt.bytes >= PAGE_SIZE || !base.bytes ||
	    alt.bytes >= base.bytes || alt.alloc_class >= base.alloc_class)
		return base;
	return alt;
}

static int codec_run(struct acomp_req *r, bool encode, const u8 *src,
		     unsigned int len, u8 *dst, unsigned int *out)
{
	int ret;

	acomp_request_set_callback(r, 0, NULL, NULL);
	acomp_request_set_src_nondma(r, src, len);
	acomp_request_set_dst_nondma(r, dst, *out);
	ret = encode ? crypto_acomp_compress(r) : crypto_acomp_decompress(r);
	*out = r->dlen;
	return ret;
}

static void packed_layout(struct kunit *test)
{
	u8 *block = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	u8 *a = kunit_kmalloc(test, 1000, GFP_KERNEL);
	u8 *b = kunit_kmalloc(test, 1500, GFP_KERNEL);
	const u8 *data = NULL;
	struct charon_pack_item items[] = {
		{ .data = a, .index = 10, .size = 1000, .priority = CHARON_LZ4 },
		{ .data = b, .index = 11, .size = 1500, .priority = CHARON_LZ4KD },
	};

	KUNIT_ASSERT_NOT_NULL(test, block);
	KUNIT_ASSERT_NOT_NULL(test, a);
	KUNIT_ASSERT_NOT_NULL(test, b);
	memset(a, 0x31, 1000);
	memset(b, 0x52, 1500);
	KUNIT_ASSERT_EQ(test, charon_pack_encode(block, PAGE_SIZE, items, 2, CHARON_CODEC_NR), 0);
	KUNIT_ASSERT_EQ(test, charon_pack_lookup(block, PAGE_SIZE, 10, 1000, CHARON_LZ4,
					       CHARON_CODEC_NR, &data), 0);
	KUNIT_EXPECT_EQ(test, memcmp(a, data, 1000), 0);
	KUNIT_ASSERT_EQ(test, charon_pack_lookup(block, PAGE_SIZE, 11, 1500, CHARON_LZ4KD,
					       CHARON_CODEC_NR, &data), 0);
	KUNIT_EXPECT_EQ(test, memcmp(b, data, 1500), 0);
	KUNIT_EXPECT_EQ(test, charon_pack_lookup(block, PAGE_SIZE, 11, 1500, CHARON_LZ4,
					       CHARON_CODEC_NR, &data), -EILSEQ);
	KUNIT_EXPECT_PTR_EQ(test, data, NULL);
	block[CHARON_PACK_HEADER + 2 * CHARON_PACK_ENTRY] ^= 1;
	KUNIT_EXPECT_EQ(test, charon_pack_lookup(block, PAGE_SIZE, 10, 1000, CHARON_LZ4,
					       CHARON_CODEC_NR, &data), -EILSEQ);
	KUNIT_EXPECT_PTR_EQ(test, data, NULL);
	memset(block, 0xa5, PAGE_SIZE);
	items[1].index = 10;
	KUNIT_EXPECT_EQ(test, charon_pack_encode(block, PAGE_SIZE, items, 2, CHARON_CODEC_NR), -EINVAL);
	KUNIT_EXPECT_PTR_EQ(test, memchr_inv(block, 0xa5, PAGE_SIZE), NULL);
	items[1].index = 11;
	items[1].size = 4096;
	KUNIT_EXPECT_EQ(test, charon_pack_encode(block, PAGE_SIZE, items, 2, CHARON_CODEC_NR), -ENOSPC);
	KUNIT_EXPECT_PTR_EQ(test, memchr_inv(block, 0xa5, PAGE_SIZE), NULL);

	memcpy(block + CHARON_WB_HEADER, a, 1000);
	charon_wb_frame_finish(block, PAGE_SIZE, 10, 1000, CHARON_LZ4);
	KUNIT_EXPECT_EQ(test, charon_wb_frame_verify(block, PAGE_SIZE, 10, 1000, CHARON_LZ4), 0);
	block[CHARON_WB_HEADER] ^= 1;
	KUNIT_EXPECT_EQ(test, charon_wb_frame_verify(block, PAGE_SIZE, 10, 1000, CHARON_LZ4), -EILSEQ);
}

static void policy_gate(struct kunit *test)
{
	struct charon_choice base = { CHARON_LZ4, 700, 12 };
	struct charon_choice alt = { CHARON_LZ4KD, 600, 10 };

	KUNIT_EXPECT_EQ(test, choose_codec(base, alt, false, true).codec, (u8)CHARON_LZ4);
	KUNIT_EXPECT_EQ(test, choose_codec(base, alt, true, false).codec, (u8)CHARON_LZ4);
	KUNIT_EXPECT_EQ(test, choose_codec(base, alt, true, true).codec, (u8)CHARON_LZ4KD);
	alt.alloc_class = base.alloc_class;
	KUNIT_EXPECT_EQ(test, choose_codec(base, alt, true, true).codec, (u8)CHARON_LZ4);
	alt.alloc_class = 10;
	alt.bytes = 0;
	KUNIT_EXPECT_EQ(test, choose_codec(base, alt, true, true).codec, (u8)CHARON_LZ4);
}

/* Exercise real compressors, real zsmalloc class lookup and immutable
 * per-payload codec IDs. No claims about the phone's workload or timings.
 */
static void codec_pack_roundtrip(struct kunit *test)
{
	struct crypto_acomp *tfm[CHARON_CODEC_NR] = { };
	struct acomp_req *req[CHARON_CODEC_NR] = { };
	struct charon_pack_item items[2];
	struct charon_choice c[CHARON_CODEC_NR];
	struct zs_pool *pool;
	u8 *src[2], *out[CHARON_CODEC_NR], *payload[2], *block, *restored;
	const u8 *data;
	unsigned int i, j, n;
	int ret;
	const char *names[] = { "lz4", "lz4kd" };

	block = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	restored = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, block);
	KUNIT_ASSERT_NOT_NULL(test, restored);
	for (i = 0; i < 2; i++) {
		src[i] = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
		out[i] = kunit_kmalloc(test, 2 * PAGE_SIZE, GFP_KERNEL);
		payload[i] = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
		KUNIT_ASSERT_NOT_NULL(test, src[i]);
		KUNIT_ASSERT_NOT_NULL(test, out[i]);
		KUNIT_ASSERT_NOT_NULL(test, payload[i]);
		for (j = 0; j < PAGE_SIZE; j++)
			src[i][j] = ((j % (127 + i * 4)) * 3 + i) & 255;
	}
	pool = zs_create_pool("charon-policy-fixture");
	KUNIT_ASSERT_NOT_NULL(test, pool);
	for (i = 0; i < CHARON_CODEC_NR; i++) {
		tfm[i] = crypto_alloc_acomp(names[i], 0, CRYPTO_ALG_ASYNC);
		if (IS_ERR(tfm[i])) {
			tfm[i] = NULL;
			KUNIT_FAIL(test, "codec unavailable");
			goto out;
		}
		req[i] = acomp_request_alloc(tfm[i]);
		if (!req[i]) {
			KUNIT_FAIL(test, "request unavailable");
			goto out;
		}
	}
	for (i = 0; i < 2; i++) {
		struct charon_choice selected;

		for (j = 0; j < CHARON_CODEC_NR; j++) {
			n = 2 * PAGE_SIZE;
			ret = codec_run(req[j], true, src[i], PAGE_SIZE, out[j], &n);
			if (ret || !n || n >= PAGE_SIZE) {
				KUNIT_FAIL(test, "unexpected codec result");
				goto out;
			}
			c[j] = (struct charon_choice) { j, n, zs_lookup_class_index(pool, n) };
		}
		selected = choose_codec(c[0], c[1], true, true);
		memcpy(payload[i], out[selected.codec], selected.bytes);
		items[i] = (struct charon_pack_item) {
			.data = payload[i], .index = i + 1,
			.size = selected.bytes, .priority = selected.codec,
		};
		kunit_info(test, "CHARON_POLICY page=%u lz4=%u/%u lz4kd=%u/%u selected=%u\n",
			   i, c[0].bytes, c[0].alloc_class, c[1].bytes, c[1].alloc_class, selected.codec);
	}
	ret = charon_pack_encode(block, PAGE_SIZE, items, 2, CHARON_CODEC_NR);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret)
		goto out;
	for (i = 0; i < 2; i++) {
		ret = charon_pack_lookup(block, PAGE_SIZE, items[i].index, items[i].size,
					 items[i].priority, CHARON_CODEC_NR, &data);
		KUNIT_EXPECT_EQ(test, ret, 0);
		if (ret)
			goto out;
		n = PAGE_SIZE;
		ret = codec_run(req[items[i].priority], false, data, items[i].size, restored, &n);
		KUNIT_EXPECT_EQ(test, ret, 0);
		KUNIT_EXPECT_EQ(test, n, (unsigned int)PAGE_SIZE);
		KUNIT_EXPECT_EQ(test, memcmp(src[i], restored, PAGE_SIZE), 0);
	}
out:
	for (i = 0; i < CHARON_CODEC_NR; i++) {
		if (req[i])
			acomp_request_free(req[i]);
		if (tfm[i])
			crypto_free_acomp(tfm[i]);
	}
	zs_destroy_pool(pool);
}

static struct kunit_case cases[] = {
	KUNIT_CASE(packed_layout),
	KUNIT_CASE(policy_gate),
	KUNIT_CASE(codec_pack_roundtrip),
	{}
};
static struct kunit_suite suite = {
	.name = "charon-zms-policy",
	.test_cases = cases,
};
kunit_test_suite(suite);
MODULE_LICENSE("GPL");
