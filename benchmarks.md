# Qwen4 P1Q5dense 基本测试结果

所有数字均为本机实测（Strix Halo / gfx1151 / Vulkan RADV / Mesa 26.0.8 / build `b10824-75147a27e`），除非标注「他人实测」。原始记录：`2026-12-05-Qwen4-35B-A3B-abliterated部署与实测.md`、项目 `MEMORY.md`（2026-12-05 定案）、`/tmp/quality-ctx1m.json`。

## 一、测试口径

| 项 | 口径 |
|---|---|
| decode | `tools/bench-server.py`，5 次中位；P1 A/B 为 10 样本中位、交替跑；`max_tokens=256`、temp 0.7 |
| prefill | 只引用 ≥2K token 的独立测量；22 token 短样本的 `prompt_per_second` 一律作废 |
| MTP 接受率 | `/metrics` 的 draft / accepted 计数器增量，四源交叉（`ps`、`/slots`、`/metrics`、`/props` 不可信） |
| 质量 | `tools/quality-probe.py`：3 条固定 prompt、8 字符片段重复计数、`rep>=3` 判退化 |
| 干扰控制 | 测速前 `pgrep -c sd-cli` 必须为 0；预热丢弃，配置零变更才做跨日比较 |

## 二、MTP 档位扫描（Q8_0 草稿，同一次加载）

| 配置 | decode 中位 | 相对无 MTP | 接受率 |
|---|---:|---:|---:|
| 无 MTP | 43.76 t/s | — | — |
| n=1 | **55.15 t/s** | +26.0% | 77.2% |
| n=2 | 53.11 | +21.4% | 58.5% |
| n=3 | 48.18 | +10.1% | — |
| n=4 + adaptive | 48.70 | — | 47.8% |

结论：**n=1 最优**。n=2 每步接受升到 1.04，但草稿两次前向约 18 ms，抵消收益。

## 三、草稿量化（n=1）

| 草稿精度 | 体积 | decode 中位 | 接受率 | 判定 |
|---|---:|---:|---:|---|
| Q8_0 | 2.00 GB | 55.15 t/s | 77.2% | 基线 |
| **Q4_K_M** | **1.39 GB** | **57.13 t/s** | 75.9–79.5% | **最优，+3.6%** |
| Q3_K_M | 1.18 GB | 56.75 | 71.6% | 过度量化，接受率掉 |

命令：`llama-quantize --allow-requantize --output-tensor-type q4_K --token-embedding-type q8_0 mtp-...Q8_0.gguf mtp-...Q4_K_M.gguf Q4_K_M`。`token_embd` 保 Q8_0 保护 token 表示；`output` 与 experts 走 q4_K，由 target 验证兜底。

起点到终点：无 MTP 43.76 → MTP n=1 55.15（+26.0%）→ 草稿 Q4_K_M 57.13（**+30.6%**）。

其他被否决的投机旋钮：`--spec-draft-adaptive`、`--spec-draft-p-min 0.5`、`--spec-draft-sampling probabilistic`、`--spec-type ngram-mod` 叠加，全部未超过 Q4_K_M n=1。

## 四、P1 自量化 A/B（10 样本中位）

| 项 | UD-Q4_K_XL | P1Q5dense | 变化 |
|---|---:|---:|---:|
| 每 token 必读 | 3163 MB | 2509 MB | **−20.7%** |
| 主干体积 | 24.72 GB | 24.07 GB | −0.65 GB |
| decode 中位 | 57.61 t/s | **64.58 t/s** | **+12.1%** |
| decode 复测 | — | 64.12 | 可复现 |
| prefill @10.4K | 832 t/s | 824 t/s | −1.0%（噪声） |
| 草稿接受率 | 78.8% | 78.3% | 不变 |
| VRAM | 40.0 GB | 38.1 GB | −1.9 GB |
| 输出质量 | 3/3 正常 | 3/3 正常 | 无退化 |

**归因**：Qwen3.6 → Qwen4 的速差不是「SSM 串行」（两者同为 10 full attn + 30 SSM），而是每 token 必读 2.413 → 3.106 GB（1.29×），其中 dense 1.598 → 2.437 GB；`UD-Q4_K_XL` 的 dense 实际为 Q8_0/Q6_K（1.83/2.44 GB），稀疏省的带宽被 dense 吃回。P1 把 dense 降为 Q5_K 后每 token 少读约 654 MB，实测 76 vs 57.13（1.33×）与带宽比闭合。

## 五、prefill

| prompt_n | prefill |
|---:|---:|
| 667 | 707 t/s |
| 2604 | 826 t/s |
| 10404 | **832 t/s**（P1 为 824） |

PLE 表 on-disk vs 整表进显存：**832 vs 827 t/s @10.4K**，无差异 → 磁盘随机读不是瓶颈，保持 on-disk 省 10.73 GiB 显存。短 prompt 22 token 读出 45 t/s 是固定开销伪值，已作废。

## 六、接受率边界

| 维度 | 结果 |
|---|---|
| 任务类型 | JSON 95.7% / 代码 80.9% / 列举 79.6% / 医学 74.0% / 创作 59.7%，跨度 36 pp |
| 采样参数 | temp / top_p / top_k 全在 ±3 pp，不是杠杆 |
| 机制上限 | 每轮 27.9 ms，`a=1` 上限 71.7 t/s；草稿单步仅占 18% |
| 敏感度 | `a` 每 +10 pp ≈ speed +5.6%；从 78.3% 打满也仅 +9.8% |

**结论**：MTP 调参已近天花板，剩余收益在引擎内核，不在采样或投机深度。草稿是贪心 top-1，接受判定 = token 相等（`speculative.cpp:1804/1864`）。

## 七、上下文与质量

| 场景 | 结果 |
|---|---|
| 262K（P1 A/B 当时配置） | decode 64.58 t/s，VRAM 38.1 GB |
| 1M（12-06 07:16 现役） | VRAM **49.90 GiB / 96 GiB**；`--cache-ram 4096`、`--ctx-checkpoints 4` |
| 1M 质量探针（07:12） | 3/3 正常，`rep=1`，短样本 `tg` 61.3 / 62.0 / 62.6 t/s（**非可比基线**） |
| `GGML_VK_DENSE_WAVE32=1/2` | 输出重复循环、速度虚高 72.8/64.9、接受率虚高 91.7% → **作废，必须 =0** |

1M 档尚未做与 P1 A/B 同条件的 decode/prefill 对照；`61–63 t/s` 来自 220 token 上限的短输出探针，不可与 256 token × 10 样本中位数直接比较。

## 八、与现役 Qwen3.6-35B-A3B 的对比（仅供定位，非同条件 A/B）

| 模型 | decode | prefill | VRAM |
|---|---:|---:|---:|
| Qwen3.6-35B-A3B-Q5_K_P + MTP n=2 | 68–88 t/s | 1463.91 t/s @4096（12-01 llama-bench） | 31.4 GB（早期快照口径） |
| Qwen4 P1Q5dense + MTP n=1 + 草稿 Q4_K_M | 64.58 t/s | 824 t/s @10.4K | 38.1 GB（262K）/ 49.90 GiB（1M） |

两者上下文长度、草稿策略、权重结构均不同，禁止直接相减得出「变慢 X%」。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
