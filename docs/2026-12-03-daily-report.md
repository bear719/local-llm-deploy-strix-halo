# 本机大模型运行快照 · 2026-12-03

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / `vulkaninfo` / `apt-mark` / git），探测窗口 05:00–05:05 CST。
> 外部数字分【事实】（一手接口/源码）与【他人实测，待本机验证】；本篇只保留对部署有复用价值的结论。
> 内存口径：BIOS UMA carve-out 96.00 GiB 为 iGPU 独占，host 可见内存约 30.47 GiB，物理统一内存约 126.5 GiB。

---

## 一、运行基线（仅列变化项）

| 项 | 实测 | 来源 |
|---|---|---|
| 进程 | 12-02 17:41 重启（上一快照为 12-02 下午的旧进程）；启动参数未变 | `ps -o pid,lstart` |
| 模型 / 量化 | Qwen3.6-35B-A3B Q5_K_P（26.10 GiB / 34.66B，MoE），MTP head 为 Q4_K_M，`n_embd=2048` | `/v1/models` + `/props` |
| 上下文 / 槽位 | 262144 / 262144，`total_slots=1` | `/props` |
| decode 三测 | 75.83 / 70.18 / 78.44 → **中位 75.83 t/s**（`n_predict=64`、temp 0、`ignore_eos`） | 本机 HTTP API |
| MTP 交叉判定 | `/props.speculative.types` 恒 `none`（不可信）；`/slots` 显示 `none,draft-mtp` 且 `speculative=true`；`ps` 含 `-md ...MTP-ONLY-Q4_K_M --spec-type draft-mtp --spec-draft-n-max 2`；`/metrics` 为 **68.89%**（重启后重新累计，短窗口） | 四源交叉 |
| 显存 | 36.59 / 96 GiB（重启释放，上一快照 53.44 GiB） | `rocm-smi` |
| 代理链 | 18090 passthrough → 8080；8080 无 key 返回 401，带 key 各端点 200；8219 NPU 上游在监听 | 本机 curl |
| GPU 栈 | RADV STRIX_HALO / Vulkan 1.4.335 / Mesa 26.0.8（6 包 hold） | `vulkaninfo` + `apt-mark` |
| prefill | 本日 HTTP prompt 仅 4–11 token，**不可比**；有效基线仍为 pp4096 **1463.91 ± 22.39 t/s**（12-01） | 本机 `llama-bench` |

decode 75.83 与上一快照 68.01 的差异落在 65–88 t/s 历史噪声带内，期间有进程重启、配置零变更，**不 declare 提升**。

---

## 二、【事实】上游 b12930：核心修复面向 DSV4.1 / Inkling2，本机零收益

- release **b12930**（2026-12-02T18:30:51Z）主体为 `vulkan: update topk_moe to handle bias rather than clamp (#32957)`，PR 于 12-02 merged。来源：<https://github.com/ggml-org/llama.cpp/releases/tag/b12930>、<https://github.com/ggml-org/llama.cpp/pull/32957>。
- 本机 fork HEAD 仍为 `75147a27e`（build b10824），`git log --grep` 确认 #32957 未落地；该修复目标非本机 Qwen3.6，**不建议 cherry-pick**。累计落后上游约 **2106 build**。
- 同轮 PR 筛查：#33327（Vulkan MoE cache 仅在内存异常时 split_groups）是唯一直接命中本机后端的候选，但本机 `-ngl 999` 全 offload 下 A1 已判不适用；#32741 限 HIP/ROCm RDNA3/4；issue #33498 限 Windows + ReBAR。三者均未落地。
- 同硬件工具链：kyuz0 仓库 12-01 新增 standalone Loom toolbox；gufo 12-02 五连提交主线为 serve/CLI Rust 化重构与 remap barrier 修复。来源：GitHub commits API。

---

## 三、【他人实测，待本机验证】BasinKV：KV 稀疏卸载，本机后端阻断

