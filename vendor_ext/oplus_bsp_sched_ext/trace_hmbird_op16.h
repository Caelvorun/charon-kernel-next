/* SPDX-License-Identifier: GPL-2.0 */
#undef TRACE_SYSTEM
#define TRACE_SYSTEM hmbird_op16

#if !defined(_TRACE_HMBIRD_OP16_H) || defined(TRACE_HEADER_MULTI_READ)
#define _TRACE_HMBIRD_OP16_H

#include <linux/sched.h>
#include <linux/types.h>
#include <linux/tracepoint.h>

struct rq;
struct scx_dispatch_q;

TRACE_EVENT(hb_sched_switch,
	TP_PROTO(bool preempt, struct task_struct *prev, struct task_struct *next),
	TP_ARGS(preempt, prev, next),
	TP_STRUCT__entry(
		__field(bool, preempt)
		__field(pid_t, prev_pid)
		__field(pid_t, next_pid)
	),
	TP_fast_assign(
		__entry->preempt = preempt;
		__entry->prev_pid = prev ? prev->pid : 0;
		__entry->next_pid = next ? next->pid : 0;
	),
	TP_printk("preempt=%d prev=%d next=%d", __entry->preempt, __entry->prev_pid, __entry->next_pid)
);

TRACE_EVENT(hmbird_busy_pct_update,
	TP_PROTO(unsigned int busy_pct),
	TP_ARGS(busy_pct),
	TP_STRUCT__entry(__field(unsigned int, busy_pct)),
	TP_fast_assign(__entry->busy_pct = busy_pct;),
	TP_printk("busy_pct=%u", __entry->busy_pct)
);

TRACE_EVENT(hmbird_config_cam_task_effect,
	TP_PROTO(struct task_struct *p, unsigned int effect),
	TP_ARGS(p, effect),
	TP_STRUCT__entry(
		__field(pid_t, pid)
		__field(unsigned int, effect)
	),
	TP_fast_assign(
		__entry->pid = p ? p->pid : 0;
		__entry->effect = effect;
	),
	TP_printk("pid=%d effect=%u", __entry->pid, __entry->effect)
);

TRACE_EVENT(hmbird_dispatch_enqueue_locked,
	TP_PROTO(struct scx_dispatch_q *dsq, struct task_struct *p),
	TP_ARGS(dsq, p),
	TP_STRUCT__entry(
		__field(void *, dsq)
		__field(pid_t, pid)
	),
	TP_fast_assign(
		__entry->dsq = dsq;
		__entry->pid = p ? p->pid : 0;
	),
	TP_printk("dsq=%p pid=%d", __entry->dsq, __entry->pid)
);

TRACE_EVENT(hmbird_feature_params_update,
	TP_PROTO(unsigned int idx, unsigned int val),
	TP_ARGS(idx, val),
	TP_STRUCT__entry(
		__field(unsigned int, idx)
		__field(unsigned int, val)
	),
	TP_fast_assign(
		__entry->idx = idx;
		__entry->val = val;
	),
	TP_printk("idx=%u val=%u", __entry->idx, __entry->val)
);

TRACE_EVENT(hmbird_feature_update,
	TP_PROTO(unsigned int feat),
	TP_ARGS(feat),
	TP_STRUCT__entry(__field(unsigned int, feat)),
	TP_fast_assign(__entry->feat = feat;),
	TP_printk("feat=%u", __entry->feat)
);

TRACE_EVENT(hmbird_task_can_run_on_rq,
	TP_PROTO(struct task_struct *p, struct rq *rq),
	TP_ARGS(p, rq),
	TP_STRUCT__entry(
		__field(pid_t, pid)
		__field(void *, rq)
	),
	TP_fast_assign(
		__entry->pid = p ? p->pid : 0;
		__entry->rq = rq;
	),
	TP_printk("pid=%d rq=%p", __entry->pid, __entry->rq)
);

TRACE_EVENT(hmbird_uclamp_ctrl_update,
	TP_PROTO(unsigned int ctrl),
	TP_ARGS(ctrl),
	TP_STRUCT__entry(__field(unsigned int, ctrl)),
	TP_fast_assign(__entry->ctrl = ctrl;),
	TP_printk("ctrl=%u", __entry->ctrl)
);

TRACE_EVENT(hmbird_update_camera_sub_scene,
	TP_PROTO(unsigned long sub_scene),
	TP_ARGS(sub_scene),
	TP_STRUCT__entry(__field(unsigned long, sub_scene)),
	TP_fast_assign(__entry->sub_scene = sub_scene;),
	TP_printk("sub_scene=%lu", __entry->sub_scene)
);

#endif /* _TRACE_HMBIRD_OP16_H */

#undef TRACE_INCLUDE_PATH
#define TRACE_INCLUDE_PATH .
#undef TRACE_INCLUDE_FILE
#define TRACE_INCLUDE_FILE trace_hmbird_op16
#include <trace/define_trace.h>
