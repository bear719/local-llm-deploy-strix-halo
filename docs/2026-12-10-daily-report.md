<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-10

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / git / WebFetch 一手正文）。二手数字均标注「他人实测，待本机验证」；`[UNVERIFIED]` 项不作决策依据。密钥一律读作 `$HOME/.llama-api-key`（600 权限文件），命令中以 `<本机密钥文件>` 占位，不出现明文。

---

## 一、★ 三项增量

1. **上游 b13082 → b13120（+38 build），核心 #33170 是近期第一条直接命中本机 Vulkan + MoE 路径的上游修复。** release `vulkan: optimize expert selection in topk_moe (#33170)`（2026-12-09 merged）：Top-K MoE argmax 扫描改用编译期界，`probs[]`/`selection_probs[]` 留在寄存器避免 spill 到 local memory，非法项预置 `-INFINITY` 去掉逐次有效性检查。作者 `test-backend-ops` 微基准（512 token、49 单元中位数，负值为耗时下降）：Radeon iGPU 160 experts **−19.1%** / 288 −11.9% / 384 −13.6%；RTX 5060 Ti 160 −14.1% / 288 −34.3% / 384 −41.1%。**本机判定**：`git log --all --grep='33170\|compile-time bound\|-INFINITY'` 零命中，fork HEAD `75147a27e`（10-24）未含此优化；本机正是 Vulkan + A3B MoE，列 **P1 backport（需重建，非热修）**。倍数来自 iGPU/RTX 微基准，不可外推到 gfx1151 端到端，须本机 A/B。来源：<https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b13120> · <https://github.com/ggml-org/llama.cpp/pull/33170>（2026-12-09）。
2. **PR #34174（open）：`LLAMA_KV_MMAP_DIR` 把 qwen4exp 的 QSA K/V 放进稀疏 mmap 文件。** q8_0 KV 下每 token 13.6 KB 设备内存中 10.9 KB（QSA K/V）移到 host，约 **5× more context per GB of VRAM**；indexer cache / GDN state 仍留设备。本机 524288 ctx + q8_0 已在 96 GiB 池内无压力，当前无收益；未来若拉 1M 且设备内存不足，此 PR 比「q4_0 KV + 关 MTP」更优雅。仍 open，禁提前改配置。来源：<https://github.com/ggml-org/llama.cpp/pull/34174>（2026-12-09 更新）。
3. **decode 61.05（短 n64）/ 64.72（长 n128）t/s**，配置零变更、进程未重启，落在历史 60–88 噪声带内，**不判提升/回归**。长样本 prefill 173.5–194.4 t/s（prompt_n=39，非 4096 基线，A2 仍缺）。

## 二、配置与性能判据

线上配置与昨零漂移：`P1Q5dense` 两分片（合计 33.14 GiB / 56.38B 参数）、`-c 524288`、`total_slots=1`、`-ctk/-ctv q8_0`、`--cache-ram 8192 --ctx-checkpoints 1 --fit off`、`--spec-type draft-mtp --spec-draft-n-max 1`、`--ngram-cache 256 --ngram-io-threads 64`、`--metrics --host 0.0.0.0 --api-key-file <本机密钥文件>`。进程 PID 641187 自 12-06 21:19:56 启动未重启（3d07h）；`n_ctx_train` 1048576（原生 1M）。

| 指标 | 数值 | 条件 |
|---|---|---|
| decode 中位 | **61.05 t/s**（61.05 / 61.46 / 60.93，短 n64）｜**64.72 t/s**（63.55 / 64.72 / 64.96，长 n128） | `POST /completion`，temp=0、ignore_eos、两组独立 prompt |
| MTP 接受率 | **84.71%**（accepted 90,802 / draft 107,195） | `/metrics` 启动累计，昨 84.86%，持平 |
| VRAM | 44.51 GiB / 96（46.4%） | GPU 60°C、测速瞬时 69% busy |
| 驱动 | Mesa 六包 hold@26.0.8-1ubuntu0.3；Vulkan 1.4.335 RADV STRIX_HALO | 钉死状态不变 |

**四源交叉判据**（延续）：`/props.speculative.types` 恒 `none` 不可信；`/slots` = `none,draft-mtp`；`ps` = `--spec-draft-n-max 1`；`/metrics` 有实际 draft/accepted 计数 → MTP 实际启用。

## 三、★ gufo DFlash2 采样先验重标定（他引擎一手）

gufo 12-09 提交 `36c7dcc231fb` 按**默认采样档**（temp1/top_k20/top_p0.95）重测 DFlash2 先验：Qwen4 C1 decode **101.3→109.3 t/s（+7.9%，36 次请求中 32 次更快）**、C4 173.7→174.5；Flash-Next C1 62.0→63.1（+1.7%）、C4 97.7→99.5（+1.8%）；greedy 不变。「把采样温度减半」方案被否决（Flash-Next −4.0%）。同日 `3224d0066c54` 修复 qwen4exp Q6_K routed gate/up experts（ROCm 专用）。来源：<https://api.github.com/repos/gufo-org/gufo/commits/36c7dcc231fb>（2026-12-09T18:02Z）。**本机判定**：gufo 是独立 ROCm 引擎，数字不可外推；但「先验必须按实际采样档重测」方法适用于本机 DFlash2 候选评估（当前 draft 权重零命中）。

