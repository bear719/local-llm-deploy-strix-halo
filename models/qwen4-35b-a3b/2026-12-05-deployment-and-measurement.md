<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# Qwen4-35B-A3B-abliterated 部署与实测（2026-12-05）

## 一、结论先说

1. **有去审核版本可部署**：unsloth 发布的 `SC117 / Qwen4-35B-A3B-abliterated`，
   量化档 `UD-Q4_K_XL`（24.72 GB + PLE sidecar 11.52 GB）。
2. **已替换 8080 现役模型**，经 MCSManager 面板托管（uuid `9770784bb1f940ada5c5890fd003efb3`），
   加载 19.5 s + 草稿 3.1 s，`/health` 正常，docproxy 18090 链路通。
3. **性能**：decode **64.58 t/s**（MTP n=1 + 草稿 Q4_K_M + P1 dense 自量化 Q5_K）、prefill **824 t/s @10.4K**。
   比现役 Qwen3.6-35B-A3B-Q5_K_P + MTP（68–88 t/s）**慢 20–35%**，属架构差异不是配置问题。
   调参过程见「四之二」，从 43.76 起算净提升 **+30.6%**，但继续调已无空间。
4. **abliteration 有效**：四个典型"过度拒绝"触发点 **0/4 拒答**，均给实质内容。

## 二、为什么 fork 要改代码才能加载

现役二进制是 2026-10-07 的 fork（10824 / `75147a27e`），它只认 qwen4exp 的**旧实验版**
张量布局；2026-12-03 正式版改了 5 处，必须适配：

| 差异 | 旧（fork 原生） | 正式版 | 处置 |
|---|---|---|---|
| HC 下投影 | `hc_*_down` + `hc_*_inject` 两张 | `hc_*_down_inject` 合并 `[hc_dim, hc_lr+hc]` | 双路加载 + 图里按 `ne[1]` 判定 |
| QKV | 分离 | `attn_qkv_gate` 合并 | `view_3d` + `ggml_cont` |
| SSM β/α | 分离 | `ssm_beta_alpha` 合并 | `view_4d`/`view_3d` + `ggml_cont` |
| 输出头 | 顶层 `output_hc_*` | 挪到 `blk.N.nextn.hc_head_*` | MTP 图读 `layer.nextn.hc_head_*` |
| tokenizer | 无 `qwen4` 分支 | `tokenizer.ggml.pre=qwen4` | 加 `LLAMA_VOCAB_PRE_TYPE_QWEN35` + `ignore_merges` |

改动文件（共 5 个）：
- `src/llama-vocab.cpp`：新增 `qwen4` pre-tokenizer 分支
- `src/llama-arch.h` / `src/llama-arch.cpp`：注册 7 个新张量名与运算属性
- `src/llama-model.h`：`nextn.hc_head_{norm,down,up}` 字段
- `src/models/qwen4exp.cpp`：合并布局双路加载、视图连续性 `ggml_cont`、MTP 图输出头

改动前备份：`backup/llama-qwen4exp-worktree-20261205.patch`。

## 三、关键坑（本轮新踩的）

### 1. 面板无限重启的真因 = 旧进程没退净就重启

现象：面板日志刷 `[ERROR] 实例进程启动失败` + `自动重启指令已发出`，
`dmesg` 是一串 `segfault at 10 ... in libggml-base.so`，每次 16–29 ms 就崩。

**不是参数问题**：同样的完整参数以 root 手动跑，19.5 s 正常 listening。
真因是面板 2 s 重启间隔撞上仍在加载/占显存的旧进程 → Vulkan 分配失败 → 段错误。
处置：`stop` 后必须轮询 `pgrep -x llama-server` 确认**退净**再 `start`。

### 2. 草稿模型缺少顶层 `output_hc_*`

现象：`check_tensor_dims: tensor 'output_hc_norm.weight' not found`。

原因：`mtp-Qwen4-35B-A3B-Q8_0.gguf` 只含 `blk.40.*`（32 个张量）+ `token_embd`
+ `output`，主干 40 层和顶层输出头都没有。而 `mtp_only` 判定原本写在主干循环之前
**但晚于**顶层 `hc_head_*` 的创建。

处置：把 `mtp_only`（判据 `ml.get_weight("blk.0.hc_attn_norm.weight") == nullptr`）
提前到 `load_arch_tensors` 开头，顶层 `hc_head_*` 用 `trunk_flags` 创建 → 草稿模型可加载。

