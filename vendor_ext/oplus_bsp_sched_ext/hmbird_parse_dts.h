/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _OPLUS_HMBIRD_PARSE_DTS_H_
#define _OPLUS_HMBIRD_PARSE_DTS_H_

enum hmbird_dts_config {
	HMBIRD_UNINIT,
	HMBIRD_EXT,
	HMBIRD_UNKNOW,
};

static inline enum hmbird_dts_config get_hmbird_config_type(void)
{
	return HMBIRD_EXT;
}

#endif /* _OPLUS_HMBIRD_PARSE_DTS_H_ */
