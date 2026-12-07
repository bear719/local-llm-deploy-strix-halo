# P1Q5dense 自量化审核报告（2026-12-05，复核 2026-12-06）

> **2026-12-08 订正**：本报告记录的「12-06 默认上下文改为 1048576」只是**当日早间状态**；12-06 晚已改为 **524288（现役）**，`--cache-ram` 8192、`--ctx-checkpoints` 1、`--fit off`。因此本文关于「1M 档无 A/B」的风险边界**同样适用于现役 512K 档**；KV 尺寸已由 10880 B/token 订正为 **4080 B/token**（indexer KV 另 10880 MiB）。详见 `deployment.md` 第四节。

## 一、审核结论

**有条件通过（PASS WITH CAVEATS）。** 四项核心主张均有本地证据支撑：

1. 产物存在且体积匹配：主干 24.72 → 24.07 GB，分片结构与 sidecar 未被破坏。
2. 带宽下降可解释：每 token 必读 3163 → 2509 MB（−20.7%），源于 dense 13 类张量降精度。
3. 速度提升可复现：decode 57.61 → 64.58 t/s（+12.1%，10 样本中位），复测 64.12。
4. 质量验收通过：A/B 期间 3/3 输出正常；12-06 07:12 在 1M 档再次探针，3/3 `rep=1`、无退化循环。

附带条件：

- A/B 在 **262144** 上下文完成；12-06 脚本已把默认上下文改为 **1048576**，1M 档尚无同条件 A/B，不能用 262K 的 +12.1% 直接声明 1M 收益。
- 接受率 78.3% 已接近机制上限（详见第五节），MTP 调参不再是有效杠杆。
- 去审核效果仅由 4 个合成触发点验证，**不构成安全评估**。

## 二、审核对象定义

P1Q5dense **不是**「全模型 Q5_K」。它是以 `UD-Q4_K_XL` 为输入、用 `--tensor-type-file` 逐张量重写的变体：

| 层/张量 | 处理 | 依据 |
|---|---|---|
| `attn_qkv_gate`、`ssm_out`、`attn_q`、`attn_output`、`attn_k`、`attn_v` | Q8_0 → **Q5_K** | `tensor_types_p1.clean.txt`，项目 `MEMORY.md` 12-05 P1 定案 |
| `hc_attn_up/down_inject`、`hc_ffn_up/down_inject`（4 类） | → **Q5_K** | 同上 |
| `ffn_up/gate/down_shexp`（3 类） | → **Q5_K** | 同上 |
| 专家分层精度 | 保持原设计（规则文件共 911 条，其中 380 条降精度、531 条锁原类型） | `2026-12-05-Qwen4-35B-A3B-abliterated部署与实测.md` §四之三 |
| `output.weight` | **Q6_K**，未改 | 量化命令 `--output-tensor-type q6_K` |
| `token_embd.weight` | **IQ4_NL**，未改 | 量化命令 `--token-embedding-type iq4_nl` |

规则文件核验：`$HOME/models/qwen4-35b-a3b-abliterated/tensor_types_p1.clean.txt` 共 **911 行**、类型分布 `q5_K=445 / f32=335 / q4_K=48 / q8_0=32 / q6_K=25 / bf16=24 / iq4_nl=1 / f16=1`，**零 `#` 注释行**（注释会让 `parse_tensor_type` 报 `malformed tensor type '#'`）。

## 三、产物与现场核验

