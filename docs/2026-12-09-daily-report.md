<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-09

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / git / WebFetch 一手正文）。二手数字均标注「他人实测，待本机验证」；`[UNVERIFIED]` 项不作决策依据。

---

## 一、★ 三项增量

1. **PR #33651 一手核验（今日最大）：#32528 在 RDNA3 RADV 造成最高 9% prefill 回退，修复 PR 仍 open。** #32528（12-01 merged）对所有 `AMD_RDNA3` 开启 `cm1 MMQ magic bias`；#33651 主张仅在 `eAmdProprietary` 保留。作者基准（890M / gfx1150 / Mesa 25.2.8 RADV，`llama-bench -ngl999 -fa1 -b2048 -ub512 -p4096 -n0 -r3`）：Gemma 4 26B A4B Q4_0 pp4096 **526 → 567（+7.8%）**；评论补充 780M（gfx1103，wave32）Qwen3.5-MoE 35B Q4_K_M pp512 **461.1→478.1（+3.7%）**、pp2048 **455.9→471.8（+3.5%）**，tg128 无变化。**本机判定**：`git log --all --grep '#32528'` 与 `'#33651'` 均零命中 → fork b10824（10-07）早于 #32528，**当前不受该回退影响**；升级上游必须 **#32528 与 #33651 成对**带入，禁止单独 cherry-pick #32528。
2. **上游 b13053 → b13082**（+29 build），release 核心全为 Metal/CUDA：`#33999` Metal F8、`#34025` Metal F8 FA kv_rows、`#33709` RPC 零字节异步读修复（**唯一平台无关**）、`#33682` CUDA + qwen4exp 稀疏 FA、`#33990` Metal 稀疏 FA。本机 Vulkan APU 无直接收益，落后约 **2258 build**。
3. **decode 69.32 t/s**（12-08 为 62.57），配置零变更、样本 64 token / prompt_n=12，落在历史 60–88 噪声带内，**不判提升**。

## 二、配置与性能判据

线上配置与昨零漂移：`P1Q5dense` 两分片、`-c 524288`、`total_slots=1`、`-ctk/-ctv q8_0`、`--cache-ram 8192 --ctx-checkpoints 1 --fit off`、`--spec-type draft-mtp --spec-draft-n-max 1`、`--ngram-cache 256`、`--metrics --api-key-file <本机密钥文件>`。进程 PID 自 12-06 21:19:56 启动未重启（2d07h）。`stat` 实测两分片合计 **33.14 GiB / 35.59 GB**；`n_params` 56.38B / `n_ctx_train` 1,048,576 为历史值 `[历史值]`（本轮 props 未暴露）。

| 指标 | 数值 | 条件 |
|---|---|---|
| decode 中位 | **69.32 t/s**（67.58 / 69.79 / 69.32） | `POST /completion`，n_predict=64、temp=0、ignore_eos、cache_prompt=false |
| MTP 接受率 | **84.86%**（accepted 64,251 / draft 75,712） | `/metrics` 启动累计，昨 85.25%，持平 |
| VRAM | 44.19 GiB / 96（46.0%） | GPU 56→59°C、5→62% |
| 驱动 | Mesa 六包 hold@26.0.8；Vulkan 1.4.335 RADV STRIX_HALO | 钉死状态不变 |

**四源交叉判据**（延续）：`/props.speculative.types` 恒 `none` 不可信；`/slots` = `none,draft-mtp`；`ps` = `--spec-draft-n-max 1`；`/metrics` 有实际 draft/accepted 计数 → MTP 实际启用。

## 三、★ 外部 draft 与内置 MTP 双加载问题（PR #34129，open）

原文："when you load an external MTP drafter, if the model already includes an MTP drafter, both MTPs will be loaded even if only the external one will be used"。无性能数字。**本机判定**：当前走内置 `draft-mtp` 不命中；若后续上 DFlash2 外部 draft，须关注重复加载（当前 fork 无此 PR）。

## 四、★ Vulkan cm2 尾部整块加载（PR #34141，open，他人实测）

RTX 5090 pp512：gpt-oss-20b mxfp4 **12915→14875（+15.2%）**、Nemotron-3-Nano-30B Q4_K_M **10914→11480（+5.2%）**、Moonlight-16B-A3B Q4_K_M **16717→16968（+1.5%）**。测量平台为 NVIDIA 编译器，gfx1151 RADV 无数据，列 P2 观察，**禁直接外推**。

## 五、上游与社区动态

