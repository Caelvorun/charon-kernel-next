// SPDX-License-Identifier: GPL-2.0-only
/*
 * Offline repeatable recovery & fail-closed corruption tests for the
 * independent Charon SDC1 delta codec (CHARON_PLAN L2 / M04H-M07 gap).
 *
 * This exercises the open Charon SDC1 format only; it does not claim
 * wire or bit-level compatibility with proprietary LZ4KDS/ZMS formats.
 */
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "charon_sddc_delta.h"

#define SDDC_MAGIC_VAL 0x31434453U /* "SDC1" */
#define KIND_ALIAS 0U
#define KIND_XOR_LZ4KD 1U
#define KIND_XOR_RUNS 2U
#define SENTINEL 0xA5U

static unsigned int g_passed = 0;

#define CHECK(cond, msg) do { \
	if (!(cond)) { \
		fprintf(stderr, "FAIL [%s:%d]: %s\n", __func__, __LINE__, msg); \
		exit(1); \
	} \
} while (0)

static u32 crc32_ref(const u8 *p, unsigned int n)
{
	u32 crc = ~0U;
	unsigned int i, b;

	for (i = 0; i < n; i++) {
		crc ^= p[i];
		for (b = 0; b < 8; b++)
			crc = (crc >> 1) ^ (0xedb88320U & (0U - (crc & 1U)));
	}
	return crc ^ ~0U;
}

static u32 read_le32(const u8 *p)
{
	return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

static void write_le32(u8 *p, u32 v)
{
	p[0] = (u8)v;
	p[1] = (u8)(v >> 8);
	p[2] = (u8)(v >> 16);
	p[3] = (u8)(v >> 24);
}

static void fill_pattern(u8 *buf, u32 seed)
{
	u32 rng = seed;
	unsigned int i;

	for (i = 0; i < SDDC_PAGE_SIZE; i++) {
		rng ^= rng << 13;
		rng ^= rng >> 17;
		rng ^= rng << 5;
		buf[i] = (u8)rng;
	}
}

static void check_sentinel_intact(const u8 *buf, const char *ctx)
{
	unsigned int i;

	for (i = 0; i < SDDC_PAGE_SIZE; i++) {
		if (buf[i] != SENTINEL) {
			fprintf(stderr, "FAIL [%s]: destination mutated at byte %u (got 0x%02x)\n",
				ctx, i, buf[i]);
			exit(1);
		}
	}
}

struct mock_codec_state {
	int compress_ret;
	int decompress_ret;
	int clobber_on_fail;
	int over_budget_return_zero;
	int corrupt_decode_byte;
	unsigned int compress_calls;
	unsigned int decompress_calls;
};

static int mock_compress(void *arg, const u8 *src, u8 *dst, unsigned int *len)
{
	struct mock_codec_state *st = arg;
	unsigned int i;
	u8 val;

	st->compress_calls++;
	if (st->clobber_on_fail && *len > 0)
		memset(dst, 0xEE, *len);
	if (st->over_budget_return_zero) {
		*len = *len + 1;
		return 0;
	}
	if (st->compress_ret)
		return st->compress_ret;

	/* Compact 5-byte token when src[0..255] is uniform non-zero and rest zero. */
	val = src[0];
	if (!val || *len < 5)
		return -ENOSPC;
	for (i = 0; i < 256; i++) {
		if (src[i] != val)
			return -ENOSPC;
	}
	for (i = 256; i < SDDC_PAGE_SIZE; i++) {
		if (src[i] != 0)
			return -ENOSPC;
	}
	dst[0] = 0x5A;
	dst[1] = 0xA5;
	dst[2] = 0x01;
	dst[3] = 0x00;
	dst[4] = val;
	*len = 5;
	return 0;
}

static int mock_decompress(void *arg, const u8 *src, unsigned int len, u8 *dst)
{
	struct mock_codec_state *st = arg;

	st->decompress_calls++;
	if (st->decompress_ret)
		return st->decompress_ret;
	if (len != 5 || src[0] != 0x5A || src[1] != 0xA5 || src[2] != 0x01 || src[3] != 0x00)
		return -EINVAL;
	memset(dst, 0, SDDC_PAGE_SIZE);
	memset(dst, src[4], 256);
	if (st->corrupt_decode_byte)
		dst[42] ^= 0x01;
	return 0;
}

static void test_corrupt_header_and_kind(void)
{
	u8 base[SDDC_PAGE_SIZE], scratch[SDDC_PAGE_SIZE], out[SDDC_PAGE_SIZE];
	u8 frame[SDDC_MAX_FRAME + 16];
	unsigned int used = 0;

	fill_pattern(base, 0x11223344U);
	CHECK(charon_sddc_encode(base, base, NULL, scratch, frame, sizeof(frame), &used) == 0,
	      "encode alias");
	CHECK(used == SDDC_HEADER_SIZE, "alias frame size");

	/* Bad magic */
	frame[0] ^= 0x01;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == -EINVAL, "bad magic");
	check_sentinel_intact(out, "bad magic");
	frame[0] ^= 0x01;

	/* Truncated / oversized frame length */
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, SDDC_HEADER_SIZE - 1, scratch, out) == -EINVAL,
	      "short len");
	check_sentinel_intact(out, "short len");
	CHECK(charon_sddc_decode(base, NULL, frame, SDDC_MAX_FRAME + 1, scratch, out) == -EINVAL,
	      "oversized len");
	check_sentinel_intact(out, "oversized len");

	/* Payload length mismatch */
	write_le32(frame + 8, 4);
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == -EIO,
	      "payload len mismatch");
	check_sentinel_intact(out, "payload len mismatch");

	/* Alias with non-zero payload */
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, used + 4, scratch, out) == -EINVAL,
	      "alias with non-zero payload");
	check_sentinel_intact(out, "alias non-zero payload");

	/* Unknown frame kind */
	write_le32(frame + 4, 99);
	write_le32(frame + 8, 0);
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == -EINVAL, "unknown kind");
	check_sentinel_intact(out, "unknown kind");

	/* SDDC_XOR_RUNS with zero payload */
	write_le32(frame + 4, KIND_XOR_RUNS);
	write_le32(frame + 8, 0);
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == -EINVAL,
	      "empty xor runs");
	check_sentinel_intact(out, "empty xor runs");

	g_passed++;
}

