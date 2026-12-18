<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-17

> 来源：本机每日自动探测（免登录 HTTP API + `ps` / git / GitHub + HN / WebFetch / WebSearch）；二手数字标注「他人实测，待本机验证」；`[UNVERIFIED]` 不作决策依据。密钥读作 `<本机密钥文件>`，命令中一律占位，不落明文。

---

## 一、★ 三项增量

1. **★★ llama.cpp v1.2.0 正式版发布（12-16）+ nightly b13385**：来源 `https://api.github.com/repos/ggml-org/llama.cpp/releases`。v1.1.1 以来首个稳定版，含大量本机直接相关改动：MoE cache in-graph 专家查找（#33963）、复用 prefill scratch 作 decode cache（#33473）、pipelined direct I/O + `-lm auto` pinned host experts（#33698/#33612）、draft 与 target 共享 compute buffer（#34202）、qwen4exp 系列（QSA K/V row lists #33007、PLE conv #34164、Hadamard-fold 权重 #34647、hyper-connection norm 留本层设备 #34461、MTP eh_proj 单 matmul #33702、MTP hidden 全宽归一化 #33778、d2t draft 词表裁剪 #29143）、Vulkan 侧 #33170（topk_moe，本机 Vulkan+MoE 直接相关）、#33651（RDNA3 RADV cm1 magic bias）、#34371（Q4_0 KV dequant+transpose）、#34104（IQ3 打包反量化）；ggml 升至 v1.3.0。**本机 fork HEAD `75147a27e`（10-24）对上述候选 PR `git log --grep` 全部零命中**，升级收益进一步量化但均未落地。
2. **★ gufo #2115 一手：BIOS UMA reserve vs GTT 诊断，测试值与本机一路数一致**：来源 `https://api.github.com/repos/gufo-org/gufo/commits/e7b6c36e42`（12-16）。`gufo diagnose` 在 RDNA3.5 APU 上检测 `mem_info_vram_total`，测试的正是 **103079215104 B = 96 GiB**，与本机 BIOS UMA 一路数完全相同；若 UMA reserve 高于 512MiB+1GiB 即告警「把 UMA frame buffer 设回 512MiB 最小，再按 GTT 建议启动」。本机当前 UMA 96 GiB 固定路线与该建议方向相反，属运维相关 P1，改 UMA/GTT 前必须先备 deb。
3. **★ tela C++ H3 推理引擎核验：仅 NVIDIA，本机不可移植**：来源 WebFetch 一手 `https://aigcbbs.com/t/tela-h3-cpp-inference-6gb-vram/195`（12-04）+ 官方仓库。C++20 + CUDA 裸机、无 Python 依赖，接口 `tela render` / `tela serve`(:8765)。他人实测（官方自测，非本机）：4090 dense 换角色 ComfyUI 48.5s → tela INT8 38.7s（1.25×）、冷启动 DiT 加载 4.41→1.91s（3.22×）、峰值显存 23.1→13.3 GB。**关键排除**：官方明示只发 Linux/Windows CUDA fatbin，「macOS 和 AMD 都没有」；本机 gfx1151 + Vulkan RADV **不可移植**，h3 继续 sd.cpp / ncnn-vulkan 路线。4 步 pi-H3 DWD 绕开 2.4B 视频 VAE（他人 11min56s→1min51s）、Spark 稀疏注意力 + TeaCache 均为 NVIDIA 口径，是否可借鉴需查本机 sd.cpp `--help`。

## 二、配置与性能判据

