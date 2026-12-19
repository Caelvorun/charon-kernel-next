#!/system/bin/sh
# 6.18 Kernel Add-on Module (Private Edition with HMBird II) installer

is_zh() {
	local loc
	loc="$(getprop persist.sys.locale 2>/dev/null)"
	[ -z "$loc" ] && loc="$(getprop ro.product.locale 2>/dev/null)"
	case "$loc" in
		zh*|ZH*) return 0 ;;
		*) return 1 ;;
	esac
}

update_prop_locale() {
	local prop="$MODPATH/module.prop"
	if is_zh; then
		sed -i 's/^name=.*/name=6.18内核附加模块/' "$prop"
		sed -i 's/^description=.*/description=[待重启生效] 为6.18提供基础配置和优化。鸣谢：palazik、walunt236、nakixii。/' "$prop"
	else
		sed -i 's/^name=.*/name=6.18 Kernel Add-on Module/' "$prop"
		sed -i 's/^description=.*/description=[Reboot required] Basic configuration and optimization for 6.18 kernel. Credits: palazik, walunt236, nakixii./' "$prop"
	fi
}

check_metamodule() {
	local meta_link="/data/adb/metamodule"
	local meta_ok=0
	local meta_name=""
	if [ -d "$meta_link" ] || [ -L "$meta_link" ]; then
		local real_meta
		real_meta="$(readlink -f "$meta_link" 2>/dev/null)"
		if [ -n "$real_meta" ] && [ -d "$real_meta" ] && [ ! -f "$real_meta/disable" ] && [ ! -f "$real_meta/remove" ]; then
			meta_ok=1
			meta_name="$(basename "$real_meta")"
		fi
	fi

	if [ "$meta_ok" -eq 0 ]; then
		if is_zh; then
			ui_print "=============================================="
			ui_print "[警告] 未检测到已启用的 KernelSU 元模块 (metamodule)！"
			ui_print "未安装元模块时，/system_ext 与 /my_product 下的"
			ui_print "HMBird II 文件无法挂载，请先安装 meta-overlayfs 或 magic_mount！"
			ui_print "=============================================="
		else
			ui_print "=============================================="
			ui_print "[Warning] No active KernelSU metamodule detected!"
			ui_print "Without a metamodule, HMBird II files under /system_ext"
			ui_print "cannot be mounted. Please install meta-overlayfs or magic_mount!"
			ui_print "=============================================="
		fi
	else
		if is_zh; then
			ui_print "- 已检测到元模块：$meta_name"
		else
			ui_print "- Detected metamodule: $meta_name"
		fi
	fi
}

if is_zh; then
	ui_print "- 正在安装 6.18内核附加模块..."
else
	ui_print "- Installing 6.18 Kernel Add-on Module..."
fi

check_metamodule
update_prop_locale

set_perm "$MODPATH/service.sh" 0 0 0755
set_perm "$MODPATH/bin/k618_tuner" 0 0 0755
if [ -f "$MODPATH/system/system_ext/lib64/libhmbirdm.so" ]; then
	set_perm "$MODPATH/system/system_ext/lib64/libhmbirdm.so" 0 0 0644 u:object_r:system_lib_file:s0
fi
if [ -f "$MODPATH/system/system_ext/etc/sys_hummingbird_scene_config.xml" ]; then
	set_perm "$MODPATH/system/system_ext/etc/sys_hummingbird_scene_config.xml" 0 0 0644 u:object_r:system_file:s0
fi
if [ -f "$MODPATH/my_product/etc/extension/sys_hummingbird_scene_config.xml" ]; then
	set_perm "$MODPATH/my_product/etc/extension/sys_hummingbird_scene_config.xml" 0 0 0644 u:object_r:system_file:s0
fi

if is_zh; then
	ui_print "- 安装完成，重启后生效。"
else
	ui_print "- Installation complete. Reboot to take effect."
fi