| 项 | 核验值 | 来源 |
|---|---|---|
| P1 分片 1 | `24,065,384,544 B` = 24.07 GB / 22.41 GiB | `stat -c %s` |
| P1 分片 2（PLE sidecar） | `11,520,258,240 B` = 11.52 GB / 10.73 GiB，与原权重第二分片**字节相同** | `stat -c %s` 对比 |
| 原 UD-Q4_K_XL 分片 1 | `24,719,106,144 B` = 24.72 GB / 23.02 GiB | `stat -c %s` |
| 主干体积差 | **653,721,600 B**（−0.654 GB / −0.609 GiB） | 上两行相减 |
| 量化耗时 | 37 s | 源文档 §四之三 |
| 现役进程 | `-m P1Q5dense-00001 ... -mp P1Q5dense-00002 -md mtp-...Q4_K_M --spec-type draft-mtp --spec-draft-n-max 1 -ngl 999 -c 1048576 -np 1 ... --alias Qwen4-35B-A3B-abliterated-P1Q5dense` | `/proc/<pid>/cmdline`，2026-12-06 07:16 |
| 当前显存 | `53,581,959,168 B` = **49.90 GiB / 96 GiB** | `rocm-smi --showmeminfo vram` |
| 实验开关残留 | `/tmp/q4-mode`、`/tmp/q4-model`、`/tmp/q4-wave32`、`/tmp/q4-nmax`、`/tmp/q4-spec`、`/tmp/prompt_buf_off` **均不存在** | 文件系统检查 |

**别名机制**：`start.sh` 按主干文件名派生 `--alias`；换回原权重自动切为 `...-UD-Q4_K_XL`。GGUF 内部 `general.name` 仍为 `Qwen4-35B-A3B`（未重写 24 GB 权重），客户端应只用 alias，不解析文件名。

## 四、速度审核

### 4.1 MTP 档位（同一加载、同批 prompt，5 次中位）

| 配置 | decode 中位 | 相对无 MTP |
|---|---:|---:|
| 无 MTP | 43.76 t/s | — |
| MTP n=1（Q8_0 草稿） | 55.15 | +26.0% |
| MTP n=2 | 53.11 | +21.4% |
| MTP n=3 | 48.18 | +10.1% |

n=1 最优；n=2 的每步接受升到 1.04，但草稿要做两次前向（约 18 ms），净收益被抵消。来源：源文档 §四、§四之二。

### 4.2 P1 A/B（10 样本中位，交替跑）

| 项 | UD-Q4_K_XL | P1Q5dense | 变化 |
|---|---:|---:|---:|
| 每 token 必读 | 3163 MB | 2509 MB | **−20.7%** |
| 主干体积 | 24.72 GB | 24.07 GB | −0.65 GB |
| decode 中位 | 57.61 t/s | **64.58 t/s** | **+12.1%** |
| decode 复测 | — | 64.12 | 可复现 |
| prefill @10.4K | 832 t/s | 824 t/s | −1.0%（噪声） |
| 草稿接受率 | 78.8% | 78.3% | 不变 |
| VRAM | 40.0 GB | 38.1 GB | −1.9 GB |

归因链闭合：dense 张量占每 token 读取的主要部分；`UD-Q4_K_XL` 的 dense 实际为 Q8_0/Q6_K（dense 1.83/2.44 GB），稀疏专家省下的带宽被 dense 吃回。把 dense 降到 Q5_K 后每 token 读取减少约 654 MB，decode 上升 12.1%。

**口径限制**：A/B 使用同一固定 prompt 集（`tools/bench-server.py`，`max_tokens=256`、temp 0.7、5 次中位），P1 环节为 10 样本交替；短 prompt 的 `prompt_per_second` 不可引用，prefill 只引用 ≥2K token 的独立测量。

## 五、接受率：已接近机制上限

| 观察 | 值 | 来源 |
|---|---:|---|
| 任务类型跨度 | JSON 95.7% / 代码 80.9% / 列举 79.6% / 医学 74.0% / 创作 59.7%（36 pp） | `tools/acc-by-type.py`，项目 `MEMORY.md` 12-05 定案 |
| 采样参数（temp/top_p/top_k） | 全部落在 ±3 pp | 同上，`tools/acc-by-sampling.py` |
| 每轮成本 | 27.9 ms；`a=1` 理论上限 **71.7 t/s** | 同上 |
| 草稿单步占比 | 仅 18% | 同上 |
| 提升敏感度 | `a` 每 +10 pp ≈ speed +5.6%；从 78.3% 打满也仅 +9.8% | 同上 |

