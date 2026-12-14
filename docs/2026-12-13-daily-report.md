<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-13

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / git / GitHub + HN / WebSearch + WebFetch 具体技术页）；二手数字标注「他人实测，待本机验证」；`[UNVERIFIED]` 不作决策依据。密钥读作 `$HOME/.llama-api-key`，命令中以 `<本机密钥文件>` 占位。

---

## 一、★ 两项增量

1. **★ 进程重启 + draft 头更换（今日最大状态变更）**：PID 3031757 → **3726455**（12-13 02:22:34 启动，探测时运行 2h38m），旧 PID 已消失；draft 头 `mtp-Qwen4-35B-A3B-Q4_K_M.gguf`（1.3G，12-05）→ **`mtp-b-em-iq4nl-outq4k.gguf`**（1.1G，mtime 12-13 00:24）；新增 `--path $HOME/llama-ui-zh`；MTP 计数清零重算 3,369/4,053 = **83.12%**（昨日累计 84.4%）。模型目录新增 4 个 draft 头候选（b/c/d/e，12-13 00:24–00:45）：b=IQ4_NL experts + Q4_K out（在线，1140 MB）、c=out Q6_K（1.2G）、d=Q8 out Q2_K expsq3k（1.1G）、e=IQ4_NL out Q4_K expsq40（1022M）；c/d/e 未经本机 bench，标 `[UNVERIFIED]`。当前 b 头与社区「MTP 头量化是最大增益来源」同向，但接受率未超昨日头，差异在样本量级内，**不判优劣**。来源：`ps` + `ls -lh` + `/metrics`。
2. **★ 昨日长上下文 decode 崩塌今日未复现**：同法探测（`/v1/completions`，`temperature=0`、`ignore_eos=true`、`max_tokens=32–48`）：8,000 字符（n_prompt=1,657）60.73 t/s、60,000 字符（4,314 token）67.38、200,000 字符（9,004 token）62.83、310,000 字符（3,004 token）61.71 t/s；prefill 594–861 t/s。**变量不唯一，禁止归因**：draft 头已换、进程已重启、prompt 文本分布不同；310k 字符仅得 3,004 token 说明重复文本被 tokenizer 高度压缩，输入长度与 token 数非线性。昨日 14,223 → 2.90 t/s 为**单次现象，尚未稳定复现**；受控 A/B（固定 prompt 集 + llama-bench 分级）仍是必要步骤，复现前不改生产配置。

## 二、配置与性能判据

| 项 | 实测 | 来源 |
|---|---|---|
| model_path / 别名 | `$HOME/models/qwen4-35b-a3b-abliterated/P1Q5dense-00001-of-00002.gguf` / Qwen4-35B-A3B-abliterated-P1Q5dense | `/props` |
| ftype / size / 参数 | Q4_K-Medium / 33.13 GiB / 56.38 B（MoE 总参数） | `/props`、`/v1/models.meta` |
| n_ctx（运行 / 训练） | 524,288 / 1,048,576；`total_slots=1`；vision/video=true | `/props` |
| speculative | `/props.params`=none、`/slots[0].params`=none,draft-mtp、`/slots[0].speculative=true`；**以 ps + /metrics 为准** | 双源 |
| 采样默认 | temp=1.0 / top_k=20 / top_p=0.95 / min_p=0.05 / repeat_last_n=64 / seed=4294967295 / chat_format=Content-only / reasoning_format=none | `/props` |
| build / HEAD | b10824-`75147a27e`（2026-10-24） | `/props`、`git rev-parse` |
| MTP 累计 | 3,369 / 4,053 = **83.12%**（换头后清零重算） | `/metrics` |
| decode（短样本） | 70.56 / 71.20 / 71.14 → 中位 **71.14 t/s**（较昨 59.95 上移 ~19%，但换头 + 重启，变量不唯一，**不判提升**） | 本机 3 次 |
| 长上下文 decode | n_prompt 1,657 / 4,314 / 9,004 / 3,004 → 60.73 / 67.38 / 62.83 / 61.71 t/s（未复现崩塌） | 本机 4 次 |
| VRAM / 温度 / Vulkan | 46.87 GiB / 96（48.8%）；53 °C；RADV STRIX_HALO apiVersion 1.4.335 / driverVersion **26.0.8**；Mesa 6 包 hold | `mem_info_vram_used`、`rocm-smi`、`vulkaninfo` |
| 端口矩阵 | 8080=200（需 Bearer）、18090=200（passthrough→8080、npu8219 enabled）；8081/8000/8219=404；其余 000 | 逐端口 `curl` |