| 项 | 实测 | 来源 |
|---|---|---|
| model_path / 别名 | `<模型目录>/qwen4-35b-a3b-abliterated/P1Q5dense-00001-of-00002.gguf`（2 分片）/ Qwen4-35B-A3B-abliterated-P1Q5dense | `/props` + `ps` |
| ftype / size / 参数 | Q4_K-Medium / 33.13 GiB / 56.38 B；`n_embd=2048` / `n_vocab=248320`；vision/video=true、audio=false | `/props`、`/v1/models.meta` |
| n_ctx（运行 / 训练） | 524288 / 1048576；`total_slots=1` | `/props` |
| speculative | `/props`=none（不可信）、`/slots[0].params`=none,draft-mtp；`-md mtp-b-em-iq4nl-outq4k.gguf --spec-type draft-mtp --spec-draft-n-max 1` | 三源交叉 + `ps` |
| 采样 | seed=-1 / temp=1.0 / top_k=20 / top_p=0.95 / min_p=0.05 / repeat_penalty=1.0 / dry=0 / mirostat=0 / reasoning_format=none / backend_sampling=false；链 `penalties→dry→top_n_sigma→top_k→typ_p→top_p→min_p→xtc→temperature` | `/props` |
| 进程 | PID 4080205，12-16 20:41:18 启动（相对昨 PID 3623146 再次重启） | `ps` |
| 关键参数 | `--ngram-cache 0 --ngram-io-threads 64 -md ... --spec-type draft-mtp --spec-draft-n-max 1 -ngl 999 -c 524288 -np 1 -b 4096 -ub 1024 -ctk/-ctv q8_0 --context-shift --cache-idle-slots -cms 8192 --cache-ram 8192 --ctx-checkpoints 1 --fit off --host 0.0.0.0 --port 8080` | `ps` |
| MTP 累计 | 41540 / 46751 = **88.85%**（启动累计，重启后重算） | `/metrics` |
| decode | 56.10 / 58.64 / 57.10 → 中位 **57.10 t/s**（n64 temp0 ignore_eos prompt_n=4） | 本机 3 次 |
| prefill 4096 | **978.76 t/s**（prompt_n=4601 / n_predict=1） | `/completion.timings` |
| VRAM / GPU | 42.63 GiB / 96（44.4%），GPU 44°C / 3% busy | `rocm-smi` |
| 端口矩阵 | 8080 带 key=200 / 无 key=401；18090=200（passthrough→8080，npu8219 enabled）；8000/8081/8219=404；其余 000 | `curl` |

**关键观察**：相对 12-16 配置层面**零变更**（ngram-cache=0、n-max=1、draft 头、ctx、KV 全一致），仅进程重启。decode 57.10 较昨 62.88 为 −9.2%（重启噪声带内，**不判回归**）；prefill 978.76 与昨 988.98 同量级（A2 基线复测稳定）；MTP 88.85% 属新进程起点，不与昨 85.78% 连趋势。线上模型为用户清单外的 Qwen4-35B-A3B-abliterated-P1Q5dense，清单「模型 C」Flash-Next 本机仍不存在。

## 三、出片工作台（h3）逐条结论

项目 `<工作区>/drama-series-agent`，stable-diffusion.cpp 后端（build-vk4/bin/sd-cli），检查时无渲染进程。

- ✅ 绿：backend=sdcpp、bin 指向 build-vk4（build-vk6 不存在）、concurrency=1、model_dir=minimax-h3、sampler res_multistep/scheduler simple、audio_loudnorm `I=-16:TP=-1.5:LRA=11` @44100、trim_head 0.3s/xfade 0.292s、Mesa 5 包 `apt-mark hold`（26.0.8）。
- ⚠️ 延续漂移（非今日新增）：config mtime 停 2026-11-19 06:59；B2 render 800×448/steps=12（草稿档，非质量档 576×1024/20 步）；B4 母版 1920×1080 横屏（短剧应竖屏）；B6 lora_scale=0.0（需环境变量 `SDCPP_LORA_SCALE=1.0`）；B7 `.env` 的 `--vae-tiling` 只走面板路径、`render_shots.py` 不读；B8 ComfyUI 8188 无监听（本机走 C++ sd-cli，属信息项）；B12 `llm.model=Qwen3.6-...Q5_K_P` 旧名与线上 Qwen4 不符；B13 api_key 空；Mesa deb 备份仍缺失。
- **h3 本轮零实质漂移**。短剧配置二手聚合（`https://ghost.robunny.com/notes/ai-drama-pitfalls-guide`，RTX4080+ComfyUI+H3）：三阶段闸门（2K 角色定装卡 / 48kHz 固定音色 WAV / 双幕配乐 WAV 先锁死）、480P→720P 不能只改分辨率重跑、中心对称群众构图致复制感、中文多音字借词 TTS 换音。与本机历史根因（人物不统一=run jsonl 无角色锚定、音色错位=ref_characters/ref_voices 错位绑定）方向一致，佐证**角色锚定 + 音色绑定应作为导播台代码级 P1**，非调渲染参数。

## 四、社区结论采纳（逐条标注本机相关性）