结论：**首要变量是任务类型，不是温度或采样**。继续调 MTP 的边际收益 <10%；剩余空间在引擎内核，不在投机参数。草稿量化到 Q4_K_M 是唯一有效杠杆（55.15 → 57.13，+3.6%；Q3_K_M 反而降到 56.75）。

## 六、两处旧结论作废（审核重点）

### 6.1 「Qwen4 比 Qwen3.6 慢是 30 层 SSM 串行」——错误

两模型架构同源：`full_attention_interval=4` → 10 层 full attention + 30 层 SSM，逐项相同。真因是每 token 必读 **2.413 → 3.106 GB（1.29×）**：dense 1.598 → 2.437 GB（`attn_qkv_gate` 40 层 802 MB、HC +0.181、SSM +0.096），MoE 反而 0.815 → 0.668 GB。实测 76 vs 57.13 t/s（1.33×）与带宽比闭合。来源：项目 `MEMORY.md` 2026-12-05 定案。源文档 §四「SSM 逐 token 串行」表述已作废。

### 6.2 「`GGML_VK_DENSE_WAVE32=1` 提速 13.5%」——数值错误

`=1` 输出退化为 `||||` / `2. 2. 2.` 重复循环（rep=108），虚高 72.8 t/s、接受率虚高 91.7%；`=2` 退化为英文循环。根因：`ggml-vulkan.cpp` 的 `retile()` 只改 WARP/WM/WN 并钉 `requiredSubgroupSize=32`，未同步 coopmat tile 配置；本 fork 缺 clowdertech `891cfff9ae` 的修正。上游 `674831a` 实测仅 MoE prefill 有收益（pp2048 +5~6%），dense −2%，故默认关。来源：`tasks/lessons.md` L1/L2、项目 `MEMORY.md`。**必须保持 `GGML_VK_DENSE_WAVE32=0`。**

## 七、质量验收

| 场景 | 结果 | 来源 |
|---|---|---|
| P1 A/B 期间 | 3/3 正常，医学类固定 prompt 语义合理 | 源文档 §四之三 |
| 1M 档（12-06 07:12） | 3/3 正常，`rep=1`，`tg` 61.3–62.6 t/s（短输出样本，非基线） | `/tmp/quality-ctx1m.json` |
| 判据 | 8 字符片段重复计数，`rep >= 3` 或输出 <20 字符判退化 | `tools/quality-probe.py` |
| 附加红线 | 接受率 >85% 视为退化信号，先查数值错误而非 declare 优化 | `tasks/lessons.md` L1 |

## 八、风险与边界

1. **1M 档未做 A/B**：12-06 默认上下文从 262144 改为 1048576，配套把 `--cache-ram` 16384 → 4096 MiB、`--ctx-checkpoints` 16 → 4（避免 host GTT 被单条 10.63 GiB KV 挤爆）。速度收益未在 1M 下复测。
2. **短 prompt 伪指标**：22 token 的 pp 读数 45 t/s 是固定开销；所有 prefill 结论须 ≥2K token。
3. **去审核非安全评估**：4 个合成触发点 0/4 拒答仅说明模板化拒答被削弱；SC117 声明只改 L8–L33 的 78 个残差写投影（834/912 张量字节一致）。
4. **不可整包升级上游**：v1.1.0 破坏 `llama_batch`，本机 fork 依赖私有 ggml type 101；b12969 的 qwen4 支持未触及 Vulkan 与量化类型。
5. **仓库不含权重与规则全文**：本分支只发布经验与脱敏脚本，模型按各自发布页许可使用。

## 九、审核清单

| 检查项 | 判定 |
|---|---|
| 产物体积与分片结构 | PASS |
| 量化规则无 `#` 注释、关键张量锁定 | PASS |
| 速度提升可复现 | PASS（262K） |
| prefill 无实质回退 | PASS（−1.0%，噪声） |
| 输出质量无退化 | PASS（3/3 + 1M 复测 3/3） |
| 实验开关清理 | PASS |
| 凭据 / 隐私泄漏 | PASS（无明文 key、内网 IP、患者/科室数据） |
| 1M 档性能收益 | NOT VERIFIED |

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
