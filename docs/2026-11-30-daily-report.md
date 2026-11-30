# 运行快照 · 2026-11-30（日报第 71 次）

来源：本机每日自动探测，2026-11-30 05:00–05:15 (GMT+8)，全 API 通道。
数据纪律：本机实测为唯一「本机事实」；社区数值一律标注「他人实测，待本机验证」并附来源 URL。

本期五条主结论：

① **P0 新证据：JSON escaping 只打崩 ngram-mod，native MTP 不受影响** —— Mac Studio M5 Ultra 2400+ runs，`--spec-type ngram-mod` 在 JSON tool-call 场景接受率 79%→10.9%、净加速归零，native MTP 仍 79–82% 接受 / +61–63%；本机 `draft-mtp` 策略获直接佐证，**明确不切 ngram-mod、不调 n-max**；
② **上游 `b12839 → b12847`（+8 build，落后 ≈2023）**；新 PR #33318（EXP gcn fattn→LDS）、#32867（HIP dpp）、#33197（**Vulkan short-row soft_max**，本机后端唯一新相关项）、issue #30832（RDNA2 FA，本机 RDNA3.5 不受影响）；
③ **P0 一手核验 AMD 周度基准流水线**：`ggml-org/llama-install.sh` 确有 `bench-gfx1151.yml` / `bench-gfx1201.yml`（每周三 UTC 00:00、10 轮、覆盖 PP512/TG128 与上下文衰减）；此前仅为 P2 二手报道；
④ **P2 同硬件 Vulkan vs ROCm prefill 阶梯**（kblip）：16k 633/346、32k 578/213、64k 491/117 t/s —— 支持本机维持 Vulkan 栈；
⑤ **decode 84.20 t/s 中位**（昨 80.57；配置零变更、进程未重启，归短样本抖动，不 declare 提升）；MTP 累计接受率 85.62%（25444 draft）。

---

## 一、平台实测

探测 05:00，进程未重启（沿用 11-28 08:48 启动的实例）。

| 项 | 值 |
|---|---|
| 8080 | 带 key `/props`、`/v1/models`、`/slots`、`/metrics` 全 200 |
| 18090 docproxy | passthrough → 8080，`npu_upstream`=8219 |
| model / n_ctx | `Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf`（26.1 GiB，34.66B）/ 262144 |
| slots / 模态 | 1；vision+video，audio 关 |
| MTP 状态字段 | `/props.params.speculative.types="none"`；`/slots[0].speculative=true` 且 `params.speculative.types="none,draft-mtp"`（字段反复）。**判定固定 ps + /metrics** |
| 启动交叉验证 | `-md ...MTP-ONLY-Q4_K_M.gguf --spec-type draft-mtp --spec-draft-n-max 2` |
| build | b10824-75147a27e |
| KV / cache | `-ctk/-ctv q8_0`，`-cms 8192 --cache-ram 16384 --ctx-checkpoints 16 --context-shift` |
| **decode** | **84.20 / 79.27 / 84.98，中位 84.20 t/s**（n64, temp0, GPU 56°C/1%） |
| prefill | 短样本 prompt_n 8/4/4 不可比 |
| **MTP 接受率** | 累计 **85.62%**（25444 draft，非零小样本） |

---

## 二、MiniMax-H3 配置核查

`$HOME/drama-series-agent/config.json` mtime 11-19 未变，sd.cpp 空闲。B0/B1/B3–B7/B9–B11 全绿；**B2 双漂移（steps=12、800×448 横屏）+ B8（8188 无监听）延续**。

三组独立 P2 来源一致给 steps 20–30 / CFG 4–7 / 480p 起步；本机 B2 偏离更明确，蒸馏 CFG 1.0 不动。

---

## 三、上游动态（一手源）

- release **b12847**（11-29 18:11Z），同日 b12846/b12845/b12844/b12843；昨 b12839 → +8 build；本机 b10824 落后 ≈**2023** build。
- 新 PR / issue：

| PR / Issue | 状态 | 内容 | 本机相关性 |
|---|---|---|---|
| #33318 | open / **[EXP] WIP** | `gcn fattn direct to lds` | GCN 系 AMD 内核实验；本机 gfx1151 为 RDNA3.5，**不可用于生产** |
| #32867 | open | `HIP: dpp path for warp_prefix_inclusive_sum` | HIP 专用，本机 Vulkan 不适用 |
| #33197 | open | `Vulkan: one thread per row for soft_max and sum_rows on short rows` | **Vulkan 后端相关**，短行 soft_max 优化；待 gfx1151 实测 |
| #30832 | issue open | Vulkan RDNA2 FA 严重降速（绕 `maxComputeSharedMemorySize==65536`、强制 Wave32） | 明确 RDNA2（RX 6600 XT），本机 RDNA3.5 不受直接影响 |
| #33314 | open | `model: add get_yarn_attn_factor` | 长上下文/YaRN 视野，非当前配置 |
| #31802 | open | `ggml-cuda` MMA KV 反量化 | **延续 11-29 认知修正**：CUDA-only，勿归为 AMD PR |

