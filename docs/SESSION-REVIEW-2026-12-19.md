# Charon Next 会话复盘与任务总账

状态截至 2026-12-19（UTC+8）。依据当前可见会话、仓库文档、分支及 Actions 日志。较早会话未完整提供；无法确认的事项列为待核验，后续补齐原始需求。CI、上游报告和本项目实机结果分开记录。

目标：在上游基础上推进 OnePlus 13 / SM8750 的 Android 6.18 迁移，完善与内核构建衔接的独立 AnyKernel3 封包，以及官方 OTA 启动链提取分析。

## 已有结果

- [x] 6.18.68 候选内核、厂商模块、boot 和 KernelSU LKM 完整构建通过：[构建 50102081287](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50102081287)。不代表设备已启动。
- [x] 独立 AK3 工作流已配置 workflow_run 自动衔接与手动选择构建，验证来源并完成一次封包：[工作流](../.github/workflows/charon-ak3.yml)、[封包 50111262364](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50111262364)。该产物标为 experimental，init_boot_auto_patch=false。实际连续自动触发未单独确认。
- [x] Actions 接入固定版本 oplus-ota、payload-dumper-rust 及 AVB 分析，离线测试和一次 OTA 分区分析通过：[50114813075](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50114813075)。该次为 PJZ110 Android 16 build V.3205195-ced00f-d0523d，分析 boot、init_boot、vendor_boot、dtbo、vbmeta；不能假定与当前手机系统一致。
- [x] 一次 OTA 审计运行失败：[50114734691](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50114734691)；随后另一分析流程通过，不代表原失败流程本身已通过。
- [x] 分层缓存研究分支完成一次完整构建：[50112036229](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50112036229)；热缓存加速与一致性尚未量化。
- [x] SDDC/native zsmalloc 的 LZ4、LZ4KD ARM64 guest 测试通过：[50111937737](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50111937737)。日志称无 live memcomp hooks；不代表实机接入完成。
- [x] 已建立 [integration/upstream-test93](https://github.com/Caelvorun/charon-kernel-next/tree/integration/upstream-test93)，包含 test-93 合并及工具固定 [c9d486f](https://github.com/Caelvorun/charon-kernel-next/commit/c9d486fe2893bfcb4a741dec8c230e35e0e68ce1)。不代表已同步目前最新上游或进入主线。

## 启动链与 AK3

- [ ] 确认目标手机型号、当前 ROM 精确 build、安全补丁、槽位和 boot/init_boot/vendor_boot 实际分区大小；备份完全匹配的原厂镜像并验证可用恢复方式。
- [ ] 依据本项目脚本，核对常规 AK3 刷入入口、执行环境、设备/SoC 检查、目标槽位、boot 头和 ramdisk、AVB/补丁级别保留、备份、错误处理及回退，编写经过验证的操作说明。
- [ ] 为重打包镜像建立实际大小及 footer/AVB 容量门禁。现有封包日志记录 kernel_bytes=84,732,416、original_bytes=84,738,048，均大于 64 MiB；partition_bytes=100,663,296（96 MiB）。ZIP 包大小和分区占用不同；需验证具体目标设备与最终镜像。
- [ ] 实测成功构建自动触发、失败不封包、可信精确 artifact 选择、哈希/模块版本、重复运行和过期处理。
- [ ] 核对 KernelSU LKM 与目标内核及 init_boot 的加载方式；当前封包不自动 patch init_boot，不宣称自动取得 root。
- [ ] 离线模拟重打包并对比 boot、ramdisk、AVB、安全补丁及模块；检查 CRC、ABI、依赖、加载顺序与模块覆盖。
- [ ] 核查此前上传的基线配置、模块清单和历史 AK3 包的版本、来源及哈希，对照当前候选、目标 ROM；不得假设旧包已兼容。
- [ ] 在具备恢复条件的情况下进行实际启动、回退与日志采集，随后逐项验证显示/触摸、Wi-Fi、移动网络、双卡/IMS、蓝牙、相机、音频、指纹、NFC、充电、休眠、温控、GPU 与安全功能。通过前维持实验状态。

## 上游同步与迁移

- [ ] 核对上游真实仓库、当前 HEAD、test-93 基线、后续变更及 source pins，记录差异和合并关系；保留本项目已有改动和历史。
- [ ] 对比上游 test-93 AK3 与本项目独立封包的设备检查、刷写、AVB/安全补丁、备份及 root 方式。上游声称的 ColorOS 测试不是本项目实机验收。
- [ ] 复核 README、[CHARON-NEXT](CHARON-NEXT.md) 与 [PREFLIGHT](PREFLIGHT.md) 中旧 6.18.65/test-76 描述与 6.18.68/test-93 分支差异，明确各自范围，避免把上游报告表述为 Charon 结果。
- [ ] 审查 RMNET、VNET、CNSS2、WALT、显示及其他 OEM 驱动，验证版本、模块依赖和设备适配。以 OP13 的硬件、设备树和固件为兼容性依据。
- [ ] 清点实验分支：已合入、待评审、阻塞和可废弃状态；分支存在不等于功能完成。

## OTA 与分析

- [ ] 获取手机当前 ROM 对应的正式完整 OTA，使用 expected_build 限定型号/版本；核对来源、metadata、提取分区和哈希。
- [ ] 对照官方及候选 boot/init_boot/vendor_boot/dtbo/vbmeta 的 header、ramdisk、AVB 属性、容量和依赖，落实为构建/封包门禁。
- [ ] 明确 artifact 是否只含分析报告还是包含镜像，以及是否需要长期保存；成功运行的 artifact 约 4.8 KB，不能据此认定原镜像已保存。
- [ ] 覆盖增量 OTA、失效链接、错误型号/版本、无 Range 支持、校验失败、网络中断；失败不产生误导性的成功报告。

## 研究和 CI

- [ ] 整理 SDDC、LZ4KD、ZMS 的补丁、接口、并发/生命周期覆盖及测试边界；完成真实接入、代码审查、压力测试和设备验证后再决定合并。
- [ ] 执行可比较的冷/热分层缓存构建，记录命中率、耗时、体积和失效条件，核对产物一致性与污染风险。
- [ ] 排查 Actions 中 Node.js 20 action 强制迁移的弃用提示，验证升级后的兼容性。
- [ ] 根据既有 NPU 研究记录继续核验 Hexagon/HTP、QNN、模型、同步、热功耗和回退；不作为基本启动前置条件，也不宣称已经实机实现。

## 历史与证据保留

- [ ] 确认早期“看看能做其他的什么”“那边有没有号”“可以迁移”“下一批”等具体对象、范围和结果。当前可见会话没有足够上下文，不能标成已完成。
- [ ] 在各项完成后补充提交、运行链接、构建配置、日志和实机结果；保留上下游归属。
- [ ] OTA、SDDC 和缓存 Actions artifact 记录将于 2027-01-01（UTC+8）到期；AK3 artifact 将于 2027-01-17 01:15（UTC+8）到期。及时评估和归档必要证据，避免公开隐私或未获授权的文件。

推荐顺序：固定当前 ROM 与恢复路径；复核上游和 AK3；完成容量与离线门禁；再做分阶段设备验证。缓存、SDDC 和 NPU 按独立研究线推进。
