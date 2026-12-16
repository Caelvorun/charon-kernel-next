// SPDX-License-Identifier: GPL-2.0-only
/* 6.18 acomp adapter for the independent Charon SDC1 research format.
 * This is not the proprietary LZ4KDS format and has no live reclaim hooks. */
#include <linux/crc32.h>
#include <linux/errno.h>
#include <linux/kernel.h>
#include <linux/mm.h>
#include <linux/string.h>
#include "charon_sddc_delta.h"
#include "charon_mc_sddc.h"

struct mc_codec {
	struct acomp_req *req;
	u8 *trial;
};

static int mc_run(struct acomp_req *req, bool compress, const u8 *src,
		  unsigned int slen, u8 *dst, unsigned int *len)
{
	int ret;
	acomp_request_set_callback(req, 0, NULL, NULL);
	acomp_request_set_src_nondma(req, src, slen);
	acomp_request_set_dst_nondma(req, dst, *len);
	ret = compress ? crypto_acomp_compress(req) : crypto_acomp_decompress(req);
	*len = req->dlen;
	return ret;
}

static int mc_compress(void *arg, const u8 *src, u8 *dst, unsigned int *len)
{
	struct mc_codec *ctx = arg;
	unsigned int n = 2 * SDDC_PAGE_SIZE;
	int ret;

	ret = mc_run(ctx->req, true, src, SDDC_PAGE_SIZE, ctx->trial, &n);
	if (ret)
		return ret;
	if (!n || n > *len)
		return -ENOSPC;
	memcpy(dst, ctx->trial, n);
	*len = n;
	return 0;
}

static int mc_decompress(void *arg, const u8 *src, unsigned int len, u8 *dst)
{
	struct mc_codec *ctx = arg;
	unsigned int n = SDDC_PAGE_SIZE;
	int ret = mc_run(ctx->req, false, src, len, dst, &n);

	return ret ? ret : n == SDDC_PAGE_SIZE ? 0 : -EIO;
}

static bool mc_valid_req(struct acomp_req *req)
{
	struct crypto_tfm *tfm;

	if (!req || PAGE_SIZE != SDDC_PAGE_SIZE)
		return false;
	tfm = crypto_acomp_tfm(crypto_acomp_reqtfm(req));
	return !strcmp(crypto_tfm_alg_driver_name(tfm), "charon-lz4kd-scomp");
}

static int load_base(struct mc_codec *ctx, struct charon_sddc_base *base,
		     u8 *raw, u64 *gen)
{
	unsigned int len;
	u32 crc;
	const u8 *payload = charon_sddc_base_payload(base, &len, &crc, gen);
	int ret = mc_decompress(ctx, payload, len, raw);

	if (ret)
		return ret;
	return (crc32_le(~0U, raw, PAGE_SIZE) ^ ~0U) == crc ? 0 : -EIO;
}

int charon_mc_sddc_admit(struct charon_sddc_pool *pool,
			 struct acomp_req *req, u64 domain, u32 tag,
			 const u8 *page, const u8 *payload, unsigned int len,
			 u8 *raw, struct charon_sddc_base **out)
{
	struct mc_codec ctx = { .req = req };
	struct charon_sddc_signature sig;
	int ret;

	if (!out)
		return -EINVAL;
	*out = NULL;
	if (!pool || !mc_valid_req(req) || !page || !payload || !raw ||
	    !len || len >= PAGE_SIZE)
		return -EINVAL;
	ret = mc_decompress(&ctx, payload, len, raw);
	if (ret || memcmp(page, raw, PAGE_SIZE))
		return ret ? ret : -EIO;
	charon_sddc_signature(page, &sig);
	return charon_sddc_pool_insert_signed(pool, domain, tag,
			crc32_le(~0U, page, PAGE_SIZE) ^ ~0U,
			payload, len, &sig, out);
}

int charon_mc_sddc_prepare(struct charon_sddc_pool *pool,
			   struct charon_sddc_budget *budget,
			   struct acomp_req *req, u64 domain, u32 tag,
			   u64 generation, const u8 *page,
			   unsigned int independent_len,
			   unsigned int metadata, unsigned int min_gain,
			   struct charon_mc_sddc_workspace *ws,
			   struct charon_sddc_record **out)
{
	struct charon_sddc_base *candidates[CHARON_SDDC_CANDIDATES];
	struct charon_sddc_signature sig;
	struct mc_codec ctx = { .req = req };
	struct sddc_codec codec = { .ctx = &ctx, .compress = mc_compress,
				    .decompress = mc_decompress };
	unsigned int i, n, cap, len, best = 0;
	int ret = -ENOSPC;

	if (!out)
		return -EINVAL;
	*out = NULL;
	if (!pool || !budget || !mc_valid_req(req) || !page || !ws ||
	    !ws->raw || !ws->scratch || !ws->verify || !ws->trial || !ws->frame ||
	    !generation || generation == U64_MAX ||
	    !independent_len || independent_len > PAGE_SIZE)
		return -EINVAL;
	if (metadata >= independent_len || min_gain >= independent_len - metadata)
		return -ENOSPC;
	cap = independent_len - metadata - min_gain;
	if (cap < SDDC_HEADER_SIZE)
		return -ENOSPC;
	ctx.trial = ws->trial;
	charon_sddc_signature(page, &sig);
	n = charon_sddc_pool_ranked(pool, domain, tag, &sig, candidates,
				    ARRAY_SIZE(candidates));
	for (i = 0; i < n; i++) {
		struct charon_sddc_record *candidate;
		u64 gen;

		if (load_base(&ctx, candidates[i], ws->raw, &gen) ||
		    !charon_sddc_base_matches(candidates[i], domain, gen))
			continue;
		if (charon_sddc_encode(ws->raw, page, &codec, ws->scratch,
				       ws->frame, cap, &len))
			continue;
		if (best && len >= best)
			continue;
		if (charon_sddc_decode(ws->raw, &codec, ws->frame, len,
				       ws->scratch, ws->verify) ||
		    memcmp(ws->verify, page, PAGE_SIZE))
			continue;
		/* Charge the immutable frame and pin the base before returning.
		 * The owner must revalidate generation under its entry lock. */
		if (charon_sddc_record_new(budget, candidates[i], gen, domain,
					   generation, ws->frame, len, &candidate))
			continue;
		charon_sddc_record_put(*out);
		*out = candidate;
		best = len;
		ret = 0;
	}
	for (i = 0; i < n; i++)
		charon_sddc_base_put(candidates[i]);
	return ret;
}

int charon_mc_sddc_restore(struct charon_sddc_record *record,
			   struct acomp_req *req,
			   struct charon_mc_sddc_workspace *ws, u8 *page)
{
	struct mc_codec ctx = { .req = req };
	struct sddc_codec codec = { .ctx = &ctx, .decompress = mc_decompress };

	if (!record || !mc_valid_req(req) || !ws || !ws->raw || !ws->scratch || !page)
		return -EINVAL;
	return charon_sddc_record_read(record, &codec, ws->raw, ws->scratch, page);
}
