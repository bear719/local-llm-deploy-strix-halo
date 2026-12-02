# 本机大模型运行快照 · 2026-12-01

> 来源：本机每日自动探测（免登录 HTTP API + `ps` / `rocm-smi` / `vulkaninfo` / `llama-bench`），探测窗口 05:00–05:06 CST。
> 外部数字标注一手（P0/P1）或二手聚合（P2）；凡本机未复现者一律标注「他人实测，待本机验证」。
> 本篇只保留对部署有复用价值的结论；逐日待办与一次性抓取明细已删。

---

## 一、本轮闭合：prefill 基线 A2

长期「无有效 prefill 基线」状态结束。用独立 `llama-bench`（非 HTTP 短样本）在 35B-A3B Q5_K_P 上实测：

```bash
cd $HOME/llama-qwen4exp-rocmfpx
./build-vk4/bin/llama-bench -m $HOME/models/Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf \
  -p 4096 -n 0 -r 3 -ngl 99 -ctk q8_0 -ctv q8_0 -b 4096 -ub 1024 -fa on
```

| 次 | pp4096 t/s |
|---|---:|
| 主测 | **1463.91 ± 22.39** |
| 独立复测 | **1438.09 ± 13.39** |
| 中位 | ≈1451 |

- `-fa off` 与 `-ub 2048` 在与常驻 llama-server 共存时均报 `failed to create context`，**不构成有效 A/B**。结论：保持 `-fa on / -ub 1024`，不直接照抄社区 `ub=2048`。
- `prompt_n=4~57` 的 HTTP 短样本 prefill 不可比，一律不引用；长上下文 16K/32K 仍需先暂停常驻实例再补测。

---

## 二、decode 本轮实测：不 declare 回归

| 轮次 | decode t/s | 口径 |
|---|---:|---|
| 1 / 2 / 3 | 70.38 / 67.37 / 72.43 | `n_predict=64`、`temperature=0`、`ignore_eos=true` 强制 64 token |
| 中位 | **70.38** | GPU 空闲 60°C / 2% |

低于 11-30 的 84.20，但**进程未重启、配置零变更**，归为短样本抖动，列入观察而非回归。对照：不加 `ignore_eos` 的三轮因提前 EOS（44/60/44 token）得 75.50/64.21/75.94，不与固定 64 轮混算。

累计 MTP 接受率 **85.63%**（48,054 / 56,112），与昨 85.62% 基本持平；维持 `--spec-type draft-mtp --spec-draft-n-max 2`。

---

## 三、上游与 PR：P0 一手核验

上游最新 `b12868`（12-01 03:39 CST），本机 `b10824`，落后 **≈2044 build**。

| 编号 | 状态 | 内容 | 本机相关性 |
|---|---|---|---|
| #32224 | merged 11-28 | HIP few-row MMQ WMMA（RDNA3.5），gfx1151 `ub=8` 70.2→92.7 t/s（+32%） | **HIP/ROCm 专用**，本机 Vulkan RADV 不适用；fork 未落地，勿因标题 cherry-pick |
| #27638 | closed 12-01 | Vulkan/ANV FA 回退 SCALAR 致 pp O(N²) + device lost | Intel Xe2 缺 16×16×16 coopmat 触发；本机 `KHR_coopmat=1`，无直接影响；修复为 #29357 |
| #29357 | merged 11-12 | Intel FA prefill shader（m8n8k16 / m16n8k16） | Intel XE1/XE2/XE3 限定，本机无移植必要 |
| #32309 | open 12-01 | SWA 共享 KV cells 多序列复用 | 本机 `-np 1`，低相关 |
| #25655 | merged 07-14 | server `--cors-*`；`--agent` 时自动限 localhost | 本机 fork **已含**（`6e52db5b7`） |

**落地判定方法**（沿用）：`git log --oneline --all --grep='<PR号>' -i`。禁止 `git merge-base --is-ancestor <PR号> HEAD`（PR 号非 git 对象）。本轮核实 #32224/#29357/#32309/#33197/#33318/#32867/#33267 全部未落地；#27950 修复已随 `a515d6093` 落地。

gufo-org/gufo 11-30 五连提交方向为 eval HTTP 栈（hyper+rustls）+ 调度/Base64 解码微优化，无 VRAM/解码内核变更；kyuz0/amd-strix-halo-toolboxes 无新提交。两个 MTP-Heads-GGUF 仓库仍 404，不再重试。

---

## 四、A1 改判：MoE 缓存参数当前不适用

`llama-server --help` 中确实存在 `--moe-cache-mib`，但语义为「GPU cache for MoE experts kept in CPU」，**只对 `-cmoe` / `-ncmoe` 留在主机内存的专家层有意义**。本机 `-ngl 999` 全 offload、无 `-cmoe/-ncmoe` → 参数无对象。从「待 A/B」改为「不加参数」。

---

## 五、社区一手（P1）与二手视野（P2）

- **P1 一手**：11-30 新帖 *Making the Most of Small Context Windows in Local LLMs*（已读原文）给出四条工程实践——系统提示词短且跨请求稳定、大 tool 结果只送摘要并保留在内存按需查询、重复 tool call 视为未发生并压缩首次结果、检测到循环即停止。与本机 `docproxy` 的 `disclosure` 模式同思路；当前运行 `passthrough`，未变更。
- **P2 二手**（均【他人实测，待本机验证】，跨平台仅取参数区间）：
  - 35B-A3B Q4_K / 780M Vulkan：prefill 358.7、decode 21.4→29.8 t/s（MTP +37–39%）；n=2 约 80% 接受；`ub 128→512` prefill 201→357@64K。支持维持 n=2 与 ubatch A/B 方向。
  - RTX 3090 60K：MTP n=2 + ngram 141–177 t/s，ngram 单独 96.1 < 不开投机 100.1 → 与 JSON escaping 证据合并，本机不启用 ngram-mod。
  - Flash-Next Mac 48GB + Q2_0 66.4GB：decode 31.4/34.1 t/s，前缀缓存命中提速 6.4×/5.3×；最终 `-b 4096 -ub 1024` + KV q8_0。
  - H3 4 步 LoRA：CFG 0.8–1.5 / euler / simple / denoise 1.0，LoRA 强度勿叠超 1.2；本机 `cfg=1.0` 正落该区间。FlashGen `base_schedule=[1.0,0.7,0.4,0.15,0.0]` 属 NVIDIA/Ascend 栈，sd.cpp Vulkan 不可直接套。

---

## 六、出片侧（minimax-h3）专项

配置文件 mtime 仍为 11-19，本轮**零漂移**。B0/B1/B3–B7/B9–B11 全绿；两项延续待修：

| 项 | 现状 | 判定 |
|---|---|---|
| B2 steps / 画布 | `steps=12`、800×448 横屏 | 低于社区质量档 20–30、偏离竖屏共识；`cfg_scale=1.0` 对蒸馏模型**正确，勿改** |
| B8 ComfyUI URL | 指向 `127.0.0.1:8188`，端口无监听 | 仅产生 Connection refused 噪音，sd.cpp 路径不使用该字段 |

本机合规预算仍为 `576×1024 / 90 帧 / 3.75s`；Mesa 6 包 `apt-mark hold @26.0.8` 保持（26.2.5 曾致 Vulkan 完全失效）。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