## 四、上游与社区动态

- **b13115/b13111/b13107/b13105** 为常规滚动；`#33578 deepseek41 prompt processing optimization` 12-09T16:50Z merged（非本机模型）。来源 releases API（2026-12-10 抓取）。
- **PR #33007（open）**：qwen4exp QSA selection 由全缓存 mask 改为 K/V row lists 传递，减少随缓存增长的 mask 扫描与跨序列污染；CPU + CUDA 实现，Vulkan 后端无数据 → 列观察项。
- **issue #34232（open）**：Windows / HIP 上 `llama-speculative --spec-type draft-mtp` 加载外部 MTP sidecar 触发 0xC0000005 崩溃（RX 9070 XT / RX 5700 XT，Qwen3.8-27B + mtp Q4_0），`llama-cli` 单跑正常 38.61 t/s。本机 OS=Linux、backend=Vulkan、走 `llama-server` + 内置 draft-mtp，三处均不命中，仅作风险边界记录。
- **DataLearner Qwen4-35B-A3B 部署实测**（2026-12-05，一手 WebFetch）：RTX 5070 Ti 16GB + 32GB DDR5 / Ollama 0.40.21 / Q4_K_M（35% GPU），8K **74.3 t/s**、prefill 404、TTFT 0.16 s、显存峰值 15,442 MiB；32K 66.4；纯 CPU 16.0；冷加载 2.0 t/s 为页缓存未热假象。架构说明：256 experts、每 token 8 路由 + 1 共享、约 20B Engram、约 2B MTP。本机非同硬件、非 llama.cpp，仅作架构与冷热态参照。来源：<https://www.datalearner.com/blog/qwen4-35b-a3b-local-deployment-tutorial-benchmark>。
- **motif64 同硬件二手聚合**：Strix Halo / Radeon 8060S / 38 GB VRAM 上 UD-Q6_K_XL + 原生 MTP draft 2（+22–27% generation）、262144 ctx + q8_0 KV、**22 GB n-gram 表常驻系统内存「at no speed cost」**、stock llama.cpp master Vulkan/RADV。n-gram 常驻 host 与本机 `--ngram-cache 256` 策略同向；量化档更高，不做直接对比。
- **关键仓库零增长**：kyuz0 最新 12-08 `d6379abd85`、Nathanw1014 10-25、drluoto 08-28；kingjones777 仍 404。HN 12-09 新帖 4 条（手机 NPU 20 tps / GreenCube 185 GPU 索引 / 量化诊断工具 / 1500 tok/s API），未核验性能数字不入对比表。

**本机 fork 落地检查**：候选 `#33170 / #34174 / #33007 / #33774 / #34141 / #33651 / #32528 / #33626` 经 `git log --all --grep` 全部未落地（#33170 为本轮新查）。#32528 与 #33651 必须成对升级，不得单独回补 #32528。

## 五、出片侧（h3 配置零漂移）

`$HOME/drama-series-agent/config.json` mtime 2026-11-19 06:59（未变）。B0/B1/B3/B5/B6/B9/B10/B11 正常；延续漂移 B2（`steps=12` + `800×448` 横屏）、B4（母版 `1920×1080`）、B7（`.env` 的 `--vae-tiling` 仅 API 面板路径生效）、B8（`comfyui_url=8188` 无监听噪音项）、B12（业务模型名旧 Qwen3.6，不影响请求）。Mesa deb 备份仍缺失；h3-ncnn-vulkan 仍为 P1 未实测候选。

## 六、风险与验证

1. **#33170 倍数不可外推**：来源为 Radeon iGPU / RTX 5060 Ti 的 `test-backend-ops` 微基准，非 gfx1151 端到端 decode，必须本机 A/B 后才采纳。
2. **decode 数据不可跨 prompt 比较**：短 61.05 / 长 64.72 / 昨 69.32 三组 prompt 与 GPU 瞬时占用不同，差异落噪声带，禁止据此判定性能变化。
3. **驱动栈回归风险**：Mesa 26.2.5 曾致 Vulkan 完全不可用，6 包 hold；升级前必须备份 deb + `vulkaninfo` 验证。
4. **思考链与鉴权**：`reasoning_effort=off` 直连实测 500，正解 `chat_template_kwargs.enable_thinking=false`（18090 自动注入）；8080 无 key 一律 401，自动化脚本走 `Authorization: Bearer $(cat <本机密钥文件>)`，禁硬编码。
5. **`--purge` 非事务**：A/B 或试渲染前手动 `cp -a shots/<id> /tmp/...`。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