**启动参数关键项**：较昨日**新增 `--path $HOME/llama-ui-zh`**；缓存/ngram/KV/MTP n-max1/ub1024/fit off 不变。

> 注：用户清单「统一内存 107 GiB / GPU 显存 32 GB」为早期数据。本机 VRAM Total = 96 GiB（BIOS UMA carve-out），以此为准。

## 三、出片工作台（h3）逐条结论

项目 `$HOME/drama-series-agent`，stable-diffusion.cpp 后端。config mtime = 2026-11-19 06:59:06，**未变** → 连续多日零配置漂移；draft 头 A/B 属 llama 服务侧，与 h3 配置无关。

- ✅ 绿：后端 `sdcpp`；`sd-cli` 在 `$HOME/sdcpp-git/build-vk4/bin/`（81 MB）、vk6 不存在；`concurrency=1`；`SDCPP_EXTRA_ARGS="--vae-tiling"`；gpu arbiter `need_gib=64, limit_gib=80.5, force_pause=true, instance_uuid=<实例UUID>`（瓶颈实为温度降频）；仅 build-vk4；Mesa 6 包 hold；无渲染进程。
- ⚠️ 延续：`width=800, height=448, steps=12`、`cfg` 字段该路径未暴露（生效档 576×1024/90 帧/20 步，双漂移）；母版 1920×1080；`render_shots.py` 不加载 `.env`；ComfyUI 8188 端口 000、`.env` 中 `COMFYUI_URL=` 为空；`llm.model=Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf` 不同步；`llm.api_key=llamacpp` 占位。

**社区新证据（二手聚合，待本机验证）**：h3-ncnn-vulkan 显存阶梯 832×480/124 帧 3,584 MiB、1280×736/124 帧 6,784 MiB、1920×1088/243 帧 26,496 MiB，支持 BF16 可移植调制库与 Turbo LoRA；官方显存表基于 50 scheduler points（49 次 DiT 前向）、rough mode 0、WebM 输出，不含 OS/驱动开销，分页需 `H3_WEIGHT_TMPDIR` 指向数十 GiB 空闲目录；显存档位 24GB≈官方 768p、12–16GB 剪枝+INT8/FP8+Turbo LoRA、8GB GGUF Q4/Q5+分块 VAE+offloading。`Mesa 26.1.6 反向证据`：Debian 13 backports 的 26.1.6 RADV 修复「device-local heap 落 GTT 致 21→22 t/s」恢复 40–42 t/s，并用 `ttm.pages_limit` 限 GTT；**本机 10-24 事故为 kisak 26.2.5 在 gfx1151 致 Vulkan 完全失效、已 hold 26.0.8**，两者来源/构建不同，**禁止据此升级**，仅记「GTT 布局对性能影响显著」。

## 四、社区结论采纳（逐条标注本机相关性）

| 结论 | 来源 | 本机判定 |
|---|---|---|
| **llamaperf f51751c0**（2026-12-08）：Qwen4-35B-A3B @ Radeon 8060S / Vulkan / Q4_K_M / q8_0 KV / 131072 ctx / **Q8_0 MTP 头 + 2 draft tokens** → 53.9 decode / 626 prefill；默认 43.9 / 309；**「MTP 头 BF16→Q8_0 是最大增益」**；3 tokens 反降 35–40 | llamaperf 报告页 WebFetch 一手 <https://llamaperf.com/report/f51751c0-a497-42b3-86fb-b0f4c78e2d23> | 直接佐证今日 draft 头量化方向与 n-max 1/2 策略；**本机自建 `*-em-*` 变体非官方 Q8_0 head，不能外推倍数** |
| **llamaperf 56a3d4a5**：同款 395/8060S、build 12973、UD-Q8_K_XL、`GGML_VK_PREFER_HOST_MEMORY=ON` + per-layer token embd 落 CPU、272384 ctx → 4K 30.0 decode / 651 prefill；**MTP 64K 内无益，128K +4%、192K +10%、256K +12%**，prefill 慢约 12%；峰值 GTT 44.5 GiB | llamaperf 56a3d4a5 | 与长上下文现象方向一致（收益随 ctx 与后端路径变化），但 fork 缺 #33937，**机制不可套用**；`GGML_VK_PREFER_HOST_MEMORY` 列 P2 观察 |
| 多引擎对比：Strix Halo 上 llama.cpp MTP 单请求 41.4→58.1、total@32 反降 239→190；Strata 46.7→73.1 | radeon-arena（2026-12） | 佐证「单用户开 MTP、高并发关 MTP」，本机 np=1 属单用户侧 |
| Qwen3.8-Flash-Next 125B(6B active) UD-Q4_KXL @395/128GB、38K ctx → 21.6 decode / 435 prefill、iGPU 77.8 GB、28.8 GB lookup 表须 mmap | llamaperf edc1cd14 | 对应「模型 C / imatrix 变体」方向；本机私有 FP4 量化不同，仅同硬件认知 |
| 实战：关 mmap + ngl999 从 8.2→21.5 t/s；连续 10 分钟 26→18（温度降频）；`-t` 设物理核一半；内存带宽是真瓶颈，拉 GPU 频率几乎无效 | 二手聚合 | 与本机「温度降频是真瓶颈」一致；`mmap off`、`-t` 列 P2 观察 |
| Q4_K_M 平衡 / Q5_K_M 精度好但内存 +20%；MoE 32GB 版建议 Q3_K_M 或限上下文 | 二手聚合 | 本机 96 GiB 车分，Q4_K-Medium 合理 |

