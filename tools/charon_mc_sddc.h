/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef CHARON_MC_SDDC_H
#define CHARON_MC_SDDC_H
#include <crypto/acompress.h>
#include "charon_sddc_record.h"

/* All buffers are disjoint and owned by one sleepable research context.
 * The active memcomp entry owner is gated by CHARON_MEMCOMP_SDDC=1. */
struct charon_mc_sddc_workspace {
	u8 *raw;       /* PAGE_SIZE */
	u8 *scratch;   /* PAGE_SIZE */
	u8 *verify;    /* PAGE_SIZE */
	u8 *trial;     /* 2 * PAGE_SIZE */
	u8 *frame;     /* PAGE_SIZE */
};

int charon_mc_sddc_admit(struct charon_sddc_pool *pool,
			 struct acomp_req *req, u64 domain, u32 tag,
			 const u8 *page, const u8 *payload, unsigned int len,
			 u8 *raw, struct charon_sddc_base **out);
int charon_mc_sddc_prepare(struct charon_sddc_pool *pool,
			   struct charon_sddc_budget *budget,
			   struct acomp_req *req, u64 domain, u32 tag,
			   u64 generation, const u8 *page,
			   unsigned int independent_len,
			   unsigned int metadata, unsigned int min_gain,
			   struct charon_mc_sddc_workspace *ws,
			   struct charon_sddc_record **out);
int charon_mc_sddc_restore(struct charon_sddc_record *record,
			   struct acomp_req *req,
			   struct charon_mc_sddc_workspace *ws, u8 *page);
#endif
