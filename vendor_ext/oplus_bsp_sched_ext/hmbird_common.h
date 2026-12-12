/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _HMBIRD_COMMON_H_
#define _HMBIRD_COMMON_H_

#include <linux/sa_common.h>
#include <linux/cpumask.h>

struct scx_entity {
	unsigned long sched_prop;
	cpumask_t cpus_mask_back;
	bool need_back;
	bool scx_user_ptr_flag;
	int stage;
	int pipeline;
};

struct topapp_boost_ctl {
	u16 demand;
	int cpu;
	struct cpumask cpus;
};

extern struct task_struct *sched_ext_helper;
extern struct scx_entity *get_oplus_ext_entity(struct task_struct *p);
extern int hmbird_op16_compat_init(void);
extern void hmbird_op16_compat_exit(void);

#endif /* _HMBIRD_COMMON_H_ */