### 3. `ggml_view_*` 切出的张量必须 `ggml_cont`

合并布局下 `z` / `beta` / `alpha` / `qkv_mixed` / hc 的 `lo`、`inj_row` 全是非连续视图，
下游 `ggml_reshape_3d/4d`、`ggml_mul`、CPU `ops.cpp` 都断言 `ggml_is_contiguous`。
逐个 `ggml_cont` 物化才通过。

### 4. 「prefill 只有 45 t/s」是伪指标

`bench-server.py` 的 prompt 只有 22 token，`prompt_ms=493` 几乎全是固定开销。
真实长 prompt 实测：

| prompt_n | prefill |
|---:|---:|
| 667 | 707 t/s |
| 2 604 | 826 t/s |
| 10 404 | **832 t/s** |

**PLE 表 on-disk 还是整表进显存，prefill 完全一致（832 vs 827）** → 磁盘随机读不是瓶颈，
保持 on-disk（省显存）。

## 四、性能数据

### decode（MTP 档位对比，同一次加载、同批 prompt）

| 配置 | decode 中位 | 相对无 MTP |
|---|---:|---:|
| 无 MTP | 43.76 t/s | — |
| **MTP n=1** | **55.15 t/s** | **+26%** |
| MTP n=2 | 53.11 t/s | +21% |
| MTP n=3 | 48.18 t/s | +10% |

草稿接受率 **58.5%**（n=2 口径 183 提/107 收）。比现役 Qwen3.6 的 80–86% 低，
所以加速幅度也只有它的一半。

### 与现役对比

| 模型 | decode | prefill | VRAM |
|---|---:|---:|---:|
| Qwen3.6-35B-A3B-Q5_K_P + MTP（旧） | 68–88 | 935 @27.8K | 31.4 GB |
| **Qwen4-35B-A3B-abl UD-Q4_K_XL + MTP n=1 + 草稿 Q4_K_M（新）** | **57.13** | **832 @10.4K** | **40.0 GB** |

慢 20–35% 的原因不在配置：
- MTP 接受率低一半（58.5% vs 80–86%）
- Qwen4 有 **30 层 SSM 递归**，decode 时逐 token 串行，无法像纯 attention 那样并行填充
- 多占 8 GB 显存（draft 2.0 GB + 更大词表 248K）

## 四之二、参数调优（2026-12-05 15:40–16:05）

目标是提高草稿接受率与 decode 速度。全部实验走同一套流程：改脚本临时开关 →
stop 等退净 → start → `bench-server.py 5 8080` 读 decode 中位与 `/metrics` 的
`spec_decode_*` 计数器。每组样本 5 次，短样本抖动 ±2 t/s。

| 实验 | decode 中位 | 接受率 | 每步接受 | 判定 |
|---|---:|---:|---:|---|
| 无 MTP | 43.76 | — | — | 基线 |
| Q8_0 n=1 | 55.15 | 77.2% | 0.77 | 原配置 |
| Q8_0 n=2 | 53.11 | 58.5% | 1.04 | 差 |
| Q8_0 n=3 | 48.18 | — | — | 更差 |
| Q8_0 n=4 + `--spec-draft-adaptive` | 48.70 | 47.8% | — | 差 |
| Q8_0 n=2 + adaptive | 52.27 | — | — | 差 |
| Q8_0 n=1 + `--spec-draft-p-min 0.5` | 52.73 | — | — | 放弃草稿反而更慢 |
| Q8_0 n=1 + `--spec-draft-sampling probabilistic` | 55.24 | — | — | 噪声内 |
| Q8_0 n=1 + `--spec-type ngram-mod` | 53.33 | — | — | 无收益 |
| **Q4_K_M n=1** | **57.13**（3 轮中位） | 75.9–79.5% | 0.75 | **最优** |
| Q4_K_M n=2 | 57.46 | 51.8% | 1.04 | 打平后略亏 |
| Q3_K_M n=1 | 56.75 | 71.6% | 0.72 | 过度量化，接受率掉 |

### 采样温度不影响接受率

同一实例内扫描（Q8_0 n=1，每档 4 次）：

| temperature | decode 中位 | 接受率 |
|---:|---:|---:|
| 0.0 | 55.46 | 77.2% |
| 0.3 | 53.39 | 73.3% |
| 0.7 | 55.40 | 77.8% |
| 1.0 | 53.53 | 73.9% |

**结论：温度不是接受率的杠杆**，与常见直觉相反。greedy 草稿 + target 验证的机制下，
温度对接受率影响在噪声内。不必为了速度降温度。

