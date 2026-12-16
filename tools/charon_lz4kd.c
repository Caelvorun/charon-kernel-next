// SPDX-License-Identifier: GPL-2.0-only
/*
 * Charon experimental adapter for the plain 4 KiB LZ4KD codec.
 * The underlying Huawei codec is imported separately at a fixed revision.
 * No persistent format, deduplication, or runtime compressor switching.
 */
#include <linux/err.h>
#include <linux/init.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/vmalloc.h>
#include <linux/lz4kd.h>
#include <crypto/internal/scompress.h>

static void *charon_lz4kd_alloc(void)
{
	void *p = vmalloc(lz4kd_encode_state_bytes_min());

	return p ? p : ERR_PTR(-ENOMEM);
}

static void charon_lz4kd_free(void *ctx)
{
	vfree(ctx);
}

static int charon_lz4kd_compress(struct crypto_scomp *tfm, const u8 *src,
				unsigned int slen, u8 *dst,
				unsigned int *dlen, void *ctx)
{
	int n;

	if (slen != PAGE_SIZE || !ctx)
		return -EINVAL;
	/*
	 * The original encoder needs space for its worst-case literal copy.
	 * memcomp supplies two pages. For a smaller destination, ask the
	 * caller to retain the original page rather than using partial data.
	 */
	if (*dlen < 2 * PAGE_SIZE)
		return -ENOSPC;
	n = lz4kd_encode(ctx, src, dst, slen, *dlen, PAGE_SIZE);
	if (n < 0)
		return -EINVAL;
	if (n == LZ4K_STATUS_INCOMPRESSIBLE || (unsigned int)n >= PAGE_SIZE)
		return -ENOSPC;
	if ((unsigned int)n > *dlen)
		return -EINVAL;
	*dlen = n;
	return 0;
}

static int charon_lz4kd_decompress(struct crypto_scomp *tfm, const u8 *src,
				  unsigned int slen, u8 *dst,
				  unsigned int *dlen, void *ctx)
{
	int n;

	if (slen < 5 || slen >= PAGE_SIZE || *dlen < PAGE_SIZE)
		return -EINVAL;
	/* Preserve the donor's plain-format header, not the old raw frame. */
	if (src[0] != 0)
		return -EINVAL;
	n = lz4kd_decode(src, dst, slen, PAGE_SIZE);
	if (n != PAGE_SIZE)
		return -EINVAL;
	*dlen = PAGE_SIZE;
	return 0;
}

static struct scomp_alg charon_lz4kd = {
	.streams = {
		.alloc_ctx = charon_lz4kd_alloc,
		.free_ctx = charon_lz4kd_free,
	},
	.compress = charon_lz4kd_compress,
	.decompress = charon_lz4kd_decompress,
	.base = {
		.cra_name = "lz4kd",
		.cra_driver_name = "charon-lz4kd-scomp",
		.cra_module = THIS_MODULE,
	},
};

static int __init charon_lz4kd_init(void)
{
	return crypto_register_scomp(&charon_lz4kd);
}

static void __exit charon_lz4kd_exit(void)
{
	crypto_unregister_scomp(&charon_lz4kd);
}

module_init(charon_lz4kd_init);
module_exit(charon_lz4kd_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Experimental Charon plain LZ4KD provider");
MODULE_ALIAS_CRYPTO("lz4kd");
