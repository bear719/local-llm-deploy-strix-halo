<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-15

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / dpkg / git / GitHub + HN / WebSearch）；二手数字标注「他人实测，待本机验证」；`[UNVERIFIED]` 不作决策依据。密钥读作 `<本机密钥文件>`，命令中以该占位符代替路径。

---

## 一、★ 三项增量

1. **★ 线上进程重启 + 4 项参数变更，动机未记录（P2 归因，标 `[UNVERIFIED]`）**：12-14 22:49 重启，PID 3726455 → 108532；相对 12-14 快照，`--ngram-cache` **256 → 0**（磁盘 n-gram 行缓存关闭）、新增 `-b 4096`（logical batch 2048→4096）、新增 `--context-shift`、新增 `--cache-idle-slots`。其余全部未变（`-c 524288` / `-np 1` / `-ub 1024` / `-ctk,-ctv q8_0` / `-cms 8192` / `--cache-ram 8192` / `--ctx-checkpoints 1` / `--fit off` / `--spec-draft-n-max 1` / draft 头 b / `--host 0.0.0.0`）。**同日 gufo 提交 `de9691c7` 反方向把 n-gram 表驻留以适配慢存储（#1901），本机却关掉磁盘行缓存，两者方向相反且无变更记录** → 变更动机不可考，标 `[UNVERIFIED]`，须向操作者核对后再决定是否回退；不因 decode 数字变化而推断这些参数有增益。
2. **★ 上游 release b13171 → b13269（+98 build，12-14 四连 b13263/65/67/69）**：来源 `https://api.github.com/repos/ggml-org/llama.cpp/releases`。同批一手关注项：PR **#34730**（open）GGUF 内嵌 `blk.N.nextn.*` MTP 头被跳过时把逐张量警告改为两行分因提示——**本机 draft 头为外挂 `-md`，不受影响**；Vulkan 群 #33830 native fp8 matmul（仅 RDNA4）、#34197 n-first quantized matmul（closed）、#34104 IQ3_S/XXS packed16 dequant（closed）、#34421 内部 op `ggml_internal_top_k_rows`（closed）、#34732 HIP MMVQ RDNA2（open）——本机 gfx1151/RDNA3.5 Vulkan + Q4_K 路径均不命中；issue #33673 draft-mtp depth≥2 在 CUDA Qwen3.6 illegal memory access（本机 Linux/Vulkan 内置 draft 不命中）。`git log --all --grep` 对 #33170/#34197/#34104/#34421/#33745/#34730/#33651/#32528/#33937 **全部 0 命中**，本机 fork 不含上述任何优化，fork HEAD 仍 `75147a27e`（10-24）。
3. **P2 同硬件新证据（他人实测，待本机验证）**：vramcalculator.com Strix Halo 128GB / Qwen4-35B Q8_0 / b13085 Vulkan 的 **1M 深度衰减表**（关/开 MTP n-max3，t/s）：1K 44.30/72.96、128K 33.69/64.54、256K 28.01/52.59、512K 21.37/45.22、1M 14.46/33.26；短 chat 78.0（n-max3）vs 45.4（关 MTP），**n-max3 在 131K 比默认 2 再快 6.4%（77.6 vs 72.9）**，Vulkan 短 chat 75.5 > ROCm 73.2。**该页正文被 Cloudflare 拦截，仅搜索摘要，标二手**。Level1Techs PRO 495/192GB / Mesa 26.1.6：Debian 13 自带 Mesa 25 + 1GB carve-out 致 decode 掉到 21–22，换 backports Mesa 26.1 恢复 42；boot race 致 llama.cpp 静默跑 CPU ~24（须 ExecStartPre 等 `--list-devices`）；`-ot per_layer_token_embd=CPU` 把 n-gram 表放 CPU 省显存。**本机 Mesa 钉死 26.0.8 策略正确，禁据他人 26.1 案例升级**。

## 二、配置与性能判据