static void test_base_crc_mismatch_fail_closed(void)
{
	u8 base[SDDC_PAGE_SIZE], target[SDDC_PAGE_SIZE], bad_base[SDDC_PAGE_SIZE];
	u8 scratch[SDDC_PAGE_SIZE], out[SDDC_PAGE_SIZE], frame[SDDC_MAX_FRAME];
	unsigned int used = 0;

	fill_pattern(base, 0x22334455U);
	memcpy(target, base, SDDC_PAGE_SIZE);
	target[128] ^= 0x55;
	target[2048] ^= 0xAA;

	CHECK(charon_sddc_encode(base, target, NULL, scratch, frame, sizeof(frame), &used) == 0,
	      "encode sparse");
	CHECK(read_le32(frame + 4) == KIND_XOR_RUNS, "expected sparse runs");

	memcpy(bad_base, base, SDDC_PAGE_SIZE);
	bad_base[4095] ^= 0x01;

	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(bad_base, NULL, frame, used, scratch, out) == -EIO,
	      "decode rejects bad base");
	check_sentinel_intact(out, "decode bad base");

	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode_sparse(frame, used, bad_base, out) == -EIO,
	      "decode_sparse rejects bad base");
	check_sentinel_intact(out, "decode_sparse bad base");

	/* Recovery with intact base succeeds */
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == 0, "recover valid base");
	CHECK(memcmp(out, target, SDDC_PAGE_SIZE) == 0, "exact target after recovery");
	g_passed++;
}

static void test_target_crc_mismatch_fail_closed(void)
{
	u8 base[SDDC_PAGE_SIZE], target[SDDC_PAGE_SIZE];
	u8 scratch[SDDC_PAGE_SIZE], out[SDDC_PAGE_SIZE], frame[SDDC_MAX_FRAME];
	unsigned int used = 0;

	fill_pattern(base, 0x33445566U);
	memcpy(target, base, SDDC_PAGE_SIZE);
	target[512] ^= 0x13;
	target[513] ^= 0x37;

	CHECK(charon_sddc_encode(base, target, NULL, scratch, frame, sizeof(frame), &used) == 0,
	      "encode target");

	/* Flip a bit inside the encoded XOR run payload (keeps run byte non-zero) */
	frame[SDDC_HEADER_SIZE + 4] ^= 0x02;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == -EIO,
	      "corrupted run payload rejected");
	check_sentinel_intact(out, "corrupted run payload");

	/* Restore payload, flip stored target CRC */
	frame[SDDC_HEADER_SIZE + 4] ^= 0x02;
	frame[16] ^= 0x80;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == -EIO,
	      "corrupted target crc rejected");
	check_sentinel_intact(out, "corrupted target crc");

	g_passed++;
}

