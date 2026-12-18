<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-18

> 来源：本机每日自动探测（免登录 HTTP API + `ps` / git / GitHub + HN / WebFetch / WebSearch）；二手数字标注「他人实测，待本机验证」；`[UNVERIFIED]` 不作决策依据。密钥读作 `<本机密钥文件>`，命令中一律占位，不落明文。

---

## 一、★ 三项增量

1. **★★ PR #34916：qwen4exp PLE 重叠 head 致静默质量劣化（本机高相关，P0 校验）**：来源 `https://github.com/ggml-org/llama.cpp/pull/34916`（open，12-17T20:43Z）。qwen4exp 加载器将拒绝 PLE（`per_layer_token_embd`）重叠 head 范围。实例：公开 Qwen4-35B-A3B 微调版把 16 个 head 的 `head_vocab_sizes` 全写成 10027008（非素数应为 10000019），经 bf16 舍入后 head2 与 head3 范围重叠 → **加载成功、能运行、质量静默下降**。本机正用 qwen4exp fork + PLE / n-gram 表，**风险高相关**。校验动作：核对本机 GGUF 的 `head_offsets` 是否素数、fork 加载器是否含 overlap 检查（`grep -rn "head_offsets\|head_vocab_sizes\|overlap" <fork>/src/llama-model.cpp`）；无检查则记为待核验，**禁止据此改生产参数**。
2. **★ 上游 b13385 → b13435（+50 build，12-17 密集发布）：`--moe-cache-fit` 登场**：来源 `https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b13435`。核心 #34318 系列：自动选 MoE 缓存参数（cgroup 内存感知、按需加载张量排除 RAM 检查、借计算 buffer 放大 ubatch、CPU share 规则）。本机 fork 75147a27e 零命中、无该开关。同期 v1.2.0 正式版（12-16）。
3. **★ 两条 Vulkan / MTP 相关 PR（本机路径相关，未落地）**：#35040（open，12-17T20:48Z）Vulkan 用 epilogue 替换 MUL_MAT 手工融合（+134/−309 行），启用 p021/noncontig matvecmul shader；#35039（open，同刻）修复共享 meta compute buffer 的 graph reuse 丢失（Fixes #35004），他人实测 Qwen3.8-27B MTP/draft 在 2×RTX3090 从 ~72 掉到 ~55 t/s、修复后恢复——与 draft/target 共享 buffer（#34202）同主题，本机单 GPU 影响待定。

## 二、配置与性能判据

| 项 | 实测 | 来源 |
|---|---|---|
| model_path / 别名 | `<模型目录>/qwen4-35b-a3b-abliterated/P1Q5dense-00001-of-00002.gguf`（2 分片，−mp 第二片）/ Qwen4-35B-A3B-abliterated-P1Q5dense | `/props` + `ps` |
| 本次 `/props` 空字段 | size / n_params / n_ctx_train 为 null 或缺失 → 标「历史值，待核验」（历史 size≈34 GiB/35.57 GB、n_params 56.38 B、n_ctx_train 1048576） | `/props` |
| n_ctx / slots | 524288 / `total_slots=1`；vision/video=true、audio=false | `/props` |
| speculative | `/props`=none（不可信）、`/slots[0].params`=none,draft-mtp；`ps` 见 `--spec-type draft-mtp -md ... -n-max 1` | 三源交叉 |
| 采样（默认） | temp=1.0 / top_k=20 / top_p=0.95 / min_p=0.05 / repeat_last_n=64 / repeat_penalty=1.0 / dry=0 / xtc=0 / typical_p=1.0 / top_n_sigma=-1 / mirostat=0 / **backend_sampling=false** / reasoning_format=none | `/props` |
| slot 请求级 | chat_format=peg-native、reasoning_format=deepseek、generation_prompt=`<\|im_start\|>assistant\n<think></think>`、n_predict=8192 | `/slots[0].params` |
| 进程 | PID 15160，12-17 13:06:20 启动（相对昨 PID 4080205 再次重启） | `ps` |
| MTP 累计 | draft 14427 / accepted 12140 = **84.15%**（新进程清零后重算，昨 88.85% 属旧进程） | `/metrics` |
| decode | 63.76 / 57.62 / 59.96 → 中位 **59.96 t/s**（n64 temp0 ignore_eos prompt_n=4-7） | 本机 3 次 |
| prefill | **992.39 t/s**（prompt_n=3101 / n_predict=1，未达 4096，与昨 978.76 同量级） | `/completion.timings` |
| VRAM / GPU | 41.17 GiB / 96（42.88%），edge 47.0°C | `rocm-smi` |
| Mesa | libgl1-mesa-dri + mesa-vulkan-drivers = 26.0.8-1ubuntu0.3（apt hold 生效） | `dpkg -l` |

