<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-06

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / `llama-server --help` / 源码 grep / 公开 issue）。二手数字均标注「他人实测，待本机验证」。

---

## 一、★ 主力模型切换（部署基线整体重写）

`Qwen3.6-35B-A3B-Q5_K_P` → **`Qwen4-35B-A3B-abliterated-P1Q5dense`**。

| 项 | 值 |
|---|---|
| 量化档 | `Q4_K - Medium`，**33.14 GiB / 35.57 GB**（两分片 23 G + 11 G） |
| 参数量 | `n_params = 56,376,690,560`（**56.38B** = 35B 主干 + ~20B PLE/n-gram + ~2B MTP） |
| 上下文 | `n_ctx = n_ctx_train = 1048576`（**1M 原生满配**），`total_slots = 1` |
| 权重来源 | `[UNVERIFIED]` 公开搜索未命中；命名与重打包来源未确认，不据此调整量化档结论 |
| 进程 | PID 115178，07:09:35 启动，build 仍 `b10824-75147a27e` |

## 二、运行参数与 MTP

- 投机解码深度由 2 降至 **1**：`--spec-draft-n-max 1`，`--spec-type draft-mtp`。
- 新增 `--ngram-cache 256 --ngram-io-threads 64`。
- 关键参数：`-ngl 999 -c 1048576 -np 1 -b 4096 -ub 1024 -ctk/-ctv q8_0 --cache-ram 4096 --ctx-checkpoints 4`。
- `/metrics`：draft 3293 / accepted 2793 = **84.82%**（新进程累计 7 分钟，与昨日 87.94% 口径不同）。
- `/props.speculative.types=none` 依旧不可信，四源交叉判据不变。
- 采样默认值：temp 1.0 / top_k 20 / top_p 0.95 / **min_p 0.05**；slot temp 0.2 / max_tokens 8192 / `chat_format=peg-native` / `reasoning_format=deepseek`，**思考链仍开启**。

## 三、性能

- decode 中位 **62.35 t/s**（62.44 / 62.35 / 61.69，`max_tokens=64`）；GPU 81 °C / 65% / 98.879 W。与昨 79.20 **不可比**（模型更换），不判回归；新模型基线记为 62.35。
- 短 prompt prefill 109–110 t/s 不可比；4096-token `llama-bench` **超时未闭合**，标待补测。
- 旧的 4K prefill 1463.91 t/s 属 Qwen3.6，**已失效**；新模型 4096/16K/32K 全缺，A2 升级为 P0。

## 四、★ 本机 `--help` 一手核验（可复用）

| 参数 | 语义 |
|---|---|
| `--ngram-cache MiB` | 启用 `--ngram-on-disk` 时，最近读取 n-gram 行的内存缓存 |
| `--ngram-io-threads` | 默认即 **64**，本机未改变默认值 |
| `--spec-draft-adaptive` | 按实测接受率动态决定 draft 长度，默认 false |
| `--spec-draft-p-min` | 默认 **0.00**，drafter 不早停为最优态 |

## 五、思考链字段错位（运维约束）

Qwen4 默认把正文写入 `reasoning_content`，`content` 为空。关闭需顶层 `reasoning_effort: off` 或启动参数 `--reasoning off`；单传 `chat_template_kwargs.reasoning_effort` 在他人实测触发 500（待本机复验，12-07 已复验为 500）。本机代理仅注入 `enable_thinking=false`，本日尚未验证是否足够。

## 六、上游与 fork 判据

- b12995 → **b13023**（+28），本机落后约 **2199 build**。
- #33626 为 Qwen4 上游首发（随 b12969）但本机 fork `git log --grep='#33626'` 零命中。
- **禁止整包升级**：v1.1.0/v1.1.1 有 `llama_batch` → `llama_batch_ext` 破坏性 API 变更，且私有 ROCmFP4 type101 会丢失。
- kyuz0 `0240e0b847` Radiance gfx1151 + Qwen4（ROCm 10.1 + IQ8R-RTN + 1,048,320 输入 + spec7 + 58.2 GB `.rad`，**不接受 GGUF**）；gufo `e1356c2791` qwen4exp BF16 PLE 优化 —— 均为 ROCm/HIP 路线，本机 Vulkan 不适用。

## 七、回滚资产（保留，禁删）

Qwen3.6-35B Q5_K_P、Qwen4 UD-Q4_K_XL 两分片、三个 MTP 头（Q3_K_M / Q4_K_M / Q8_0）、`mmproj-BF16.gguf`。

## 八、配置漂移

`steps=12` + `800×448` 横屏（社区共识 20–30 步 / 576×1024 竖屏），母版 `1920×1080` 横屏，与竖屏短剧约定不符。`cfg_scale=1.0` 对蒸馏模型正确，勿改。`--host 0.0.0.0` 延续 **58+ 日**。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