| 结论 | 来源 | 本机判定 |
|---|---|---|
| llama.cpp v1.2.0 正式版 + b13385，含 #33170/#33651/#34202 等 | GitHub releases API（一手） | fork 75147a27e 全零命中；升级方向量化但未落地，禁整包、先备 deb、#32528+#33651 成对 |
| AMD 官方 Qwen4-35B-A3B 在 PRO 395 达 92 t/s、R9700 单卡 191 t/s（hrx-loom 0.3.0） | amd.com 官方博客（12 月） | 他人实测、不同引擎口径（非 llama.cpp），距本机 57.10 有 1.6× 差距，P2 观察 |
| llamaperf `382bc728`：Strix Halo 128GB / LM Studio 0.4.30 Vulkan / UD-Q4_K_XL / 65K：54.3 t/s gen、802 prefill；MTP n-max2 优于 off 与 n-max4，**n-max4 短文本接受率跌 35%、反低于 off（39.2 vs 42.8）** | llamaperf.com（12-08） | 他人实测；本机 n-max1 稳健，A4「改 2」仍须受控 A/B + 人工核对，n-max4 明确不取 |
| LlamaPerf `a1bf4583`：395/8060S Q4_K_M 63@2k、61@20k（n-max1）；n-max2 2k 65 但 20k 56；`-ub 256` 反降 12.5% | llamaperf.com | 佐证本机 `-ub 1024` 正确、n-max1 长上下文更稳 |
| gufo 12-16 五连（#2115 BIOS/GTT 诊断、#2060 TP=2 基准、#2110 DFlash2 元数据、#2113 Loom checkpoint LRU、#2112 Inkling2 工具流） | GitHub commits API | #2115 与本机 96 GiB UMA 一路数一致，P1 运维关注；gufo 为独立 ROCm 引擎，数字不外推 |
| HN：Vk-evolve（Vulkan shader tuning，6 pts）、llama.cpp vs Ollama 同 GPU（3 pts）、Qe「Flash-Next 自写引擎 2× llama.cpp」（41 pts） | hn.algolia.com | 观点/展示帖，Qe 无复现细节 `[UNVERIFIED]`，不采信绝对值 |
| #27950 经 API 核实 **Not Found**（12-14 已证伪） | GitHub issues API | 作废，不作质量风险依据；改用同硬件 issue #34491（KLD 4×，疑 MoE router top-k 边界敏感，他人推测未定论） |

## 五、可立即执行的优化清单

> 铁律：llama 实例一律经 MCSManager 面板改命令后重启，禁止裸跑二进制。以下命令涉及 llama 参数变更的均为「在面板实例命令行中替换对应参数」。

1. **【P0·A4】n-max 2 A/B + 人工核对**：面板 `--spec-draft-n-max 1`→`2`，其余不动；分级跑 decode/接受率，判据为中位低于 57.10 或 `/metrics` 接受率 <80% → 回退 n-max1；输出质量按第六节核对后再决定常驻。他人实测 n-max4 反降，明确不取。
2. **【P1·C2】#33170 backport（本轮不执行）**：上游 v1.2.0 已含 #33170（Vulkan topk_moe）与 #33651；禁整包升级。独立 worktree `git worktree add -b backport-33170 <临时目录> 75147a27e` → `cherry-pick 1352b6e5` → 仅重建 llama-server → 临时实例 A/B 对比 57.10 / 978.76；#32528 + #33651 必须成对，禁单独 cherry-pick #32528。
3. **【P2·环境】Mesa deb 备份（当前缺失）**：`apt-get download libgl1-mesa-dri libglx-mesa0 libegl-mesa0 mesa-vulkan-drivers mesa-libgallium libgbm1`（钉死 26.0.8-1ubuntu0.3，升级前必留回滚介质）。
4. **【P1·安全】A0 host 收窄**：`--host 0.0.0.0`→`127.0.0.1`（已延续 67+ 日），改前确认 18090 docproxy / UI 无外部依赖。
5. **【P2·h3】** config 停 11-19、steps=12/800×448；改前 `cp -a $HOME/drama-series-agent/config.json <备份路径>`。

## 六、风险与验证

- **MTP 输出质量（P0 人工核对）**：#27950 经 API 核实 Not Found 作废；替代证据 #34491（同硬件 gfx1151 + Qwen4-35B，跨构建 KLD ≈ Qwen3.6 的 4×：0.0325 vs 0.0080，CPU vs CPU 亦 0.0316，疑 MoE router top-k 边界敏感）。**高接受率 ≠ 输出正确**，n-max≥2 的 A/B 必须人工比对固定 prompt 的事实性/专名/数字。
- **长上下文 decode 崩塌（P0，未关闭）**：12-12 实测 14,223 prompt→2.90 t/s；12-13~17 未复现（今日仅短样本）。变量不唯一，不判关闭；须独立只读 `llama-bench -p` 分级受控复现，禁止直接归因或改生产。
- **配置漂移归因缺失**：`--ngram-cache 256→0` / `--context-shift` / `--cache-idle-slots` / `-b 4096` 变更无记录 `[UNVERIFIED]`，需操作者核对。
- **Mesa 升级红线**：26.2.x~kisak 在 gfx1151 致 Vulkan 完全不可用；当前 26.0.8-1ubuntu0.3 已 apt-mark hold，任何升级前先备 deb + `vulkaninfo` 验证。
- **回滚方案**：面板参数改动前记录原值（本轮已记 n-max=1、ngram-cache=0、ctx=524288、slots=1、draft=mtp-b-em-iq4nl-outq4k.gguf），可逐项回退。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