**关键观察**：线上模型与核心参数**零漂移**（仍 Qwen4-35B Q4_K-M 单 slot + MTP n-max1），仅进程重启 1 次导致 MTP 计数清零。decode 中位 59.96 落昨 57.10 噪声带内，**不判回归**；prefill 992.39 与昨 978.76 基线一致。本次 `/props` 的 size/n_params/n_ctx_train 为空，报告明确标注「历史值，待核验」，不以缺失字段作结论。

## 三、出片工作台（h3）逐条结论

项目 `<工作区>/drama-series-agent`，config mtime 停 2026-11-19 06:59:06（零漂移），sd.cpp 后端 build-vk4/bin/sd-cli（81M，10-20），build-vk6 不存在、无渲染进程。B0/B1/B3/B5 全绿；延续漂移：B6 lora_scale=0.0、B9 sampler/scheduler res_multistep/simple、B12 llm.model 旧名、B13 api_key=llamacpp 占位符（延续，先不自动改避免破坏面板链路）。

**h3 新增维度（社区候选，未实测）**：
- **ncnn-vulkan 3GB 显存分块**（nihui 12-01，二手聚合）：720p 6.63 GB、RX9060XT rough-mode 19.43 s/步；本机 gfx1151 APU 未装未测，禁进生产。
- **ComfyUI INT8 剪枝**：权重压到 42.5 GB（他人 RTX 口径）。
- **4 步 Turbo LoRA**：与本机「4 步 + LoRA 1.0」草稿档方向一致（社区共识 steps 4–8、CFG 1–7、LoRA 0.7–1.0）。

## 四、社区结论采纳（逐条标注本机相关性）

| 结论 | 来源 | 本机判定 |
|---|---|---|
| b13435 `--moe-cache-fit`（#34318 系列，cgroup 感知 + 借 buffer 放大 ubatch） | GitHub releases API（一手） | fork 无该开关；与已作废的 `--moe-cache-mib` 不同（后者全 offload 下自动禁用），升级后再评估 |
| #35040 Vulkan epilogue 替换 MUL_MAT 手工融合 | GitHub PR（12-17，作者标注用 Claude） | 本机 gfx1151 走 Vulkan/RADV，若合入可能受益，**未落地** |
| #35039 共享 meta compute buffer graph reuse 修复 | GitHub PR（12-17） | draft/target 共享 buffer（#34202）同主题，本机单 GPU 影响待定 |
| #34916 PLE 重叠 head 静默劣化 | GitHub PR（12-17） | **本机高相关 P0 校验**（见第一节） |
| llamaperf `382bc728`（Strix Halo 128GB / Beelink GTR9 Pro / Win11 + LM Studio 0.4.30 / UD-Q4_K_XL / q8_0 KV / 32GB+96GB 分割）：MTP=2 优于 off 与 MTP=4，MTP=4 短文本 39.2 vs 42.8 t/s（接受率跌 35%）；27.8K 长提示 prefill 699 / decode 55.2 | llamaperf.com（12-08） | 他人实测；佐证 n-max1 不取 n-max4 |
| Level1Techs Gorgon Halo / PRO495 192GB（Debian 13 + Mesa 26.1.6 backports，UMA 1GB + GTT 176GiB）：Qwen4 UD-Q8_K_XL ~62GB + 1M f16 KV ~75GB，`-ot per_layer_token_embd=CPU`；坑：Mesa 25.0 + 1GB carve-out 使 GTT 落 device-local heap decode 掉 21–22；boot race（systemd 早于 amdgpu）静默全 CPU 24 t/s，需 ExecStartPre 等 `llama-server --list-devices` 出现 Vulkan0；BF16 在 RADV 无 bfloat16 慢 8× | forum.level1techs.com（12-17 抓取） | 他人实测、路线不同（本机 UMA 96GB + Mesa 26.0.8）；**boot race 的 ExecStartPre 检查值得借鉴** |
| radeon-arena 多引擎首日对比：Strix Halo Qwen4 llama.cpp Q8_0 33.0 / UD-Q4_K_M 35.2 t/s，32 并发 118/129；**MTP 草稿头主要帮单用户，32 并发时五组全反降**；vLLM 16.4→21.6（草稿头），32 并发 103→93 | radeon-arena.com | 他人实测；本机单用户为主，n-max1 方向一致；高并发场景 MTP 反降是边界提醒 |
| gufo 12-17 五连：#2122 暴露 Qwen4-35B-A3B traits + HIP 算子实验头、#2129 decode rows 指标、#2133 donnerkeule USB4 驱动 fork | GitHub commits API | 本机 fork 未含这些 commit，实验头非生产 |
| #27950 连续第 2 日 404 | GitHub issues API | 作废；以 #34491（KLD 4×，他人推测未定论）作质量风险佐证 |