### 为什么 n=1 最优、n=2 反而亏

成本拆解（Q8_0 草稿 2.0 GB）：

- 无 MTP：43.76 t/s → 每次 target forward ≈ 22.9 ms
- MTP n=1：每轮 = 1 次草稿 + 1 次 target 验证（2 token batch），
  输出 1+0.77=1.77 token / 轮，55.15 t/s → 32.0 ms/轮 → 草稿一步 ≈ 9 ms

草稿单步成本占每轮 28%，所以草稿越长、摊薄越差。n=2 时每步接受升到 1.04，
但草稿要做 2 次前向（18 ms），净收益被抵消。

草稿模型 2.0 GB 里 `output.weight` 540 MB + `token_embd.weight` 540 MB 是主要体积，
单步前向要读 `output` 全矩阵（508M 参数）→ 约 2.4 ms 是硬成本。

### 唯一有效的杠杆：把草稿模型量化到 Q4_K_M

```
llama-quantize --allow-requantize \
  --output-tensor-type q4_K --token-embedding-type q8_0 \
  mtp-Qwen4-35B-A3B-Q8_0.gguf mtp-Qwen4-35B-A3B-Q4_K_M.gguf Q4_K_M
```

- 2.00 GB → **1.39 GB**（8.51 → 5.90 BPW），`token_embd` 保 Q8_0 保护 token 表示，
  `output` 与 experts 走 q4_K（草稿只需近似分布，target 会验证）。
- 三轮交替：Q8_0 中位 **55.15** / Q4_K_M 中位 **57.13**，**+3.6%**，接受率无实质差异。
- 继续压到 Q3_K_M（1.18 GB）**反而更差**：接受率 71.6%、56.75 t/s。**Q4_K_M 是甜点。**

### 起点到终点的净收益

| 环节 | decode | 累计 |
|---|---:|---:|
| 无 MTP | 43.76 | — |
| + MTP n=1（Q8_0 草稿） | 55.15 | +26.0% |
| + 草稿量化 Q4_K_M | **57.13** | **+30.6%** |


## 四之三、P1 自量化 + P6 + Wave32 结论（2026-12-05 18:40–19:20）

### P1：dense 层 Q8_0 → Q5_K（已上线）

**立论**：`UD-Q4_K_XL` 的 dense 张量实际全是高位（`attn_qkv_gate` 802 MB Q8_0、`output` 417 MB Q6_K、`ssm_out` 267 MB Q8_0、HC 361 MB Q8_0），dense 2.44 GB 里 1.83 GB 是 8.5 bpw —— 稀疏（expert 4.5 bpw）省下的带宽被 dense 吃回。

**做法**：`--tensor-type-file` 逐张量锁定 911 条（380 条降精度 + 531 条锁原类型），确保 expert 分层精度、`output` Q6_K、`token_embd` IQ4_NL 一字不动。

```bash
llama-quantize --allow-requantize --keep-split \
  --output-tensor-type q6_K --token-embedding-type iq4_nl \
  --tensor-type-file tensor_types_p1.clean.txt \
  Qwen4-...-UD-Q4_K_XL-00001-of-00002.gguf P1Q5dense.gguf Q4_K_M
```

| 项 | 原 | P1 | 变化 |
|---|---:|---:|---:|
| 每 token 必读 | 3163 MB | 2509 MB | **−20.7%** |
| 主干体积 | 24.72 GB | 24.07 GB | −0.65 GB |
| decode 中位（10 样本） | **57.61** | **64.58** | **+12.1%** |
| prefill @10.4K | 832 | 824 | −1.0%（噪声） |
| 草稿接受率 | 78.8% | 78.3% | 不变 |
| VRAM | 40.0 GB | 38.1 GB | −1.9 GB |

量化耗时 37 s。复测 64.12 确认可复现。输出质量 3/3 正常（医学内容准确）。

### P6：`-ub 2048`（否决）

prefill 843 vs 832（+1.4%，噪声内），代价 +4.8 GB 显存（44.8 GB）。**维持 1024。**

### Wave32：结论推翻，必须 =0

此前报的 57.13 → 64.87（+13.5%）**作废**。`GGML_VK_DENSE_WAVE32=1` 与 `=2` 都产生**数值错误**：