static void test_malformed_sparse_runs_fail_closed(void)
{
	u8 base[SDDC_PAGE_SIZE], scratch[SDDC_PAGE_SIZE], out[SDDC_PAGE_SIZE];
	u8 frame[SDDC_HEADER_SIZE + 32];
	u32 base_crc;

	fill_pattern(base, 0x44556677U);
	base_crc = crc32_ref(base, SDDC_PAGE_SIZE);

	write_le32(frame, SDDC_MAGIC_VAL);
	write_le32(frame + 4, KIND_XOR_RUNS);
	write_le32(frame + 12, base_crc);
	write_le32(frame + 16, 0xDEADBEEFU);

	/* 1) Truncated run header (3 bytes < 4) */
	write_le32(frame + 8, 3);
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, SDDC_HEADER_SIZE + 3, scratch, out) == -EINVAL,
	      "truncated run header");
	check_sentinel_intact(out, "truncated run header");

	/* 2) Zero-length run (start=0, size=0) */
	write_le32(frame + 8, 4);
	frame[SDDC_HEADER_SIZE + 0] = 0; frame[SDDC_HEADER_SIZE + 1] = 0;
	frame[SDDC_HEADER_SIZE + 2] = 0; frame[SDDC_HEADER_SIZE + 3] = 0;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, SDDC_HEADER_SIZE + 4, scratch, out) == -EINVAL,
	      "zero-length run");
	check_sentinel_intact(out, "zero-length run");

	/* 3) Overlapping / out-of-order runs: [10..14) then [12..14) */
	write_le32(frame + 8, 14);
	frame[SDDC_HEADER_SIZE + 0] = 10; frame[SDDC_HEADER_SIZE + 1] = 0;
	frame[SDDC_HEADER_SIZE + 2] = 4;  frame[SDDC_HEADER_SIZE + 3] = 0;
	frame[SDDC_HEADER_SIZE + 4] = 1;  frame[SDDC_HEADER_SIZE + 5] = 2;
	frame[SDDC_HEADER_SIZE + 6] = 3;  frame[SDDC_HEADER_SIZE + 7] = 4;
	frame[SDDC_HEADER_SIZE + 8] = 12; frame[SDDC_HEADER_SIZE + 9] = 0;
	frame[SDDC_HEADER_SIZE + 10] = 2; frame[SDDC_HEADER_SIZE + 11] = 0;
	frame[SDDC_HEADER_SIZE + 12] = 5; frame[SDDC_HEADER_SIZE + 13] = 6;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, SDDC_HEADER_SIZE + 14, scratch, out) == -EINVAL,
	      "overlapping runs");
	check_sentinel_intact(out, "overlapping runs");

	/* 4) Out-of-bounds run: start=4094, size=4 */
	write_le32(frame + 8, 8);
	frame[SDDC_HEADER_SIZE + 0] = (u8)(4094 & 0xff);
	frame[SDDC_HEADER_SIZE + 1] = (u8)(4094 >> 8);
	frame[SDDC_HEADER_SIZE + 2] = 4; frame[SDDC_HEADER_SIZE + 3] = 0;
	frame[SDDC_HEADER_SIZE + 4] = 1; frame[SDDC_HEADER_SIZE + 5] = 1;
	frame[SDDC_HEADER_SIZE + 6] = 1; frame[SDDC_HEADER_SIZE + 7] = 1;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, SDDC_HEADER_SIZE + 8, scratch, out) == -EINVAL,
	      "out-of-bounds run");
	check_sentinel_intact(out, "out-of-bounds run");

	/* 5) Run size exceeds remaining payload */
	write_le32(frame + 8, 6);
	frame[SDDC_HEADER_SIZE + 0] = 0; frame[SDDC_HEADER_SIZE + 1] = 0;
	frame[SDDC_HEADER_SIZE + 2] = 8; frame[SDDC_HEADER_SIZE + 3] = 0;
	frame[SDDC_HEADER_SIZE + 4] = 1; frame[SDDC_HEADER_SIZE + 5] = 1;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, SDDC_HEADER_SIZE + 6, scratch, out) == -EINVAL,
	      "run exceeds payload");
	check_sentinel_intact(out, "run exceeds payload");

	/* 6) Zero byte inside non-zero XOR run */
	write_le32(frame + 8, 6);
	frame[SDDC_HEADER_SIZE + 0] = 0; frame[SDDC_HEADER_SIZE + 1] = 0;
	frame[SDDC_HEADER_SIZE + 2] = 2; frame[SDDC_HEADER_SIZE + 3] = 0;
	frame[SDDC_HEADER_SIZE + 4] = 1; frame[SDDC_HEADER_SIZE + 5] = 0;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, SDDC_HEADER_SIZE + 6, scratch, out) == -EINVAL,
	      "zero byte inside run");
	check_sentinel_intact(out, "zero byte inside run");

	g_passed++;
}