- **落地核对**（`git log --oneline --all --grep='<PR号>' -i`）：#33318/#32867/#33197/#30832/#33267/#32758/#33045/#33063 全部无匹配 → 未落地；`#27950` 修复已随 `a515d6093` 落地。沿用 11-22 修正：**禁止用 `git merge-base --is-ancestor <PR号> HEAD`**（PR 号非 git 对象）。
- gufo 11-29 五连：f79f98a0（inkling2 sketched head + per-KV-head drafter 加速 DSpark proposal）、7a5fc512（tool_choice none 标记）、19c0910f/7d57a6d6（cache 磁盘共享计数与分支切换写阻塞）、a07856bb（serve rerank）。方向为投机 proposal + 缓存稳健性。
- kyuz0 11-29 c7211b65（Merge PR #147 Gufo XDNA runtime 修复），11-28 两连编译匹配 Linux NPU designs；同硬件 NPU 方向，与本机 Vulkan LLM 链路无交叉。
- **P0 一手核验**：`ggml-org/llama-install.sh` 仓库确有 `bench-gfx1151.yml` / `bench-gfx1201.yml`，每周三 UTC 00:00、10 轮平均、覆盖 PP512/TG128 与上下文衰减。具体吞吐数字仍属二手，且为通用模型非本机私有 fork。

---

## 四、社区数字采纳原则（P2 二手聚合，他人实测待验证）

| 来源 | 关键数据 | 本机立场 |
|---|---|---|
| **JSON escaping vs native MTP**（一手技术原文，WebFetch 全文） | Mac Studio M5 Ultra 512GB，b12726 Metal，2400+ runs：`ngram-mod` plain-code 79%/+56% decode，JSON tool-call 后 10.9%/净加速 0%；native MTP JSON 场景仍 79–82%/+61–63%。原因：prompt lookup 靠 token ID 字面匹配，JSON 转义打碎公共前缀；MTP 从 hidden states 预测 | **本机 `draft-mtp` 不受影响，不切 ngram-mod**。边界提示：strict `json_schema` + low effort 下 DeepSeek MTP 出现 4096-token whitespace loop，本机结构化输出须人工核对 |
| kblip · Strix Halo Vulkan pp 修复 | vs ROCm：16k **633/346**、32k **578/213**、64k **491/117** t/s；depth 0 时 ROCm 略胜（742/703） | A2 关键佐证：同硬件 Vulkan 长上下文 prefill 优势显著，支持维持 Vulkan 栈 |
| llamaperf 报告 | RTX 5090 + Flash-Next NVFP4 @310K，`spec 7` 接受率 73.8%，106.8 t/s decode / 722 t/s prefill，98.44% cache reuse | 长上下文 + 高 draft 数对照；本机 n=2 保守但稳定 |
| llamaperf / gist 报告 | Flash-Next IQ3_S @178K 56.2 t/s / 1490@128K；M1 Max 64GB 2.75bpw MTP 25–39 t/s 保持到 ~130k，DFlash2 45k 后失效 | MTP 长上下文稳健性佐证 |
| 128GB 统一内存 Vulkan 横评 | 27B Q4_K_M 13.3 / Q5_K_M 12.1 / Q6_K 10.4 / Q8_0 8.2 t/s @32K | 量化阶梯视野；本机 35B MoE 不同族，不直接比 |

---

## 五、优化候选（未执行，均需 A/B）

- **A0 host 收窄**（P0 安全项，52+ 日未解）：`--host 0.0.0.0` → `127.0.0.1`。
- **huge pages**（P1）：`GLIBC_TUNABLES=glibc.malloc.hugetlb=1`，前置满足；判据 = 三轮 decode 中位提升 >3% 才保留。
- **MoE cache 缩容 A/B**（P1）：`--cache-ram 16384` → 8192；判据 = decode 中位 + prefill TTFT 同时不劣化。**#33248 与 FLE 均为降速换 RSS，勿只看内存下降**。
- **投机策略**（P1 维持）：native `draft-mtp` n-max=2；**禁止切 ngram-mod**（JSON 场景 79%→10.9%）；n=3 仅作人工质量核对实验。
- **A2 prefill 基线补测**（P0）：`llama-bench -p 4096 -n 0` 闭合最大盲区；kblip 数据给出对标方向。
- **模型 C 加载**（P1）：候选 `imatrix-v2.gguf`（88G）+ `MTP-ROCmFP4-FAST.gguf`（2.3G），88G 接近 96 GiB UMA 上限；切换须在面板改 `-m/-md`，先查 VRAM 余量。

---

## 六、风险与验证

- **MTP 输出质量需人工核对**：接受率高 ≠ 输出正确，累计 85.62%（25444 draft）仍需对重要输出人工抽查；#27950 rejection sampling 修复已落地，历史「未解」作废。维持 `--spec-draft-n-max 2`。
- **结构化输出边界（本轮新增）**：strict `json_schema` + low effort 下 MTP 出现 4096-token whitespace loop（DeepSeek/Mac 栈，他人实测）；本机若有 JSON Schema 强约束任务，需核对输出是否陷入重复。
- **MTP 状态字段不可信**：`/props`/`/slots` 字段反复；判定固定为 `ps` + `/metrics` 交叉验证。
- **decode 基线**：84.20/79.27/84.98，短样本 n64 抖动 ±5；维持 68–88 t/s 区间表述，不与昨日 80.57 做趋势声明。
- **h3 假 key 风险延续**：`llm.api_key="llamacpp"` 非 8080 真实 key，靠 docproxy 注入；排障先查 `curl http://127.0.0.1:18090/health`。
- **跨栈数据不可直接套用**：rdna-boosts / FLE / Gufo ROCm / kblip 数字分属 HIP、CUDA、不同模型；P2 把 H3 写成 llama.cpp 后端属失真，仅取参数区间。

---

许可：CC0-1.0，公共领域贡献，无任何限制。
