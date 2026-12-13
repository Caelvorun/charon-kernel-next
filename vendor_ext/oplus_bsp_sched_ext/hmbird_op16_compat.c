/* SPDX-License-Identifier: GPL-2.0-only */
#include <linux/bpf.h>
#include <linux/btf.h>
#include <linux/btf_ids.h>
#include <linux/cpumask.h>
#include <linux/cpufreq.h>
#include <linux/percpu.h>
#include <linux/sched.h>
#include <linux/sysctl.h>
#include <linux/vmalloc.h>
#include <trace/hooks/sched.h>
#include "../kernel/sched/sched.h"
#include "hmbird_common.h"
#include "hmbird_II/hmbird_II.h"

#define CREATE_TRACE_POINTS
#include "trace_hmbird_op16.h"

/* O(1) lockless scx_entity table indexed by pid (zero alloc in atomic sched path) */
#define SCX_ENTITY_SLOTS 32768
static struct scx_entity *scx_entity_pool;

struct scx_entity *get_oplus_ext_entity(struct task_struct *p)
{
	if (unlikely(!p || !scx_entity_pool))
		return NULL;
	return &scx_entity_pool[(unsigned int)p->pid & (SCX_ENTITY_SLOTS - 1)];
}

/* Stub for locking_state_systrace_c when OP13 locking module doesn't export it */
void locking_state_systrace_c(unsigned int cpu, struct task_struct *p)
{
}

/* ColorOS 17 HMBird II sysctl state */
static unsigned int hb_busy_pct = 80;
static unsigned int hb_hmbird_feat = 0;
static unsigned int hb_uclamp_ctrl = 0;
static unsigned int hb_prefer_pri = 0;
static unsigned int hb_qos_min_boost_khz = 0;
static unsigned int hb_kswapd0_boost = 0;
static unsigned long hb_camera_sub_scene = 0;
static unsigned int hb_feature_params[16];
static DEFINE_PER_CPU(bool, hb_disallow_flag);

static struct ctl_table_header *hb_op16_ii_hdr;
static struct ctl_table_header *hb_op16_cam_hdr;

static int hb_busy_pct_handler(const struct ctl_table *table, int write,
			       void *buffer, size_t *lenp, loff_t *ppos)
{
	int ret = proc_dointvec(table, write, buffer, lenp, ppos);
	if (!ret && write)
		trace_hmbird_busy_pct_update(hb_busy_pct);
	return ret;
}

static int hb_feat_handler(const struct ctl_table *table, int write,
			   void *buffer, size_t *lenp, loff_t *ppos)
{
	int ret = proc_dointvec(table, write, buffer, lenp, ppos);
	if (!ret && write)
		trace_hmbird_feature_update(hb_hmbird_feat);
	return ret;
}

static int hb_uclamp_handler(const struct ctl_table *table, int write,
			     void *buffer, size_t *lenp, loff_t *ppos)
{
	int ret = proc_dointvec(table, write, buffer, lenp, ppos);
	if (!ret && write)
		trace_hmbird_uclamp_ctrl_update(hb_uclamp_ctrl);
	return ret;
}

static int hb_cam_sub_handler(const struct ctl_table *table, int write,
			      void *buffer, size_t *lenp, loff_t *ppos)
{
	int ret = proc_doulongvec_minmax(table, write, buffer, lenp, ppos);
	if (!ret && write)
		trace_hmbird_update_camera_sub_scene(hb_camera_sub_scene);
	return ret;
}

extern atomic_t __hb_ops_enabled;

static int hb_scx_enabled_handler(const struct ctl_table *table, int write,
				  void *buffer, size_t *lenp, loff_t *ppos)
{
	unsigned int val = atomic_read(&__hb_ops_enabled) ? 1 : 0;
	struct ctl_table tmp = *table;

	if (write)
		return 0;
	tmp.data = &val;
	return proc_dointvec(&tmp, write, buffer, lenp, ppos);
}

static struct ctl_table hb_op16_ii_table[] = {
	{
		.procname = "busy_pct",
		.data = &hb_busy_pct,
		.maxlen = sizeof(unsigned int),
		.mode = 0666,
		.proc_handler = hb_busy_pct_handler,
	},
	{
		.procname = "feature",
		.data = &hb_hmbird_feat,
		.maxlen = sizeof(unsigned int),
		.mode = 0666,
		.proc_handler = hb_feat_handler,
	},
	{
		.procname = "uclamp_ctrl",
		.data = &hb_uclamp_ctrl,
		.maxlen = sizeof(unsigned int),
		.mode = 0666,
		.proc_handler = hb_uclamp_handler,
	},
	{
		.procname = "scx_enabled",
		.data = &hmbird_enable,
		.maxlen = sizeof(unsigned int),
		.mode = 0666,
		.proc_handler = hb_scx_enabled_handler,
	},
	{
		.procname = "prefer_pri",
		.data = &hb_prefer_pri,
		.maxlen = sizeof(unsigned int),
		.mode = 0666,
		.proc_handler = proc_dointvec,
	},
	{
		.procname = "qos_min_boost_khz",
		.data = &hb_qos_min_boost_khz,
		.maxlen = sizeof(unsigned int),
		.mode = 0666,
		.proc_handler = proc_dointvec,
	},
	{ }
};