**上游 release 无新增**：最新仍 b13171（12-11T06:49Z）。PR 群 12-12 更新 #34489（Vulkan 跨设备 copy 竞态，本机单设备不命中）、#34517（OpenCL X2E）、#33479（MoE TP 多 GPU）、#34350（llama serve service mode）均不命中本机 Vulkan/Qwen4 路径。gufo 12-12 五连（deepseek41flash IQ2 expert GEMV 等）为 ROCm/NPU 路线，不直接套用。本机 fork 对候选 PR `git log --grep` 延续零命中（HEAD `75147a27e`）。

## 五、可立即执行的优化清单

1. **禁止拉满 1M + MTP**；维持 524K + q8_0 KV + n-max1。
2. **draft 头 A/B 待补数据，不盲切 c/d/e**：一次只换一个头、固定同一 prompt 集、记录接受率与 decode t/s，保持 `--spec-draft-n-max 1`；按铁律经 MCSManager 面板改 `-md`，禁裸跑。
3. **维持 `-ub 1024`、`-fa on`、`-ctk q8_0 -ctv q8_0`**；不加 `--moe-cache-mib`。
4. **不设 `GGML_VK_FA_QTOK_FOLD*`**；`GGML_VK_PREFER_HOST_MEMORY` 列 P2 观察，A/B 后再上生产。
5. **环境清理（零风险）**：备份 Mesa 26.0.8 六个 deb；确认 6 包 hold；`vulkaninfo` 验证；记录当前 draft 头与 MTP 基线留痕（A/B 前）：
   ```bash
   ps -eo args | grep '[l]lama-server' | grep -oE -- '-md [^ ]+ --spec-type [^ ]+ --spec-draft-n-max [0-9]+'
   curl -s -H "Authorization: Bearer $(cat <本机密钥文件>)" \
     http://127.0.0.1:8080/metrics | grep -E 'spec_decode_num_(draft|accepted)_tokens_total'
   ```
6. **★ P0 长上下文 decode 受控复现**（不重启线上服务，只读 bench）：命令同 12-12 第五节第 6 条；判定后按铁律经 MCSManager 处理 A/B。
7. **C2 #33170 backport 保留待执行**：升级到含 #32528 整包必须成对带 #33651。
8. **h3 路线 A/B（P1 未实测）**：ncnn-vulkan 需 100+GB BF16 权重，本机权重目录 36 G 不满足；**不下载、不进生产**。

## 六、风险与验证

- **MTP 输出质量人工核对**（llama.cpp issue #27950）：换 b 头后累计 83.12%（3,369/4,053），接受率上升不等于输出正确——三类任务人工比对，注意 EOS 与 JSON 转义（native MTP 不受 JSON escaping 影响）。
- **reasoning 路径**：`reasoning_effort=off` 顶层参数实测 500（12-07），正解 `chat_template_kwargs.enable_thinking=false`；HN「Swift Qwen4 xhigh 精度≈low 成本」帖（2 分无 bench）不构成改档依据。
- **Mesa 钉死**：P2 提到 26.1.6 backports 修复 GTT 性能但来源/构建不同，**禁止据此升级**。
- **长上下文**：今日未复现昨日 2.90 t/s，且三变量同变，**不得据此宣布问题关闭**。
- **二手数据**：llamaperf 为他人单次运行（作者自述「one run per config, not a rigorous benchmark」），数值仅作方向参考；draft 头 c/d/e 未经 bench，标 `[UNVERIFIED]`。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