- **MTP n-max 1 优于 3**（CyberQ 12-04，二手聚合）：Qwen4-35B-A3B 128K、16 GB 卡、26 层落 CPU，草稿 3 接受率约 37%、长文 40→31–34 t/s 反慢；草稿 1 接受率 76–82%、temp0 下 40.6→51.1 t/s（+26%）。本机 n-max=1、接受率 84.86% 与该档一致 → 为 A4「n-max 2 A/B」提供保守边界，**不据此直接改 2**，倍数不可外推。
- **同硬件 Vulkan vs ROCm 与 Loom**（llamaperf 12-02，一手 WebFetch）：Strix Halo 128GB / Inkling-2-Mini UD-Q4_K_XL，llama.cpp Vulkan 26.5 t/s decode / 397 t/s prefill@2K；Loom 0.2.0 + dspark 63.2 / 2186；原文 "Vulkan beats ROCm on this chip (21.7 vs 16.9 decode, 308 vs 211 prefill at 32k)"。佐证保留 Vulkan RADV 路线；Loom 为独立引擎，不可与本机 llama.cpp 直接比较。
- **DFlash2 高端卡放大**（ZStack GPUWorks，二手聚合）：RTX PRO 6000 96GB 166→461–535 t/s（2.8–3.2×）、RTX 5090 32GB ~183→502 t/s（~2.7×），5 层 / 3.95 亿参数 / 790 MB draft、平均接受长度 5.5–5.9。SGLang/高端独显路线，仅作背景证据；本机 fork 权重仍零命中。
- **1M 双 R9700 非 llama.cpp 基准**（doug.sh 12-05，一手 WebFetch）：radiance 2.5.0 + IQ8R int8 + int8 KV + DFlash2，TP2，950K prompt prefill ~7900 t/s、decode drafter on ~150 / off ~50 t/s；19 GiB n-gram 表 pin 到 host RAM。非 llama.cpp、非 APU，数字不进本机对比；pinned RAM 仅作未来 1M 内存规划参考。
- **HN《Local LLM Development is here?》**（12-07，141 分 / 172 评论，观点）：Qwen4 35B A3B 与云端同任务，规划 4m30s vs 6m、实现 89min/10 次纠正 vs 58min/4 次纠正，结论 "Use GPT for planning and Qwen4 for implementation"。工作流观点，无推理性能数字。
- **h3-ncnn-vulkan 再收录**（12-01 版本）：RX 9060 XT 832×480/124f 83.81→51.15 s/it（1.64×）；显存预算 1920×1088/243f 40.625→25.875 GiB。与 12-04 一手核验一致，本机仍未安装未测。
- 关键仓库 12-08 提交：`kyuz0` `d6379abd85`（Loom speculation 关闭时禁用两轮续写）；`gufo` 五连（qwen4exp OpenEncoded n-gram row reader / qwen3-tts HIP decode graphs）——ROCm/Loom 路线不适用。
- 10 个候选 PR（`#33830 / #34141 / #34129 / #33651 / #34035 / #33695 / #34136 / #33754 / #32528 / #33267`）经 `git log --all --grep` 全部确认**未落地**本机 fork。

## 六、出片侧（h3 配置零漂移）

`$HOME/drama-series-agent/config.json` mtime 2026-11-19 06:59（未变）。B0/B1/B3/B5/B6/B9/B10/B11 正常；延续漂移 B2（`steps=12` + `800×448` 横屏）、B4（母版 `1920×1080`）、B7（`.env` 的 `--vae-tiling` 仅 API 面板路径生效）、B8（`comfyui_url=8188` 无监听噪音项）、B12（业务模型名旧 Qwen3.6，不影响请求）。Mesa deb 备份仍缺失；h3-ncnn-vulkan 仍为 P1 未实测候选。

## 七、风险与备份

1. **上游 RDNA3 RADV prefill 回退（#32528）**：本机当前不受影响；升级时若只带 #32528 不带 #33651，gfx1151 RADV pp 可能回退最高 9%（他人实测，890M/780M，待本机验证）。升级前后各跑一次 `llama-bench -p4096 -r3` 对比。
2. **上游升级（C2）**：落后 ~2258 build，今日批次全为 Metal/CUDA，本机 Vulkan 无收益，#33709 为平台无关 bugfix。禁止整包升级 v1.1.x（`llama_batch` API 破坏 + 私有 ROCmFP4 type 101 丢失），只逐 PR cherry-pick；涉及 RDNA3 MMQ 必须 #32528 + #33651 成对。
3. **DFlash2 兼容性 `[UNVERIFIED]`**：draft 头为 Qwen3.6 训练，能否驱动 Qwen4 P1Q5dense 未验证；且 #34129 双加载问题本机 fork 无修复。下载后仅离线 smoke test，禁止进生产。
4. **思考链双口径 / 上下文未归因 / decode 噪声**：延续昨判定；69.32 与 62.57 同属噪声带，不 declare 提升；MTP 84.86% 启动累计与昨同口径，窗口同步增长。
5. **驱动栈红线 / Mesa deb 备份**：Mesa 26.0.8 六包 hold，升级前须 `apt-get download mesa-vulkan-drivers libgl1-mesa-dri libglx-mesa0 libegl-mesa0 mesa-libgallium libgbm1` 预置并 `vulkaninfo` 验证。
6. **回滚资产禁删**：延续昨清单。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