static void test_codec_decompress_failure_and_corruption_recovery(void)
{
	u8 base[SDDC_PAGE_SIZE], target[SDDC_PAGE_SIZE];
	u8 scratch[SDDC_PAGE_SIZE], out[SDDC_PAGE_SIZE], frame[SDDC_MAX_FRAME];
	struct mock_codec_state st = {0};
	struct sddc_codec codec = {
		.ctx = &st,
		.compress = mock_compress,
		.decompress = mock_decompress,
	};
	unsigned int i, used = 0;

	fill_pattern(base, 0x55667788U);
	memcpy(target, base, SDDC_PAGE_SIZE);
	for (i = 0; i < 256; i++)
		target[i] ^= 0x3C;

	CHECK(charon_sddc_encode(base, target, &codec, scratch, frame, sizeof(frame), &used) == 0,
	      "encode xor_lz4kd");
	CHECK(read_le32(frame + 4) == KIND_XOR_LZ4KD, "expected KIND_XOR_LZ4KD");
	CHECK(used == SDDC_HEADER_SIZE + 5, "expected compact 5-byte codec payload");

	/* Missing codec rejected */
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == -EINVAL,
	      "null codec rejected");
	check_sentinel_intact(out, "null codec");

	/* Codec decompress error propagated fail-closed */
	st.decompress_ret = -EIO;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, &codec, frame, used, scratch, out) == -EIO,
	      "decompress error propagated");
	check_sentinel_intact(out, "decompress error");
	st.decompress_ret = 0;

	/* Silent 1-bit corruption from codec caught by target CRC */
	st.corrupt_decode_byte = 1;
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode(base, &codec, frame, used, scratch, out) == -EIO,
	      "corrupt codec output caught by crc");
	check_sentinel_intact(out, "corrupt codec output");
	st.corrupt_decode_byte = 0;

	/* Clean recovery on subsequent decode */
	CHECK(charon_sddc_decode(base, &codec, frame, used, scratch, out) == 0,
	      "healthy decode recovery");
	CHECK(memcmp(out, target, SDDC_PAGE_SIZE) == 0, "exact target restored");

	g_passed++;
}

static void test_codec_compress_clobber_fallback_recovery(void)
{
	u8 base[SDDC_PAGE_SIZE], target[SDDC_PAGE_SIZE];
	u8 scratch[SDDC_PAGE_SIZE], out[SDDC_PAGE_SIZE], frame[SDDC_MAX_FRAME];
	struct mock_codec_state st = {0};
	struct sddc_codec codec = {
		.ctx = &st,
		.compress = mock_compress,
		.decompress = mock_decompress,
	};
	unsigned int i, used = 0;

	fill_pattern(base, 0x66778899U);
	memcpy(target, base, SDDC_PAGE_SIZE);
	/* 200 single-byte deltas -> runs_encode = 1000 bytes (>= 128), triggers codec trial */
	for (i = 0; i < 200; i++)
		target[i * 16] ^= 0x7F;

	/* Sub-case A: codec clobbers output buffer and returns -ENOSPC */
	st.compress_ret = -ENOSPC;
	st.clobber_on_fail = 1;
	CHECK(charon_sddc_encode(base, target, &codec, scratch, frame, 2048, &used) == 0,
	      "fallback after clobber + ENOSPC");
	CHECK(st.compress_calls == 1, "codec compress invoked");
	CHECK(read_le32(frame + 4) == KIND_XOR_RUNS, "fell back to KIND_XOR_RUNS");
	CHECK(used == SDDC_HEADER_SIZE + 1000, "regenerated sparse size");
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == 0,
	      "decode regenerated sparse frame");
	CHECK(memcmp(out, target, SDDC_PAGE_SIZE) == 0, "exact target after clobber fallback");

	/* Sub-case B: codec clobbers output buffer and returns 0 with len > limit */
	st.compress_ret = 0;
	st.over_budget_return_zero = 1;
	used = 0;
	CHECK(charon_sddc_encode(base, target, &codec, scratch, frame, 2048, &used) == 0,
	      "fallback after clobber + over-budget");
	CHECK(st.compress_calls == 2, "codec compress invoked twice");
	CHECK(read_le32(frame + 4) == KIND_XOR_RUNS, "fell back to KIND_XOR_RUNS on over-budget");
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == 0,
	      "decode regenerated sparse frame B");
	CHECK(memcmp(out, target, SDDC_PAGE_SIZE) == 0, "exact target after over-budget fallback");

	g_passed++;
}

