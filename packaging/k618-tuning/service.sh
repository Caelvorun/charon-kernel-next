#!/system/bin/sh
MODDIR="${0%/*}"
PROP="$MODDIR/module.prop"

is_zh() {
	local loc
	loc="$(getprop persist.sys.locale 2>/dev/null)"
	[ -z "$loc" ] && loc="$(getprop ro.product.locale 2>/dev/null)"
	case "$loc" in
		zh*|ZH*) return 0 ;;
		*) return 1 ;;
	esac
}

set_status() {
	local zh_tag="$1"
	local en_tag="$2"
	[ -f "$PROP" ] || return
	if is_zh; then
		sed -i "s/^name=.*/name=6.18内核附加模块/" "$PROP"
		sed -i "s|^description=.*|description=[${zh_tag}] 为6.18提供基础配置和优化。鸣谢：palazik、walunt236、nakixii。|" "$PROP"
	else
		sed -i "s/^name=.*/name=6.18 Kernel Add-on Module/" "$PROP"
		sed -i "s|^description=.*|description=[${en_tag}] Basic configuration and optimization for 6.18 kernel. Credits: palazik, walunt236, nakixii.|" "$PROP"
	fi
}

chmod 0755 "$MODDIR/bin/k618_tuner" 2>/dev/null
"$MODDIR/bin/k618_tuner" >/dev/null 2>&1 &
TUNER_PID=$!

# Wait for boot completion and verify live status (retry up to 60s for HMBird service)
while [ "$(getprop sys.boot_completed 2>/dev/null)" != "1" ]; do
	sleep 2
done

KVER="$(uname -r 2>/dev/null)"
case "$KVER" in
	6.18.*)
		if kill -0 "$TUNER_PID" 2>/dev/null; then
			HB_OK=0
			for _i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
				HB_OUT="$(/system/bin/service check vendor.oplus.hardware.hummingbird.IOplusHmbirdService/default 2>/dev/null)"
				if echo "$HB_OUT" | grep -q "found" && ! echo "$HB_OUT" | grep -q "not found"; then
					HB_OK=1
					break
				fi
				sleep 3
			done
			if [ "$HB_OK" -eq 1 ]; then
				set_status "运行正常" "Running"
			else
				set_status "部分正常：基础优化已生效，HMBird未加载(请检查元模块)" "Partial: base tuning active, HMBird not loaded (check metamodule)"
			fi
		else
			set_status "运行异常：守护进程未启动" "Error: tuner daemon not running"
		fi
		;;
	*)
		set_status "未生效：当前非6.18内核 ($KVER)" "Inactive: not on 6.18 kernel ($KVER)"
		;;
esac