## 五、可立即执行的优化清单

> 铁律：llama 实例一律经 MCSManager 面板改命令后重启，禁止裸跑二进制。

1. **【P0·质量】PLE head_offsets 校验（今日新增）**：读 fork 加载器 `grep -rn "head_offsets\|head_vocab_sizes\|overlap" <fork>/src/llama-model.cpp`，确认是否含 overlap 检查；无则记待核验项，**禁止据此改生产参数**，只做记录。
2. **【P0·A4】n-max 2 受控 A/B + 人工核对**：面板 `--spec-draft-n-max 1`→`2`，其余不动；各跑 `llama-bench -p 4096 -n 128` 三轮取中位、接受率读 `/metrics`；输出按第六节人工核对后才可考虑常驻。
3. **【P1·backend_sampling】** 现成开关 A/B（当前 `/props.backend_sampling=false`，他人实测 +18%）：面板追加 `--backend-sampling`，重启后回读验证。注意与第十七节「请求期字段本机验证无效」结论并存时以本机实测为准。
4. **【P1·安全】A0 host 收窄**：`--host 0.0.0.0`→`127.0.0.1`（已延续 68+ 日），改前确认无外部客户端。
5. **【P0·C2】升级 fork（本轮不执行）**：fork→含 v1.2.0/b13435 上游；前置 ①Mesa deb 备份 ②#32528 + #33651 成对 ③保留现网参数快照；禁整包、逐 PR cherry-pick、先在 llama-bench 基线（59.96 / 992）对比再切生产。
6. **【P2·可靠性】长上下文 decode 崩塌受控复现（未关闭）**：`llama-bench -p 512,2048,8192,16384 -n 64 -r 3` 分级，勿改生产；12-12 实测 1778→12.70、14223→2.90 t/s，12-13~18 未复现。

## 六、风险与验证

- **PLE 静默劣化（P0，今日新增）**：#34916 实例显示 PLE 表 head 范围重叠会「加载成功、运行、质量静默下降」；本机正用 qwen4exp fork + n-gram/PLE 表，须核对 `head_offsets`（见第五节）。
- **MTP 输出质量（P0 人工核对）**：#27950 连续第 2 日 404 作废；替代 #34491（KLD 4×，他人推测未定论）。任何 n-max 调整前后必须抽样人工比对输出，禁止仅看 t/s。
- **性能口径**：size/n_params/n_ctx_train 本次 `/props` 为 null，标「历史值，待核验」；社区数字均「他人实测，待本机验证」，量化档/上下文/构建不同禁直接横比。
- **进程重启 attribution**：今日重启 PID 4080205→15160 与 decode 57.10→59.96 同现，变量不唯一，不判性能提升；MTP 清零后 84.15% 与昨 88.85% 不可直接比较。
- **Mesa 钉死**：26.0.8-1ubuntu0.3 为已知稳定档，禁升 26.2.x；升级前先备 deb + `vulkaninfo`。
- **回滚方案**：面板改动前记录原值（n-max=1、ngram-cache=0、ctx=524288、slots=1、draft=mtp-b-em-iq4nl-outq4k.gguf），逐项可回退。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