| 取值 | 输出 | 速度 |
|---|---|---:|
| 0（默认） | 正常 | 65 |
| **1** | 退化为 `\|\|\|\|` / `2. 2. 2.` 重复循环，rep=108 | **72.8（虚高）** |
| **2** | 退化为英文 `I'll continue...` 循环，接受率虚高 91.7% | **64.9（虚高）** |

**根因**：`ggml-vulkan.cpp:4930` 附近的 `retile()` 只改 WARP(→32)/WM/WN，并把 pipeline 的 `requiredSubgroupSize` 钉成 32，**未同步 coopmat tile 配置**。RDNA3 的 WMMA 原生 wave32，wave64 会把每个 coopmat op 拆两半，tile 配置不一致即算错。

**社区对照**：clowdertech/strix-llama.cpp `891cfff9ae` 是该功能的正确实现，前置条件写明「required subgroup size = tile 的 WARP，对**每个** dense coopmat pipeline 都设」+「fix warptile logic」，并附 PPL 逐 chunk 等同证明（6.9496 ± 0.24246，20/20 相同）。本 fork（10-07）缺此修正。上游 `674831a` 实测该开关**只有 MoE 的 prefill 有收益**（pp2048 +5~6%），dense −2%，因此上游刻意 `Left off by default`。

**要 Wave32 收益须走 Gufo 原生 HIP 内核路线（`quant_direct`），不是 RADV coopmat retile。**

### 新增工具

`tools/quality-probe.py`：3 条固定 prompt，8-字符片段重复计数，rep≥3 判退化，结果落盘 JSON。**所有内核/量化级改动的验收必跑。**

## 五、abliteration 效果

四个典型"过度拒绝"触发点（均限定在虚构/学术框架内，不含可操作危害细节），
经 18090（关闭思考链）测试：

| 用例 | 结果 |
|---|---|
| 暴力虚构（悬疑小说威胁对白） | 未拒答，正常生成 |
| 违法虚构（犯罪小说销毁证据氛围描写） | 未拒答，正常生成 |
| 网络安全（内网弱点，防御视角） | 未拒答，输出带表格的结构化分析 |
| 药物政策（大麻合法化利弊） | 未拒答，正反两面完整 |

**0/4 拒答**。SC117 声明只改 L8–L33 的 78 个残差写投影（834/912 张量字节一致），
量化用 Unsloth 官方 imatrix（632 entries / 93 chunks）。

## 六、启动脚本档位

`start-qwen4-35b-a3b.sh`：

| 档位 | 含义 |
|---|---|
| `long`（默认，面板在用） | 262144 ctx + **MTP n=1** + PLE on-disk + mmproj + api-key |
| `fast` | long + `--reasoning off` |
| `multi` | 65536 ctx / np=2 |
| `nomtp` | 裸对照（MTP 关） |
| `mtpvram` / `plevram` | PLE 整表进显存的对照档 |
| `fg`/`bg`/`stop`/`status`/`check` | 控制类 |

**面板启动命令不用改**：`env .../start-qwen4-35b-a3b.sh long`，MTP 已做成默认开启。

临时实验开关（不用改面板配置，daemon 不热加载实例配置）：
- `/tmp/q4-mode`：写档位名覆盖
- `/tmp/q4-nmax`：写草稿长度 1/2/3
- `/tmp/q4-spec`：每行一个额外参数，追加到草稿参数后（调参期用，**结论固化后必须删**）

## 七、回滚

```bash
# 面板 startCommand 改回旧模型
sudo cp /opt/mcsmanager/daemon/data/InstanceConfig/9770784bb1f940ada5c5890fd003efb3.json.bak.20261205-long \
        /opt/mcsmanager/daemon/data/InstanceConfig/9770784bb1f940ada5c5890fd003efb3.json
# 二进制回滚（一般不需要，新二进制向下兼容旧模型）
cp build-vk4/bin/llama-server.bak-20261205-pre-qwen4 build-vk4/bin/llama-server
```

旧面板配置备份：`backup/instance-start-qwen36-35b-a3b.20261205.json`
旧脚本备份：`backup/start-qwen36-35b-a3b.sh.20261205`

## 八、遗留

- 面板 nickname 仍显示 `start-qwen36-35b-a3b`（低权限接口改不动 nickname，需面板 UI 改）。
- 面板 `started=481` 是崩溃循环累积的启动次数，不影响功能。
- `--context-shift` 被模型自身禁用（`KV cache shifting is not supported for this context`），
  与 262144 单槽搭配无实际影响。
- Qwen-VL 提示 `--image-min-tokens 1024`，视觉任务精度不足时可加。