static void test_decode_sparse_guards_and_fail_closed(void)
{
	u8 base[SDDC_PAGE_SIZE], base_work[SDDC_PAGE_SIZE], target[SDDC_PAGE_SIZE];
	u8 scratch[SDDC_PAGE_SIZE], out[SDDC_PAGE_SIZE], frame[SDDC_MAX_FRAME];
	unsigned int used = 0;

	fill_pattern(base, 0x778899AAU);
	memcpy(target, base, SDDC_PAGE_SIZE);
	target[64] ^= 0x11;
	target[65] ^= 0x22;

	/* Alias frame rejected with -EOPNOTSUPP by decode_sparse */
	CHECK(charon_sddc_encode(base, base, NULL, scratch, frame, sizeof(frame), &used) == 0,
	      "encode alias");
	memcpy(base_work, base, SDDC_PAGE_SIZE);
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode_sparse(frame, used, base_work, out) == -EOPNOTSUPP,
	      "decode_sparse rejects alias");
	check_sentinel_intact(out, "decode_sparse alias");

	/* Disjoint buffer guard (base_work == page) */
	CHECK(charon_sddc_encode(base, target, NULL, scratch, frame, sizeof(frame), &used) == 0,
	      "encode sparse");
	memcpy(base_work, base, SDDC_PAGE_SIZE);
	CHECK(charon_sddc_decode_sparse(frame, used, base_work, base_work) == -EINVAL,
	      "decode_sparse rejects aliasing buffers");

	/* Corrupted target CRC: base_work may be mutated, destination MUST stay intact */
	frame[16] ^= 0x01;
	memcpy(base_work, base, SDDC_PAGE_SIZE);
	memset(out, SENTINEL, sizeof(out));
	CHECK(charon_sddc_decode_sparse(frame, used, base_work, out) == -EIO,
	      "decode_sparse rejects corrupt target crc");
	check_sentinel_intact(out, "decode_sparse corrupt target crc");

	/* Valid decode_sparse succeeds */
	frame[16] ^= 0x01;
	memcpy(base_work, base, SDDC_PAGE_SIZE);
	CHECK(charon_sddc_decode_sparse(frame, used, base_work, out) == 0,
	      "decode_sparse valid");
	CHECK(memcmp(out, target, SDDC_PAGE_SIZE) == 0, "decode_sparse exact match");

	g_passed++;
}

static void test_budget_exhaustion_and_retry_recovery(void)
{
	u8 base[SDDC_PAGE_SIZE], target[SDDC_PAGE_SIZE];
	u8 scratch[SDDC_PAGE_SIZE], out[SDDC_PAGE_SIZE], frame[SDDC_MAX_FRAME];
	unsigned int used = 9999;

	fill_pattern(base, 0x8899AABBU);
	memcpy(target, base, SDDC_PAGE_SIZE);
	target[1024] ^= 0x44;
	target[1025] ^= 0x88;

	/* cap < SDDC_HEADER_SIZE -> -EINVAL */
	CHECK(charon_sddc_encode(base, target, NULL, scratch, frame, SDDC_HEADER_SIZE - 1, &used) == -EINVAL,
	      "cap below header size");

	/* cap too small for 6-byte sparse run (needs 20 + 6 = 26) -> -ENOSPC and used == 0 */
	CHECK(charon_sddc_encode(base, target, NULL, scratch, frame, SDDC_HEADER_SIZE + 5, &used) == -ENOSPC,
	      "tight cap ENOSPC");
	CHECK(used == 0, "used reset to 0 on ENOSPC");

	/* Retry with exact boundary cap (26 bytes) succeeds */
	CHECK(charon_sddc_encode(base, target, NULL, scratch, frame, SDDC_HEADER_SIZE + 6, &used) == 0,
	      "exact boundary cap succeeds");
	CHECK(used == SDDC_HEADER_SIZE + 6, "exact used bytes");
	CHECK(charon_sddc_decode(base, NULL, frame, used, scratch, out) == 0,
	      "decode boundary frame");
	CHECK(memcmp(out, target, SDDC_PAGE_SIZE) == 0, "exact target on boundary retry");

	g_passed++;
}

int main(void)
{
	test_corrupt_header_and_kind();
	test_base_crc_mismatch_fail_closed();
	test_target_crc_mismatch_fail_closed();
	test_malformed_sparse_runs_fail_closed();
	test_codec_decompress_failure_and_corruption_recovery();
	test_codec_compress_clobber_fallback_recovery();
	test_decode_sparse_guards_and_fail_closed();
	test_budget_exhaustion_and_retry_recovery();

	printf("CHARON_SDDC_RECOVERY_OFFLINE_PASS suites=%u\n", g_passed);
	return 0;
}