static struct ctl_table hb_op16_cam_table[] = {
	{
		.procname = "camera_sub_scene",
		.data = &hb_camera_sub_scene,
		.maxlen = sizeof(unsigned long),
		.mode = 0666,
		.proc_handler = hb_cam_sub_handler,
	},
	{
		.procname = "kswapd0_boost",
		.data = &hb_kswapd0_boost,
		.maxlen = sizeof(unsigned int),
		.mode = 0666,
		.proc_handler = proc_dointvec,
	},
	{ }
};

/* 6.18 vendor hook bridges */
static void vh_scx_task_can_run_on(void *unused, bool *disallow, struct task_struct *p, struct rq *rq)
{
	*disallow = false;
	if (!hmbird_enable)
		return;
	__this_cpu_write(hb_disallow_flag, false);
	trace_hmbird_task_can_run_on_rq(p, rq);
	if (__this_cpu_read(hb_disallow_flag))
		*disallow = true;
}

/* 16 new OP16 / ColorOS 17 BPF kfuncs (exact BTF prototypes from vendor.oplus.hmbird.apex) */
__bpf_kfunc_start_defs();

__bpf_kfunc unsigned int hb_bpf_cfg_busy_pct_get(void)
{
	return hb_busy_pct;
}

__bpf_kfunc unsigned long hb_bpf_cfg_camera_sub_scene(void)
{
	return hb_camera_sub_scene;
}

__bpf_kfunc unsigned int hb_bpf_cfg_hmbird_feat_get(void)
{
	return hb_hmbird_feat;
}

__bpf_kfunc unsigned int hb_bpf_cfg_uclamp_ctrl_get(void)
{
	return hb_uclamp_ctrl;
}

__bpf_kfunc unsigned int hb_bpf_get_hmbird_feature_param(unsigned int idx)
{
	if (idx < ARRAY_SIZE(hb_feature_params))
		return hb_feature_params[idx];
	return 0;
}

__bpf_kfunc void hb_bpf_boost_soft_min_freq(int cpu)
{
}

__bpf_kfunc u8 hb_bpf_consume_wake_boost(struct task_struct *p)
{
	return 0;
}

__bpf_kfunc void hb_bpf_disallow_run_rq(struct task_struct *p)
{
	__this_cpu_write(hb_disallow_flag, true);
}

__bpf_kfunc unsigned int hb_bpf_get_allow_mask(struct task_struct *p, struct cpumask *mask, bool flag)
{
	if (!p || !mask)
		return 0;
	cpumask_copy(mask, p->cpus_ptr);
	return (cpumask_weight(mask) == 1) ? 2 : 0;
}

__bpf_kfunc void hb_bpf_get_topapp_boost_tbl(int *nr, struct topapp_boost_ctl *tbl)
{
	if (nr)
		*nr = 0;
}

__bpf_kfunc void hb_bpf_kick_cpu_if_idle(int cpu)
{
	if (cpu >= 0 && cpu < nr_cpu_ids && cpu_online(cpu))
		wake_up_if_idle(cpu);
}

__bpf_kfunc void hb_bpf_lpm_disallow_touch(int cpu)
{
}

__bpf_kfunc int hb_bpf_register_sched_ext_helper_ex(struct task_struct *p, u32 flags)
{
	sched_ext_helper = p;
	return 0;
}

__bpf_kfunc void hb_bpf_sched_hook_excuting(int flag)
{
}

__bpf_kfunc void hb_bpf_sched_prop_update_masked(struct task_struct *p, u64 mask, u64 val)
{
	struct scx_entity *scx = get_oplus_ext_entity(p);
	if (unlikely(!scx))
		return;
	scx->sched_prop = (scx->sched_prop & ~mask) | (val & mask);
}

__bpf_kfunc int hb_bpf_task_prio_type(struct task_struct *p)
{
	if (!p)
		return 0;
	if (oplus_get_ux_state(p) & SCHED_ASSIST_UX_MASK)
		return 1;
	return 0;
}

__bpf_kfunc_end_defs();

int hmbird_op16_compat_init(void)
{
	scx_entity_pool = vzalloc(sizeof(struct scx_entity) * SCX_ENTITY_SLOTS);
	if (!scx_entity_pool)
		return -ENOMEM;

	hb_op16_ii_hdr = register_sysctl("hmbird_II", hb_op16_ii_table);
	hb_op16_cam_hdr = register_sysctl("hmbird_Camera", hb_op16_cam_table);
	register_trace_android_vh_scx_task_can_run_on(vh_scx_task_can_run_on, NULL);
	pr_info("hmbird_op16: scx_entity pool, sysctls, and tp_btf (9) initialized\n");
	return 0;
}

void hmbird_op16_compat_exit(void)
{
	unregister_trace_android_vh_scx_task_can_run_on(vh_scx_task_can_run_on, NULL);
	if (hb_op16_ii_hdr)
		unregister_sysctl_table(hb_op16_ii_hdr);
	if (hb_op16_cam_hdr)
		unregister_sysctl_table(hb_op16_cam_hdr);
	vfree(scx_entity_pool);
	scx_entity_pool = NULL;
}