| 项 | 实测 | 来源 |
|---|---|---|
| model_path / 别名 | `$HOME/models/qwen4-35b-a3b-abliterated/P1Q5dense-00001-of-00002.gguf`（-mp 第二分片）/ Qwen4-35B-A3B-abliterated-P1Q5dense | `/props` + `ps` |
| ftype / size / 参数 | Q4_K-Medium / 33.13 GiB / 56.38 B；`n_embd=2048`、`n_vocab=248320` | `/props`、`/v1/models.meta` |
| n_ctx（运行 / 训练） | 524,288 / 1,048,576；`total_slots=1`；vision/video=true、audio=false | `/props` |
| speculative | `/props`=none（不可信）、`/slots[0].params`=none,draft-mtp；`-md mtp-b-em-iq4nl-outq4k.gguf --spec-type draft-mtp --spec-draft-n-max 1` | 双源 + `ps` |
| 采样 | temp=1.0 / top_k=20 / top_p=0.95 / min_p=0.05 / repeat_last_n=64 / dry=0 / mirostat=0 / chat_format=Content-only / reasoning_format=none / backend_sampling=false | `/props` |
| 进程 | PID **108532**，启动 12-14 22:49:02（相对昨重启） | `ps -o lstart` |
| MTP 累计 | accepted 11,890 / draft 14,281 = **83.26%**；请求级 30/32 = 93.8%（4 次一致，短样本） | `/metrics` + `timings` |
| decode | 66.49 / 67.16 / 66.96 / 68.00 → 取后 3 次中位 **67.16 t/s**（n64、temp0、ignore_eos、短 prompt） | 本机 4 次 |
| prefill | 10.9 t/s（prompt_n=4，**仅启动开销，无基线价值**）；A2 4096 基线仍未闭合 | `/v1/completions.timings` |
| GPU | 45 °C / 使用率 50%（瞬时）/ VRAM 45.55 GiB / 96（47.4%） | `rocm-smi` |
| fork HEAD | `75147a27e`（10-24，长期未动）；二进制 b10824 | `git rev-parse` + `/props` |
| 端口矩阵 | 8080=200、18090=200（passthrough→8080、npu8219 enabled）；8081/8000/8219=404；其余 000 | `curl` |
| Mesa | 26.0.8-1ubuntu0.3（6 包 apt-mark hold）/ RADV api 1.4.335；`/var/cache/apt/archives` 无 mesa*.deb 备份 | dpkg + `vulkaninfo` |

**关键观察**：decode 67.16 较昨 68.55 为 **−2.0%，噪声带内、零可靠增益**；但同日有 4 项参数变更且进程重启，不可据此判任何参数回归或提升。短样本 prefill 10.9 t/s 不作基线。MTP 请求级 93.8% 属 32 draft token 的小样本，不能与启动累计 83.26% 直接横比。

## 三、出片工作台（h3）逐条结论

项目 `$HOME/drama-series-agent`，stable-diffusion.cpp `sd-cli -M vid_gen` 后端（Vulkan RADV），非 ComfyUI；config mtime 2026-11-19 06:59:06（连续零漂移）。

- ✅ 绿：`sd-cli` build-vk4 存在（vk6 无）；权重目录在位；fps=24 / max_frames_area=362；image 1024×576；`concurrency=1`（与 llama 共用显存池，经面板停 qwen）；探测时无 sd-cli/render_shots 进程；build-vk4 相对 vk2 +6.8%（PSNR 37.86 dB / SSIM 0.9823，历史实测）。
- ⚠️ 延续漂移：steps=**12**（应 20）、render canvas=**800×448**（应 576×1024 竖屏）、母版 1920×1080 横屏；`render.lora_scale=0.0`（draft 档须环境变量 `SDCPP_LORA_SCALE=1.0`，config 被 normalize 夹回）；`SDCPP_EXTRA_ARGS="--vae-tiling"` 仅 API 面板读 `.env`、`render_shots.py` 不加载；ComfyUI 8188 无监听；`llm.model=Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf` 与线上 Qwen4 不一致；`llm.api_key='llamacpp'` 占位（顶层 api_key=None）；Mesa deb 备份仍缺失。
- **h3-ncnn-vulkan（P2 二手，2026-12-14 收录）**：nihui 项目，同 RX9060XT 上 T2VA 832×480/124f 第二步 sd.cpp 83.81 s → ncnn 51.15 s（1.64×），RTX3060 375.59→101.46 s（3.7×）；FL2VA rough-mode 0/1/2/3 = 25.50/23.54/22.53/19.43 s（K/V 复用，mode 越高越快但画质不保证）。显存阶梯 640×352/56f≈1.38 GiB、832×480/56f≈2 GiB、1280×736≈6.63 GiB、1920×1088/243f≈25.875 GiB。来源：infernews.com/blog/h3-ncnn-vulkan/ 等 3 站。**与 12-05/12-13 记录高度重合，无新增一手；权重全套约 206 GiB 本机未装未测 → 维持 P1 A/B 候选，禁直接进生产**；rough-mode 是新增可记 A/B 维度。

## 四、社区结论采纳（逐条标注本机相关性）

| 结论 | 来源 | 本机判定 |
|---|---|---|
| Strix Halo 128GB / Q8_0 / b13085：短 chat 78.0（MTP n3）vs 45.4（关 MTP）；1M 33.26；深度衰减见第一节 | vramcalculator.com（Cloudflare 拦截，仅摘要） | 二手；支撑 A4 n-max2 A/B，不可作本机基线 |
| PRO495 192GB / Mesa 26.1.6：Mesa 25 + 1GB carve-out → 21–22 t/s；boot race 静默 CPU ~24；`-ot per_layer_token_embd=CPU` 省显存 | forum.level1techs.com | 运维坑借鉴；**禁据此升级 Mesa**（本机 26.2.x/kisak 曾致 Vulkan 全崩） |
| 27B Q8_0 双后端：ROCm pp512 343–349 / tg128 7.66–7.67；Vulkan pp512 242–245 / tg128 7.80–7.84 → prefill ROCm +42%，decode Vulkan +2%（噪声内） | specpicks.com | 非本机主模型；佐证「升级收益主要在 prefill、decode 后端差 <2%」 |
| 中文渠道 h3-ncnn-vulkan 数据与英文一手一致 | WebSearch（二手聚合） | 无新增 |
| gufo 12-14 五连：`de9691c7` n-gram 表慢存储驻留（#1901）、`9cdbf66e` recurrent-only 栈跳 KV 分配、`85d2bb9b` H3 HIP 测试、`708d8b2a` Flash-Next TP=2 | GitHub Commits API | 方向性参考；与本机 `--ngram-cache 0` 相反，触发归因核查 |

