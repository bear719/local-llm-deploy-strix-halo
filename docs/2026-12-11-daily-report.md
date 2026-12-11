<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-11

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / git / GitHub + HN 免登录 API + WebSearch，无浏览器、无站内直采）。二手数字均标注「他人实测，待本机验证」；`[UNVERIFIED]` 项不作决策依据。密钥读作 `$HOME/.llama-api-key`（600 权限文件），命令中以 `<本机密钥文件>` 占位。

---

## 一、★ 三项增量

1. **★ PR #34330（open）为 llama.cpp 新增 AMD Ryzen AI XDNA2 NPU 后端——首个「本机硬件 + 驱动已就位、主线正在实现」的 NPU 方向。** `ggml : add AMD Ryzen AI XDNA2 NPU backend`，默认 `GGML_XDNA=OFF`，走 mainline `drivers/accel/amdxdna`（`/dev/accel/accel*`），无需中间用户态 SDK；三块 AIE2P overlay：`xdna2-gemm-bfp16`（prefill `MUL_MAT` bfp16/Q6_K/Q8_0、分块 `GATED_DELTA_NET`、tiled `FLASH_ATTN_EXT`）、`xdna2-gemv-chain`（token generation）、MoE overlay。来源：<https://github.com/ggml-org/llama.cpp/pull/34330>（2026-12-10 更新）。**★ 本机一手硬件核查（决定性）**：`/dev/accel/accel0` 存在（字符设备 261,0，root:render）；`lsmod` 见 `amdxdna 184320 1` 且被 `amd_pmf`/`gpu_sched` 引用 → 驱动栈已就位；8219 已由 `flm serve hy-mt2-flash:1.8b` 占用（NPU 翻译/embed/ASR 在生产）；本机 fork `git log --grep '#34330'` 零命中 → 未落地。**判定**：PR 仍 open、默认关闭、覆盖 bfp16/Q6_K/Q8_0 与 MoE，本机线上 Qwen4 是 Q4_K-Medium + Vulkan，**当前不可直接套用**。定级 P1 观察，待合并且出现 Q4_K/Vulkan 混合证据再评估，禁止现在改启动参数。
2. **上游 b13120 → b13146（+26 build）**，最新 b13146（2026-12-10T16:20:36Z），其后 b13145/b13144/b13141/b13132。P2 二手复核（yodfz.com，2026-12-10）：b13121 把 Vulkan GCN 上 i-quant/K-quant matmul 由 64×64 → 128×128 tile，作者称 prefill 批尺寸最多 +16%，**仅 RADV/Vega 20 实测**，本机 RDNA3.5（gfx1151）非 GCN/Vega20 → 不命中；b13120 即 12-10 报告的 #33170 Vulkan topk_moe 优化（本机 backport 机会保留）；b13129 CUDA Inkling 偏置、b13132 ggml-hrx `.loomb` 均不命中。本批无一项直接命中本机 Vulkan+MoE 主路径（#33170 除外）。来源 <https://github.com/ggml-org/llama.cpp/releases>。
3. **decode 中位 66.79 t/s**（62.98 / 66.79 / 66.88，n64、temp0、prompt_n=5，短样本），与 12-10 的 64.72/61.05 同处 60–70 噪声带，配置零变更，**不判提升/回归**。prefill 4096 基线仍缺（A2 未闭合）。

## 二、配置与性能判据

线上配置零漂移：`P1Q5dense` 两分片、`-c 524288`、`total_slots=1`、`-ctk/-ctv q8_0`、`--ngram-cache 256 --ngram-io-threads 64 --cache-ram 8192 --ctx-checkpoints 1 --fit off`、`--spec-type draft-mtp --spec-draft-n-max 1`、`--host 0.0.0.0 --api-key-file <本机密钥文件>`。进程 PID 641187 自 12-06 21:19:56 启动未重启（约 4.3 天）；系统 uptime 自 12-06 07:04:28。build `b10824-75147a27e`（fork HEAD `75147a27e`）。采样 temp1/top_k20/top_p0.95/min_p0.05，`reasoning_format=none`。

| 指标 | 数值 | 条件 |
|---|---|---|
| decode 中位 | **66.79 t/s**（62.98 / 66.79 / 66.88） | `POST /completion`，n64、temp0、ignore_eos、prompt_n=5 |
| MTP 接受率 | **84.70%**（accepted 118,495 / draft 139,903） | `/metrics` 自 12-06 启动累计 |
| VRAM | 约 44 GiB / 96（46%） | GPU 58°C、use 4% |
| 驱动栈 | Mesa 六包 hold@26.0.8-1ubuntu0.3；RADV api 1.4.335；`amdxdna` loaded | 钉死状态不变 |

