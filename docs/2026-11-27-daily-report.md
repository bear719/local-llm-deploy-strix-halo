# 运行快照 · 2026-11-27（日报第 69 次）

来源：本机每日自动探测，2026-11-27 06:00–06:15 (GMT+8)，全 API 通道。
数据纪律：本机实测为唯一「本机事实」；社区数值一律标注「他人实测，待本机验证」并附来源 URL。

本期四条主结论：

① **8080 进程重启**：PID 538446 → **13133**（11-26 21:44:51 启动），MTP 计数清零重算，累计接受率 86.64%（非同条件，不与昨 84.09% 比）；
② **上游 v1.1.0 正式版 + nightly b12785（+57 build，落后 ≈1961）**：DFlash 拆四种 draft 方法、`llama_batch` 弃用、MoE cache 移出 graph → 整包升级路径受阻，仅可逐 PR cherry-pick；
③ **HN 221 分爆帖 → `stew675/llama-cpp-rdna-boosts`**：gfx1151 明确支持，19 补丁含 UMA GTT expert store / adaptive MTP / qwen4exp；他人实测 35→55 t/s decode、700→1300 t/s prefill（R9700 eGPU）。**HIP 限定，本机 Vulkan 栈不可直接套用，列为认知项**；
④ **decode 中位 85.06 t/s**（并发长请求下 3 测极差 0.41），较昨 79.90 高 6.5%，归抖动/条件不同，不 declare 提升。

> 带 key 调用的通用形式：`curl -H "Authorization: Bearer <本机key文件读取>" http://127.0.0.1:8080/props`；key 存 600 权限文件，命令中禁止出现明文。

---

## 一、平台实测

探测 06:00–06:10，进程 PID 13133（11-26 21:44 重启）。

| 项 | 值 |
|---|---|
| 8080 | `/props`、`/v1/models`、`/slots`、`/metrics` 带 key 全 200 |
| 18090 docproxy | passthrough → 8080，`npu_upstream`=8219 |
| model / n_ctx | `Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf`（26.1 GiB，34.66B）/ 262144 |
| slots / 模态 | 1；vision+video，audio 关 |
| MTP（/props） | `"none"` ← 不可信；`/slots[0].speculative=true`，`params.speculative.types="none,draft-mtp"`（字段反复出现/消失） |
| 启动交叉验证 | `-md ...MTP-ONLY-Q4_K_M.gguf --spec-type draft-mtp --spec-draft-n-max 2` |
| build | b10824-75147a27e |
| KV / cache | `-ctk/-ctv q8_0`，`-cms 8192 --cache-ram 16384 --ctx-checkpoints 16` |
| **decode** | **82.xx / 85.xx / 85.xx，中位 85.06 t/s**（并发长请求期间 3 测极差 0.41，GPU 85°C/97%，非空闲态） |
| prefill | 短样本 prompt_n=14（85–94 t/s）不可比；`/metrics` 累计均值 521 t/s 非单次 |
| **MTP 接受率** | **86.64%**（draft 64,308 / accepted 55,718，新进程累计） |

**decode 测量受并发干扰**：三次实测期间存在另一长上下文请求（prompt 128k→158k tokens），非常空闲态。数值稳定但与历史「空闲态」基线不完全同条件；**68–88 t/s 区间继续有效，不做跨日趋势判断**。

---

## 二、MiniMax-H3 配置核查

`$HOME/drama-series-agent/config.json` mtime 11-19 未变，sd.cpp 空闲。B0/B1/B3–B7/B9–B11 全绿；**B2 双漂移（steps=12、800×448 横屏）+ B8（8188 无监听）延续**。蒸馏模型 cfg 保持 1.0，勿改为 7–9。

---

## 三、上游动态（一手源）

- **★ v1.1.0 正式版（2026-11-26 09:16Z）**：新增 Inkling 2 家族、Domyn Edge 4B、Zaya1 8B、RAON-1-mini、Hy4 flash；**DFlash 投机拆为 `draft-dflash`/`draft-dflash2`/`draft-dspark`/`draft-lilicorr` 四种独立方法**；**`llama_batch` API 弃用改 `llama_batch_ext`**（#32306/#32356）；MoE cache 移出 `llama-graph`（#32157/#32636）；server slot scheduling 重构；新增 `target_bpw`/`target_size` 逐张量量化。
- 上游 nightly **b12785**（11-26 21:31Z），含 DFlash2 Inkling-2-Mini 支持（#33073）、BF16 src1 MUL_MAT（#32533）。
- 新 PR（11-26 20:51–21:57Z）：**#32215**（HIP ddp sum reduction）、**#32668**（ROCm 升 10.2.0）、**#32224**（HIP few-row MMQ WMMA for RDNA3.5 = 本机 gfx1151）、#33098 merged（OpenCL 多 token f32 GEMV for spec verify）、#28898（fp8/nvfp4 量化 scale）、#33149（CUDA UE4M3 解码）。
- **落地判断**：#33045/#33063/#32839/#31234/#32936/#32540/#32472 均未落地；fork HEAD=`75147a27e`，#27950 fix 已含。**v1.1.0 的 API 变更影响未来整包升级路径，本机 fork 不可直接替换。**
- gufo 11-26 五连：9faf2a84（fix serve tool_reference）、e9be34df（Open WebUI call context items）、132429fb（对话轮次转写），以 serve/工具链为主，无解码内核变更。