**HN（P1）**：均为观点/展示帖，无同硬件性能数字。新帖 SphereLUT（zero-multiply runtime）、Nvidia SoloSpec 权重、Zerogravity；历史高热「Qwen3.8-Flash-Next wrote its own inference engine 2× llama.cpp」41 pts（12-05）、Vk-evolve 6 pts。无立即可落地参数。

## 五、可立即执行的优化清单

1. **【P0·安全】A0 host 收窄**：`--host 0.0.0.0` → `--host 127.0.0.1`（已延续 66+ 日）。副作用：跨机客户端若经 LAN 访问 8080 会中断，改前确认全部客户端走 127.0.0.1/18090。**经面板改实例命令，禁裸跑**。
2. **【P1·A4】n-max 2 A/B + 人工核对**：面板改 `--spec-draft-n-max 2`，重启后 3× n64/temp0/ignore_eos 测 decode 与 `timings.draft_n_accepted/draft_n`；判据：decode 中位低于 67.16 或接受率 <80% → 回退 n-max1；输出质量按第六节人工核对。
3. **【P2·归因】n-gram cache 变更核对**：`--ngram-cache 256→0` 与 gufo #1901 方向相反、无记录；确认 0 无收益后经面板改回 256。**不自动执行**。
4. **【P1·可回滚】补 Mesa deb 备份**：`apt-get download` 26.0.8-1ubuntu0.3 的 6 个包到独立目录；校验 `dpkg -l | grep mesa` 版本一致、`apt-mark showhold` 含 6 包。
5. **【P2·A2】闭合 4096 prefill 基线**：用独立 `llama-bench`（`-p 4096 -n 128 -pg 4096,128 -r 3`）测 pp4096 与 tg128，不干扰线上 slot。
6. **【P1·C2】升级 fork 正确姿势（本次不执行）**：①备 Mesa deb；②确认 #32528 + #33651 **成对**合入（禁单独 cherry-pick #32528，否则 RADV pp 最高 −9%）；③git worktree + cherry-pick 后 `cmake --build build-vk4 --target llama-server`（禁全量 all）；④A/B 后经面板切换。禁整包替换、禁裸跑。
7. **【P1·h3】B2 画布/步数修复**：改前 `cp -a shots/<id> /tmp/...`（`--purge` 非事务）；steps 12→20、canvas 800×448→576×1024；draft LoRA 用 `SDCPP_LORA_SCALE=1.0`。
8. **【P1·h3】ncnn-vulkan A/B**：需下载约 206 GiB 权重到 `$HOME/models`（用户铁律目录），先做 640×352/56f 与 832×480/56f 短片段 rough-mode 0/3 画质对比。本机未装未测，禁直接进生产。

## 六、风险与验证

- **MTP 输出质量（P0 人工核对）**：llama.cpp **#27950 经 GitHub API 核实 Not Found**（无法溯源，延续作废）；替代证据 **#34491**（同硬件 gfx1151 + Qwen4-35B，跨构建 KLD ≈ Qwen3.6 的 4×：0.0325 vs 0.0080，CPU vs CPU 亦 0.0316；疑 MoE router top-k 边界敏感，未定论）。**请求级接受率 93.8% 高 ≠ 输出正确**；n-max≥2 的 A/B 必须人工核对固定 prompt 的逐字输出。
- **推理链路**：`/slots` generation_prompt 含 `<think></think>`、reasoning_format=deepseek、chat_format=peg-native。直连 8080 时顶层 `reasoning_effort=off` 曾实测 HTTP 500（Jinja 冲突，12-07）；正确关闭方式 `chat_template_kwargs.enable_thinking=false`（已验证），经 18090 docproxy 已注入。
- **配置漂移**：4 项参数变更未归因，`[UNVERIFIED]`，不判增益/回归。
- **升级红线**：Mesa 26.2.x/kisak 在 gfx1151 致 Vulkan `VK_ERROR_INITIALIZATION_FAILED`（10-24 事故），当前 26.0.8 已 hold；deb 备份仍缺失，升级前置不满足。
- **二手数据**：vramcalculator 正文被拦截、HN/HF/论坛为主观自测，未经独立复现；量化档/构建不同，禁止直接横比下结论。
- **可回滚**：面板改参数前导出当前命令快照；fork 重建走 git worktree；渲染 A/B 前备份 shots。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