**四源交叉判据**（延续）：`/props`=none 不可信、`/slots`=`none,draft-mtp`、`ps`=`--spec-draft-n-max 1 -md mtp-...Q4_K_M`、`/metrics` 累计计数 → MTP 实际启用。

## 三、★ P2 他人实测：本机参数选择的三条佐证（全部待本机验证）

1. **16GB 显存 Qwen4-35B n-max 系统扫描**（KAN-H GitHub 一手调优文档）：65536 ctx / n24 / MTP1 → **70.8 t/s、接受率 0.954**；n34/262144 MTP1 → 51.74/0.676、MTP2 → 60.19/0.725；A/B 结论 `-ub 512→1024` prefill **+44%**、`mmap→none` 再 +58%、`moe-cache-mib 2000` 反而 decode 42.4（变慢）、`-t` 20>8、n3 与 n2 打平。**佐证本机 `-ub 1024` 与 MTP n1 选择合理**；`moe-cache-mib` 加大本机未启用，不动。来源：<https://github.com/KAN-H/llama-cpp-windows-deployment-skill/blob/main/references/guides/qwen4-35b-a3b-tuning.md>。
2. **8GB 卡 MTP 外挂扫描**（2026-12-05 二手聚合）：`--override-tensor per_layer_token_embd=CPU` 必需，10 层 24.0 t/s 峰值、14 层 OOM；MTP Q4_0 外挂在 4090 为 59.3→172.0（2.9×）、在 5060 8GB 仅 23.8→30.2（1.27×）→ **显存带宽决定 MTP 收益上限**，与本机 84.70% 接受率但 decode 仅 66.79 的观察一致。
3. **llamaperf 同硬件基准**：Qwen4 35B Q5_K / Radeon 8060S / 65536 ctx 上 Vulkan **686 prefill / 40.5 decode** vs ROCm 410/30.3，Vulkan 领先 ROCm 32K +30% / 64K +67% / 128K +117%，`-ub 2048` 时 pp2048 达 1448 t/s；同页 Mellum2.1 12B Q3_K_M **102.2 decode / 2554 prefill**。本机 Q4_K-M+512K+MTP 口径不同，不可直接横比，但佐证保留 Vulkan RADV 与 MoE 选型。

其余 PR/issue（均 open、未落地）：#34340（Spark draft 去 drafter 采样）、#33130（MoE 物理专家库去重）、#34342（Qwen4 相关 ReLU² FFN 守护）、#34344；#33256 `separate host weight copy per split` 12-10T19:56Z merged。本机 fork 对 `#33170 / #34330 / #33267 / #34174` 全零命中。关键仓库：kyuz0 12-08、gufo 12-10 `4d83997a66`（ROCm 路线不适用）、Nathanw1014 10-25、drluoto 08-28、kingjones777 仍 404。HN 近 14 天：`Local LLM development is here?` 507 分（观点无性能数字）、`Qe – Qwen3.8-Flash-Next wrote its own inference engine, 2x llama.cpp` 41 分。

## 四、出片侧（h3 配置零漂移）

`$HOME/drama-series-agent/config.json` mtime 仍为 2026-11-19 06:59。B0/B1/B3/B5/B6/B9/B10/B11 正常；延续漂移 B2（`steps=12` + `800×448` 横屏）、B4（母版 `1920×1080`）、B7（`.env` 的 `--vae-tiling` 仅面板路径生效）、B8（`comfyui_url=8188` 无监听，置空可消噪）、B12（业务模型名旧 Qwen3.6，不影响请求）。Mesa deb 备份仍缺失；h3-ncnn-vulkan 仍为 P1 未实测候选。

## 五、风险与验证

1. **XDNA2 NPU 后端 open、默认 OFF、无 Q4_K 覆盖证据**：硬件/驱动已具备但当前不可套用，禁止改参数；跟踪合并后的 Q4_K/Vulkan 混合后端证据。
2. **外部实测数字全部标注「他人实测」**：同硬件口径不同（ctx/量化/卸载），禁止直接相减得出本机提升结论。
3. **MTP 接受率是统计值不等于质量**：n-max 变更须人工核对输出（llama.cpp #27950）；累计值跨重启归零，不判回归。
4. **升级成对约束**：#32528 + #33651 必须成对，单独 cherry-pick #32528 会致 RADV pp 最高 −9%；禁整包升级、先备 Mesa deb、`vulkaninfo` 验证。
5. **`--purge` 非事务**：A/B 前手动备份 shots 目录，不依赖自动回滚。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
