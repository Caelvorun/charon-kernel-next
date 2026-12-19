# Charon Next 会话复盘与任务总账

状态截至 2026-12-19（UTC+8，2026-12-18 离线/CI 门禁补齐更新）。依据当前可见会话、仓库文档、分支及 Actions 日志。较早会话未完整提供；无法确认的事项列为待核验，后续补齐原始需求。CI、上游报告和本项目实机结果分开记录。

目标：在上游基础上推进 OnePlus 13 / SM8750 的 Android 6.18 迁移，完善与内核构建衔接的独立 AnyKernel3 封包，以及官方 OTA 启动链提取分析。

## 已有结果

- [x] 6.18.68 候选内核、厂商模块、boot 和 KernelSU LKM 完整构建通过：[构建 50102081287](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50102081287)。不代表设备已启动。
- [x] 独立 AK3 工作流已配置 `workflow_run` 自动衔接与手动选择构建，验证来源并完成封包：[工作流](../.github/workflows/charon-ak3.yml)、[封包 50111262364](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50111262364) 及接入容量/AVB 门禁后的主线验证 [封包 50347040934](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50347040934)。该产物标为 `experimental`，`init_boot_auto_patch=false`。`workflow_run` 实际连续自动触发仍待下一次完整内核构建自然触发验证。
- [x] Actions 接入固定版本 `oplus-ota`、`payload-dumper-rust` 及 AVB 分析，离线测试与官方 OTA 分区分析通过：[50114813075](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50114813075) 及 PR #2 合入主线后的回归验证 [50346956397](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50346956397)。该分析流程默认查询最新公开国行 OTA，不能假定与目标手机当前系统一致。
- [x] 修复原失败的 `Charon stock OTA image audit` 工作流（原失败运行：[50114734691](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50114734691)，根因为 `tools/charon_ota_audit.py` 对 `manifest.minor_version == 0` 的过严假设）。PR #2（合入提交 `f2849a2dae47a0e6c945ee38992a2bc96aa41af7`）改为结构化全量 OTA 校验（拒绝 `pre-build` / `pre-build-incremental` 元数据与任何 `src_extents` 增量操作，并验证连续 `dst_extents` 覆盖），在 [运行 50346451987](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50346451987) 通过全部 6 项单测，仅 Range 拉取 28,769,678 字节即完成 `PJZ110_17.0.1.202(CN01)` 全部 7 个启动链分区（`boot`、`init_boot`、`vendor_boot`、`dtbo`、`vbmeta`、`vbmeta_system`、`vbmeta_vendor`）的 SHA-256 校验与 AVB/头信息审计。
- [x] 新增共享启动链容量与 AVB 门禁模块 [`tools/charon_boot_gate.py`](../tools/charon_boot_gate.py)，已接入 `tools/charon_ak3_package.py` 的 `provenance.json`（GKI v4 96 MiB 容量、AVB footer/vbmeta 余量、OS 安全补丁级别解码与可选 `--stock-report` 对比），并完成离线单测与 AK3 主线验证 [50347040934](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50347040934)（PR #2：`f2849a2dae47a0e6c945ee38992a2bc96aa41af7`）。
- [x] 新增基于本项目脚本 `tools/charon_ak3_install.sh` 核对的操作与回退说明：[`docs/AK3-INSTALL-AND-ROLLBACK.md`](AK3-INSTALL-AND-ROLLBACK.md)（PR #2）。
- [x] 分层缓存研究分支完成一次完整构建：[50112036229](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50112036229)；热缓存加速与一致性尚未量化。
- [x] SDDC/native zsmalloc 的 LZ4、LZ4KD ARM64 guest 测试通过：[50111937737](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50111937737)。日志称无 live memcomp hooks；不代表实机接入完成。
- [x] 已建立 [integration/upstream-test93](https://github.com/Caelvorun/charon-kernel-next/tree/integration/upstream-test93)，包含 test-93 合并及工具固定 [c9d486f](https://github.com/Caelvorun/charon-kernel-next/commit/c9d486fe2893bfcb4a741dec8c230e35e0e68ce1)。不代表已同步目前最新上游或进入主线。

## 启动链与 AK3

- [ ] 确认目标手机型号、当前 ROM 精确 build、安全补丁、槽位和 `boot`/`init_boot`/`vendor_boot` 实际分区大小；备份完全匹配的原厂镜像并验证可用恢复方式。（需真机信息）
- [x] 依据本项目脚本 `tools/charon_ak3_install.sh`，核对常规 AK3 刷入入口、执行环境、设备/SoC 检查、目标槽位、boot 头和 ramdisk、AVB/补丁级别保留、备份、错误处理及回退，编写离线核对版操作说明：[`docs/AK3-INSTALL-AND-ROLLBACK.md`](AK3-INSTALL-AND-ROLLBACK.md)。（注：实机刷入与回退验证仍待具备恢复条件后执行）
- [x] 为重打包镜像建立实际大小及 footer/AVB 容量门禁：[`tools/charon_boot_gate.py`](../tools/charon_boot_gate.py) 已校验 96 MiB (`100,663,296` 字节) 分区上限与 AVB footer 余量，并接入 `tools/charon_ak3_package.py` 与 15 项离线单测（[AK3 运行 50347040934](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50347040934)）。仍需在目标真机确认具体分区大小与最终重打包镜像。
- [ ] 实测成功构建 `workflow_run` 自然自动触发、失败不封包、过期处理。（可信精确 artifact 选择、哈希/模块版本校验与手动 `workflow_dispatch` 重复运行已在 [50111262364](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50111262364) 与 [50347040934](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50347040934) 实测通过）
- [ ] 核对 KernelSU LKM 与目标内核及 `init_boot` 的加载方式；当前封包不自动 patch `init_boot`，不宣称自动取得 root。（需真机验证）
- [ ] 离线模拟重打包并对比 `boot`、ramdisk、AVB、安全补丁及模块；检查 CRC、ABI、依赖、加载顺序与模块覆盖。（`charon_boot_gate.py` 已提供 `--stock-report` 对比接口，待接入真实 `test_ak3` 重打包模拟流水线）
- [ ] 核查此前上传的基线配置、模块清单和历史 AK3 包的版本、来源及哈希，对照当前候选、目标 ROM；不得假设旧包已兼容。
- [ ] 在具备恢复条件的情况下进行实际启动、回退与日志采集，随后逐项验证显示/触摸、Wi-Fi、移动网络、双卡/IMS、蓝牙、相机、音频、指纹、NFC、充电、休眠、温控、GPU 与安全功能。通过前维持实验状态。（需真机）

## 上游同步与迁移

- [ ] 核对上游真实仓库、当前 HEAD、test-93 基线、后续变更及 source pins，记录差异和合并关系；保留本项目已有改动和历史。
- [x] 对比上游 `test-93` AK3（`integration/upstream-test93` 中的 `scripts/build_ak3.sh` + `scripts/test_ak3.sh`）与本项目独立封包（`main` 中的 `tools/charon_ak3_package.py` + `tools/charon_ak3_install.sh`），详见下方对比表。上游声称的 ColorOS 测试不是本项目实机验收。
- [x] 复核 `README.md`、`docs/CHARON-NEXT.md` 与 `docs/PREFLIGHT.md` 中旧 `6.18.65/test-76` 描述与 `6.18.68/test-93` 分支差异，已明确各自范围，保持上游报告与 Charon 结果分开记录。
- [ ] 审查 RMNET、VNET、CNSS2、WALT、显示及其他 OEM 驱动，验证版本、模块依赖和设备适配。以 OP13 的硬件、设备树和固件为兼容性依据。
- [x] 清点当前仓库全部 26 个分支的状态（已合入、活跃、待评审、研究、上游镜像、可废弃），详见下方分支清单表；分支存在不等于功能完成。

### 上游 `test-93` AK3 与 Charon 独立 AK3 对比

| 维度 | 上游 `test-93` (`scripts/build_ak3.sh` + `scripts/test_ak3.sh`) | Charon 独立封包 (`tools/charon_ak3_package.py` + `tools/charon_ak3_install.sh`) |
|---|---|---|
| 输入来源 | 本地构建目录 `out/boot/boot-full.img`，解包提取 `Image` | 通过 `workflow_run` / `workflow_dispatch` 校验可信构建 Run 与精确 artifact，提取内核并记录完整 `provenance.json` |
| 设备与 SoC 检查 | `do.devicecheck=1`（OP5D0DL1/CPH2653/CPH2655/CPH2649/PJZ110/sun/dodge）；`ro.soc.model` 为空放行，非空须为 `SM8750` | `tools/charon_ak3_install.sh` 校验设备/SoC 与槽位，并在封包前执行 `charon_boot_gate.py` 容量/AVB 门禁 |
| 刷写与 AVB/安全补丁 | `split_boot` + `flash_boot`（`PATCH_VBMETA_FLAG=auto`），保留手机原 `boot` 头与 AVB footer 安全补丁级别 | 同为重打包替换内核、保留原头与 AVB footer；并在 `provenance.json` 显式记录容量余量与可选 `--stock-report` 对比 |
| 备份策略 | 若原 `boot` 不含 `Linux version 6.18.`，尝试备份到 `/sdcard/Download` 或 `/data/media/0/Download/boot-stock$SLOT.img` | 独立安装脚本记录备份路径与回退流程（见 `docs/AK3-INSTALL-AND-ROLLBACK.md`），不静默吞错 |
| Root 方式 | 注释假设 KernelSU 内建于内核，无需 patch `init_boot` | 主线保持无内置 root；独立产出可选 `android17-6.18_kernelsu.ko`，`init_boot_auto_patch=false`，不宣称自动 root |
| 离线重打包测试 | `scripts/test_ak3.sh` 支持在 x86 主机通过 `qemu-user` 对 96 MiB 模拟分区实测解包/重打包并校验 AVB 属性不变 | 当前有 15 项 Python 单元测试覆盖 `charon_boot_gate`、`charon_ak3_package`、`charon_ota`、`charon_ota_audit`；尚未集成 `qemu-user` 全流程重打包模拟 |

### 分支清点（截至 2026-12-18，共 26 个分支）

| 分类 | 分支 | HEAD | 状态与处置建议 |
|---|---|---|---|
| 主线 / 开发 | `main` | `f2849a2dae` | 活跃主线（6.18.65 干净基线 + PR #1/#2 门禁与 OTA 工具） |
| 主线 / 开发 | `dev` | `1171b8502b` | 历史开发线；保留参照，不直接作为发布依据 |
| 已合入 PR 分支 | `docs/session-review-2026-12-19` | `33ea990e6a` | PR #1 已合入 `main`，可清理 |
| 已合入 PR 分支 | `feat/bootchain-ota-gates` | `5eff24db00` | PR #2 已合入 `main`，可清理 |
| 集成 / 候选 | `integration/ak3-61868-capability-gaps` | `712bf9179c` | 活跃候选（6.18.68 完整构建 `50102081287` 来源），待评审与实机前置门禁 |
| 集成 / 候选 | `integration/upstream-test93` | `c9d486fe28` | 待评审（test-93 合并与工具固定，未合入 `main`） |
| 修复 / CI | `ci/compact-build-evidence` | `3b283ea068` | 待核对是否已覆盖或归档 |
| 修复 / CI | `ci/completion-relay` | `55977c6a02` | CI 通知中继分支；保留 |
| 修复 / CI | `fix/preview01-pjz110-202-boot-audit` | `4b464b4182` | 历史固定证据引用分支（`fusion-control/STATUS.md` 引用其恢复前置链接），**必须保留** |
| 修复 / CI | `fix/vendor-walt-evidence` | `520c76ca54` | 历史 WALT 证据分支；保留参照 |
| 实验 / 研究 | `exp/op13-61868-native-susfs` | `b545e1bad3` | 独立实验分支（6.18.68 native SUSFS），未入主线 |
| 实验 / 研究 | `research/ci-cache-61868` | `40c60678f1` | 独立研究（分层缓存 `50112036229`），待冷/热量化 |
| 实验 / 研究 | `research/boot-module-collision-618` / `research/exact-boot-dependencies-618` / `research/stock-tms-nfc-618` | `f0c55cf6b9` / `d477c2a336` / `10cac64a05` | 独立启动依赖/模块碰撞/NFC 研究分支 |
| 实验 / 研究 | `research/memcomp-*`（7 个分支：`lz4kd`、`lz4kd-guest`、`sddc`、`sddc-owner`、`sddc-zs`、`zms-policy`、`zms-transaction`） | `f688cae9be` 等 | 独立内存压缩/SDDC/ZMS 研究线，待真实 hook 接入与压测后再评 |
| 上游镜像 / 补丁 | `upstream/palazik-main`、`upstream/jlanba-main`、`upstream/walunt-main`、`upstream/fix-memcomp-dedup-length` | `e0ef958b6b` / `3fe9816abb` / `c4cf25d48c` / `39436fe165` | 上游追踪镜像与上游修复参照；保留 |

## OTA 与分析

- [ ] 获取手机当前 ROM 对应的正式完整 OTA，使用 `expected_build` 限定型号/版本；核对来源、metadata、提取分区和哈希。（已验证 `PJZ110_17.0.1.202(CN01)` 公开全量包审计 [50346451987](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50346451987)；待用户确认目标手机实际 ROM 版本）
- [x] 对照官方及候选 `boot`/`init_boot`/`vendor_boot`/`dtbo`/`vbmeta` 的 header、AVB 属性与容量，落实为构建/封包门禁：`tools/charon_boot_gate.py` + `tools/charon_ak3_package.py --stock-report`（PR #2）。
- [x] 明确 artifact 策略：在 `tools/charon_ota_audit.py` 与 `tools/charon_ota.py` 显式写入 `ARTIFACT_POLICY`（`reports_only`），说明 artifact 仅含分析报告与校验摘要，不含原厂镜像；长期归档按私有 `charon-reference` 规则处理。
- [x] 覆盖增量 OTA、失效链接、错误型号/版本、无 Range 支持、校验失败、网络中断；失败时清理残缺报告文件，不产生误导性的成功报告（PR #2 单元测试与 [50346451987](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50346451987) 已覆盖）。

## 研究和 CI

- [ ] 整理 SDDC、LZ4KD、ZMS 的补丁、接口、并发/生命周期覆盖及测试边界；完成真实接入、代码审查、压力测试和设备验证后再决定合并。
- [ ] 执行可比较的冷/热分层缓存构建，记录命中率、耗时、体积和失效条件，核对产物一致性与污染风险。
- [x] 排查 Actions 中 Node.js 20 action 弃用提示：已清点 `main` 全部 4 个工作流（`build.yml`、`charon-ak3.yml`、`charon-ota-analysis.yml`、`charon-ota-audit.yml`），共 16 处引用 `actions/checkout@v4`、`actions/upload-artifact@v4`、`actions/download-artifact@v4`，在 [50346451987](https://github.com/Caelvorun/charon-kernel-next/actions/runs/50346451987) 中 `upload-artifact@v4` 触发 Node `DEP0040` (`punycode`) 与 `DEP0169` (`url.parse`) 警告。待后续统一评估升级至基于 Node 24 的官方 action 主版本并回归验证。
- [ ] 根据既有 NPU 研究记录继续核验 Hexagon/HTP、QNN、模型、同步、热功耗和回退；不作为基本启动前置条件，也不宣称已经实机实现。

## 历史与证据保留

- [ ] 确认早期“看看能做其他的什么”“那边有没有号”“可以迁移”“下一批”等具体对象、范围和结果。当前可见会话没有足够上下文，不能标成已完成。
- [x] 已在本次更新中补充 PR #1/#2 提交及 50346451987 / 50346956397 / 50347040934 运行链接，保留上下游归属；后续实机阶段继续补齐。
- [ ] OTA、SDDC 和缓存 Actions artifact 记录将于 2027-01-01（UTC+8）到期；AK3 artifact 将于 2027-01-17 01:15（UTC+8）到期。及时评估和归档必要证据，避免公开隐私或未获授权的文件。

推荐顺序：固定当前 ROM 与恢复路径；复核上游和 AK3；完成容量与离线门禁；再做分阶段设备验证。缓存、SDDC 和 NPU 按独立研究线推进。

## PR #4–#10 对账与分项进度（2026-12-19 更新）

| PR | 合入提交 / 状态 | 核心变更 | CI / 验证 |
|---|---|---|---|
| PR #4 | `83cfc108` (已合入) | 新增 `tools/test_charon_ak3_install_sim.py` 与 `.github/workflows/charon-offline-tests.yml` 离线 CI | 绿 |
| PR #5 | `49eddbf1` (已合入) | 审计 `palazik/op13_kernel_6.18` test-95 (`ddd6fdf7`)，暂存充电补丁 `a8859c89` | Run `50438402352` 绿 |
| PR #6 | `8b896263` (已合入) | 审计 `walunt236/op13_kernel_6.18` (`6485ec57`)，暂存 `209073ea` 与 `3d621493`；排除关 kCFI/SCS/HARDENED_USERCOPY 提交 | Run `50440087001` 绿 |
| PR #7 | `e441e961` (已合入) | 修复 `docs/UPSTREAM-SYNC-TEST95-2026-12-19.md` 乱码与表格断行 | 绿 |
| PR #8 | 已合入 | 参考 AK3 静态拆解、`tools/ak3_assembly.py`、`packaging/k618-tuning/` 与离线结构检查 | 绿 |
| PR #9 | 已合入 | 修正 `docs/AK3-ASSEMBLY.md` 中 HMBird II 映射至上游 `JlANBA/op13_hmbird_II_6.18` | 绿 |
| PR #10 | `87942156` (已合入) | 将 `a8859c89`、`209073ea`、`3d621493` 正式接入 `.github/workflows/build.yml` 幂等构建步骤并硬拦截关闭安全硬化；新增 `tools/test_build_patch_integration.py` | Run `50445070818` 绿 |

### 专题分支审计结论（待逐项推进）

- **HMBird II 上游引用**：`upstream/palazik-main` 的 `scripts/fetch.sh`（`src/hmbird` 指向 `JlANBA/op13_hmbird_II_6.18`）与 `scripts/build_walt.sh hmbird` 已验证存在，可作为下一批 PR 迁入构建链；`libhmbirdm.so` 仅作为哈希锁定闭源用户态插件二进制引入。
- **memcomp（LZ4KD / SDDC / ZMS）**：`research/memcomp-lz4kd-guest-61868`（Run `49853586355` 绿）、`research/memcomp-sddc-zs-61868`（Run `50111937737` 绿）、`research/memcomp-zms-policy-61868`（Run `50089154775` 绿）、`research/memcomp-zms-transaction-61868`（Run `50091131522` 绿）均在独立 ARM64 guest 通过；尚未接入主线 live memcomp hooks，默认保持 LZ4 不变。
- **SUSFS 实验分支**：`exp/op13-61868-native-susfs`（`b545e1b`）最近一次 Run `49831420699` 结论为 `failure`（日志无步骤失败输出或已过期），需重新触发或排查工作流后再评估。
- **配置能力补齐**：`integration/ak3-61868-capability-gaps`（Run `50102081287` 绿）含 `tools/charon_capability_gaps.sh`，但相对 `main` 分叉较早，不可整分支合并（否则会删除 PR #1–#10 新增目录）；须按批 cherry-pick。
- **分层缓存**：`research/ci-cache-61868` Run `50112036229` 绿，待冷/热量化对比。
- **`integration/upstream-test93`**：相对 `main` 分叉较早，整分支合并会删除 PR #1–#10 新增门禁/封包/文档，**严禁整分支合并**；仅允许选择性回迁单个提交。
- **验证边界**：以上全部项目均**未实机验证**；ColorOS 17.0.2.300 开机问题上游仍未修复。