机制：每个全注意力头固定驻留 2048 token KV 于 GPU，全量历史以 INT8 / BF16 / WHT-INT4 存 pinned host RAM 或 NVMe，GPU 端评分 + UVA 异步预取；静态形状不改 FlashAttention / CUDA graph。来源：<https://zellige.ai/research/basinkv-launch>、<https://github.com/zellige-ai/basinkv>。

| 平台 | 配置 | 结果 |
|---|---|---|
| L4 24 GB | Qwen3.6-35B-A3B Q4_K_M，stock 自 64K OOM | BasinKV 256K 全程 67.12 t/s，GPU KV+索引 84.75 MiB |
| A100 80 GB | 同模型 @256K | 95.01 → 141.12 t/s（1.49×），KV 占用 -8.91 GiB |

**本机适用性：不可直接套用。** llama.cpp 集成路径要求 `-DGGML_CUDA=ON` + CUDA graph / PCIe UVA；本机为 Vulkan RADV + 私有 ROCmFP4 fork（ggml type 101），无 CUDA 设备。列认知项，不进优化清单。

---

## 四、【P0 方法论】一手源码核验推翻二手伪开关

二手源称 Vulkan 后端可用环境变量 `GGML_VK_FA_QTOK_FOLD` 把投机验证 token 与 GQA heads 折入同一 flash-attention tile。

一手核验：逐一拉取上游 master 的 `ggml/src/ggml-vulkan/` 全部 8 个源/头文件（含 `ggml-vulkan.cpp`），`QTOK_FOLD` / `qtok_fold` **零命中**；本机 fork 同目录亦零命中。来源：<https://api.github.com/repos/ggml-org/llama.cpp/contents/ggml/src/ggml-vulkan>、<https://raw.githubusercontent.com/ggml-org/llama.cpp/master/ggml/src/ggml-vulkan/ggml-vulkan.cpp>。

判定：`[UNVERIFIED]`，**禁止**写入任何启动命令。可复用规则：二手调优开关落地前，必须先在上游源码树与本机 fork 双端 grep 符号名；找不到即视为不存在。

---

## 五、出片侧（MiniMax-H3）：零漂移

配置 mtime 仍为 11-19；渲染后端 sd.cpp Vulkan `build-vk4`、steps 12 / 800×448 横屏 / cfg 1.0、并发 1、`need_gib=64`、母版 1920×1080 / crf18 / loudnorm 等项无变化。B2（steps 与画幅偏离社区共识）与 B8（8188 无监听、仅 Connection refused 噪音）两项漂移延续。cfg 1.0 对蒸馏模型正确，勿改。

上一快照的「帧数翻倍 → 4.82× 耗时」仍是跨平台（ComfyUI + 独显）参数视野，本机合规预算维持 `576×1024 / 90 帧 / 3.75s`。本日无新增 H3 一手证据。

---

## 六、风险与验证

1. **接受率跨重启不可比**：68.89% 对应 12-02 17:41 后重新累计的短窗口，与上一快照 86.16% 不可比；结构化输出仍须固定 prompt 逐字核对，不切 ngram-mod。
2. **不 declare 性能提升**：任何参数变更必须三测中位，固定 `-p/-n/-r/-fa/-ub/-ctk/-ctv`；测前 `pgrep -c sd-cli` 确认无渲染争用。
3. **Mesa 26.2.x 禁升级**：10-24 事故致 `VK_ERROR_INITIALIZATION_FAILED`，旧版 deb 已 404 无法回退，保持 6 包 hold。
4. **渲染串行铁律**：sd-cli 与 llama-server 共用 96 GiB carve-out，渲染必须经 gpu_arbiter（`need_gib=64`）或面板暂停 llama，禁止并发两个 sd-cli。
5. **二手/跨后端数字禁入生产参数**：BasinKV 依赖 CUDA，伪开关不存在于源码，两者均不得据此改启动命令。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