---

## 四、社区数字采纳原则（P2 二手聚合，他人实测待验证）

| 来源 | 关键数据 | 本机立场 |
|---|---|---|
| **stew675/llama-cpp-rdna-boosts**（GitHub 一手 README，328 stars） | 19 补丁基于上游 `919794500`，支持表明确列 gfx1151；`0002` adaptive MTP、`0004` BF16 KV+FA、`0011` qwen4exp、`0015` UMA GTT expert store；R9700/ROCm 7.14.1 配置 8192 MiB + `-ncmoe 20` → prefill 884 / 128K 深度 decode 57.1 t/s | **HIP/ROCm 补丁集，本机 Vulkan RADV + 私有 ROCmFP4 type 101 fork，补丁不可直接套用**；仅作「APU 专项优化实证存在」认知项 |
| RustingStrata BENCHMARKS.md（GitHub 一手） | 3060 12G，35B-A3B UD-Q5_K_M，9 配置 sweep 最优 `-cmoe --moe-cache-mib 7500 -ngl 99 -fa on -t 6 -ub 2048 -b 2048` → 64.4 t/s；Q3_K_M + MTP 101.1 t/s@87.5%；Flash-Next IQ2_XS 需 `--cpu-moe` 才支持 MTP | 为 A1 缓存 A/B 提供具体参数；跨平台不可直接比较 |
| getrigbase · Strix Halo | 395/27B Q4_K_M + MTP **25.0 t/s**；**MTP n=2 保留 71%，n=3/4 反而更慢（27.8/27.4）**；388/35B-A3B 68 t/s@短、21.7@256K | 支撑「维持 n-max=2」决策 |
| llamaperf · 125B Flash-Next | 107.24 → 137.12 t/s（+27.9%）加 MTP Q8_0 头，接受率 75.59%，prefill −24% | MTP 头提速但牺牲 prefill |
| aidaily.fyi（二手中的二手） | DFlash2 草稿头（~350MB）使 Flash-Next 解码几何平均 +17%，列表 +39% / 散文 −3% | 仅观察，不采信 |

---

## 五、优化候选（未执行，均需 A/B）

- **huge pages**（P1，连续第 5 日未 A/B）：`GLIBC_TUNABLES=glibc.malloc.hugetlb=1` 前置满足，须面板实例环境变量注入；判据 = 三轮 decode 中位提升 >3% 才保留，否则回滚。
- **RADV GTT 溢出**（P2）：`RADV_PERFTEST=nogttspill`，可与 huge pages 合并。
- **host 收窄**（P1，50+ 日未解）：`--host 0.0.0.0` → `127.0.0.1`。
- **MoE cache 缩容**（P1，新增两条独立证据）：`--cache-ram 16384` → 8192；依据 #32472 4736 MiB 优于 9152 MiB、RustingStrata 7500 MiB sweep 最优、rdna-boosts 8192 MiB + `-ncmoe 20` 57.1 t/s。**⚠️ 本机 `-ngl 999` 全 offload，fork 中 MoE cache 是否生效须先确认（见 A1）**。
- **MTP n-max 维持 2**（P1，不调整）：本机接受率 86.64% 高于社区；n=3 无本机实证且社区有反面证据。
- **模型 C 加载**（P2）：清单 `v2-ple16` 不存在；候选 `imatrix-v2.gguf`（88G）+ `MTP-ROCmFP4-FAST.gguf`（2.3G），切换须在面板改 `-m/-md`，先查 VRAM 余量。

---

## 六、风险与验证

- **A0 host 收窄 50+ 日未解**：`--host 0.0.0.0` 暴露全部网卡，虽带 API Key 仍非零信任网络风险。改 `127.0.0.1` 不影响 18090 回环代理。
- **A1 MoE cache 生效条件未确认**：本机 `-ngl 999` 全 offload，社区缓存收益依赖部分专家留主机内存；直接加 `--cache-ram` 可能无效。须先确认 fork 是否启用 `--moe-cache-mib` engine 再 A/B。
- **A2 prefill 基线缺失**：连续多日短样本不可比（社区 1086–1300 t/s vs 本机未知）。后续用固定 4K prompt 做一次 `llama-bench -p 4096 -n 0` 补基线。
- **h3 假 key 风险延续**：config `llm.api_key="llamacpp"`，docproxy 挂时应用侧报 401 而非 502，排查先查 `curl http://127.0.0.1:18090/health`。
- **MTP 状态字段不稳定**：`/slots` 字段反复出现/消失，任何自动化脚本不得依赖单一字段，必须 `ps` + `/metrics` 交叉验证。
- **rdna-boosts 不进入本机执行清单**：HIP/ROCm 专用（`-DGGML_HIP=ON`），本机 Vulkan RADV + Mesa 26.0.8 hold + 私有 fork 三处不兼容。

---

许可：CC0-1.0，公共领域贡献，无任何限制。
