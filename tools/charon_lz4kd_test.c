// SPDX-License-Identifier: GPL-2.0-only
#include <crypto/acompress.h>
#include <kunit/test.h>
#include <linux/mm.h>
#include <linux/string.h>
#include <linux/module.h>

static int run_req(struct acomp_req *req, bool encode, const u8 *src,
		   unsigned int slen, u8 *dst, unsigned int *dlen)
{
	int ret;

	acomp_request_set_callback(req, 0, NULL, NULL);
	acomp_request_set_src_nondma(req, src, slen);
	acomp_request_set_dst_nondma(req, dst, *dlen);
	ret = encode ? crypto_acomp_compress(req) : crypto_acomp_decompress(req);
	*dlen = req->dlen;
	return ret;
}

static void charon_lz4kd_roundtrip(struct kunit *test)
{
	struct crypto_acomp *tfm;
	struct acomp_req *req;
	u8 *src, *out, *restored;
	unsigned int i, j, len, decoded;
	u32 rng = 0x12345678;
	int ret, exact = 0;

	src = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	out = kunit_kmalloc(test, 2 * PAGE_SIZE, GFP_KERNEL);
	restored = kunit_kmalloc(test, PAGE_SIZE, GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, src);
	KUNIT_ASSERT_NOT_NULL(test, out);
	KUNIT_ASSERT_NOT_NULL(test, restored);
	tfm = crypto_alloc_acomp("lz4kd", 0, CRYPTO_ALG_ASYNC);
	KUNIT_ASSERT_FALSE(test, IS_ERR(tfm));
	req = acomp_request_alloc(tfm);
	if (!req) {
		KUNIT_FAIL(test, "acomp request allocation failed");
		crypto_free_acomp(tfm);
		return;
	}

	for (j = 0; j < 256; j++) {
		for (i = 0; i < PAGE_SIZE; i++) {
			rng ^= rng << 13;
			rng ^= rng >> 17;
			rng ^= rng << 5;
			switch (j % 4) {
			case 0: src[i] = 0; break;
			case 1: src[i] = i % 31; break;
			case 2: src[i] = (i % 256 < 16) ? rng : 0x42; break;
			default: src[i] = rng; break;
			}
		}
		len = 2 * PAGE_SIZE;
		ret = run_req(req, true, src, PAGE_SIZE, out, &len);
		if (ret == -ENOSPC) {
			KUNIT_EXPECT_EQ(test, j % 4, 3U);
			continue;
		}
		KUNIT_EXPECT_EQ(test, ret, 0);
		if (ret)
			continue;
		KUNIT_EXPECT_LT(test, len, (unsigned int)PAGE_SIZE);
		if (len >= PAGE_SIZE)
			continue;
		decoded = PAGE_SIZE;
		memset(restored, 0xa5, PAGE_SIZE);
		ret = run_req(req, false, out, len, restored, &decoded);
		KUNIT_EXPECT_EQ(test, ret, 0);
		KUNIT_EXPECT_EQ(test, decoded, (unsigned int)PAGE_SIZE);
		KUNIT_EXPECT_EQ(test, memcmp(src, restored, PAGE_SIZE), 0);
		if (!ret && !memcmp(src, restored, PAGE_SIZE))
			exact++;
	}
	KUNIT_EXPECT_GE(test, exact, 192);
	/* Invalid short input and insufficient encode capacity. */
	len = PAGE_SIZE;
	KUNIT_EXPECT_LT(test, run_req(req, false, src, 1, restored, &len), 0);
	len = PAGE_SIZE;
	KUNIT_EXPECT_EQ(test, run_req(req, true, src, PAGE_SIZE, out, &len), -ENOSPC);
	acomp_request_free(req);
	crypto_free_acomp(tfm);
}

static struct kunit_case charon_lz4kd_cases[] = {
	KUNIT_CASE(charon_lz4kd_roundtrip),
	{}
};
static struct kunit_suite charon_lz4kd_suite = {
	.name = "charon-lz4kd-acomp",
	.test_cases = charon_lz4kd_cases,
};
kunit_test_suite(charon_lz4kd_suite);
MODULE_LICENSE("GPL");
