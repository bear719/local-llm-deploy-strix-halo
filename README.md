# Qwen4-35B-A3B-abliterated · P1Q5dense 自量化审核

本目录是 `model/qwen4-35b-a3b` 分支的镜像，记录 SC117 去审核权重在本机 Strix Halo 上的部署、自量化与实测。与 `model/qwen3.6-35b-a3b`、`model/qwen3.8-flash-next` 同级。

**审核结论：有条件通过（PASS WITH CAVEATS）。** 自量化产物可复现、带宽下降 20.7%、decode 提升 12.1%、质量探针无退化；但 A/B 在 262K 上下文完成，1M 档只有质量探针与单点速度，尚无同条件 A/B。

## 文档索引

| 文件 | 内容 |
|---|---|
| [`2026-12-05-p1q5dense-audit.md`](2026-12-05-p1q5dense-audit.md) | 审核报告：证据链、数值核对、两处旧结论作废、风险边界 |
| [`2026-12-05-deployment-and-measurement.md`](2026-12-05-deployment-and-measurement.md) | 原始部署与实测记录：fork 五处适配、MTP/草稿量化调参、P1 自量化命令、质量探针 |
| [`deployment.md`](deployment.md) | 部署与复现：fork 适配、量化命令、启动档位、面板重启坑、回滚 |
| [`benchmarks.md`](benchmarks.md) | 基本测试结果：MTP 档位、草稿量化、P1 A/B、prefill、接受率、质量 |
| [`start.sh`](start.sh) | 脱敏后的现役启动脚本（默认 1M 上下文、MTP n=1、PLE on-disk） |

## 关键事实速览

| 项 | 值 |
|---|---|
| 权重来源 | SC117 / Qwen4-35B-A3B-abliterated，`UD-Q4_K_XL` 去审核版 + Unsloth imatrix |
| P1 产物 | `P1Q5dense-00001/00002-of-00002.gguf`，主干 **24.07 GB**（原 24.72 GB），PLE sidecar **11.52 GB** 未变 |
| 量化口径 | **不是全模型 Q5_K**：以 `UD-Q4_K_XL` 为基础，把 13 类 dense 张量由 Q8_0/Q6_K 改为 Q5_K；`output` Q6_K、`token_embd` IQ4_NL 保持原样 |
| 每 token 必读 | 3163 → 2509 MB（**−20.7%**） |
| decode（10 样本中位） | 57.61 → **64.58 t/s**（**+12.1%**；复测 64.12） |
| prefill @10.4K | 832 → 824 t/s（−1.0%，噪声内） |
| MTP | n=1 + 草稿 Q4_K_M；接受率 78.3%；n=2/3 更慢 |
| 上下文 | **12-06 晚起脚本默认 524288**（1M 原生可临时切）；P1 A/B 在 262144 下完成 |
| 显存 | 262K 35.27 GiB｜512K **48.89 GiB**｜1M 差分 68.17 GiB / 早期实例 49.90 GiB（均 /96 GiB） |
| decode（12-06/07 新档） | 62.35 t/s @1M → 66.50 t/s @512K；三项配置同时变更，**不 declare 提升** |
| MTP 接受率 | 84.82%（1M 短窗）→ 77.26%（512K 重启后短窗），非同条件 |
| 思考链 | 必须 `chat_template_kwargs.enable_thinking=false`；单传 `reasoning_effort=off` 实测 **500** |
| 质量 | P1 A/B 3/3 正常；1M 档 07:12 探针 3/3 正常（`rep=1`） |

## 近期专题（2026-12-08 ~ 12-16）

- **投机后端候选：DFlash2**（`docs/2026-12-08-daily-report.md`）：lemonade #4293 一手实测（同硬件 gfx1151 / ROCm b12817，Qwen3.6-35B-A3B-UD-Q4_K_XL + 544 MB Q8_0 draft，`--spec-type draft-dflash --spec-draft-n-max 7`）decode **34.79 → 84.61–97.1 t/s**。本机 fork `--help` 确认支持 `draft-dflash` / `draft-dspark`，但 draft 权重零命中；draft 头为 Qwen3.6 训练、与 P1Q5dense 兼容性 `[UNVERIFIED]`，ROCm 倍数不可外推到本机 Vulkan。列 P1：下载到 `$HOME/models` → 离线 smoke test → A/B，不进生产。
- **★ 上游 RDNA3 RADV prefill 回退**（`docs/2026-12-09-daily-report.md`）：#32528（merged）对所有 `AMD_RDNA3` 开 `cm1 MMQ magic bias`，890M pp4096 回退最高 9%；修复 #33651 仍 open。本机 fork b10824 早于两者、当前不受影响；未来升级 **禁止单独 cherry-pick #32528**，必须 #32528 + #33651 成对，升级前后各跑 `llama-bench -p4096 -r3` 对比。
- **外部 draft 双加载**（PR #34129，open）：加载外部 MTP drafter 时若模型自带 MTP，两者都会加载。当前内置 `draft-mtp` 不命中；若上 DFlash2 须关注重复加载。
- **1M + MTP 硬约束**（二手聚合，待本机验证）：1M 下开 MTP 触发 `failed to allocate compute buffers`，须 q4_0 KV 且关 MTP；当前 512K + q8_0 + MTP 安全档不变。
- **MTP n-max1 边界**：CyberQ（12-04）16GB 卡 n=3 接受率约 37%、长文反慢，n=1 为 76–82%；本机 n-max1 / 84.86% 处上沿，维持不变，A4「改 2」仍需面板 A/B。llamaperf 同硬件实测 Vulkan decode 21.7 > ROCm 16.9，佐证保留 Vulkan RADV 栈。
- **本机 fork 开关核验**：`--help` 实测 `-lm` / `-lzm` / `--ngram-on-disk` / `-mp` / `--moe-cache-mib` / `draft-dflash/draft-dspark` 均存在但未启用；PLE 卸载 (`-ot per_layer_token_embd=CPU`) 列 P2 评估，须先确认 Engram 布局。
- **新档性能**：12-08 decode 62.57 / MTP 85.25%；12-09 decode 69.32 / MTP 84.86%；VRAM 44%，进程 12-06 起未重启；均落噪声带，不 declare 提升/回归。上游 b13053 → b13082，落后约 2258 build。

### 2026-12-10 ~ 12-11 新增

- **★ #33170 首个直接命中本机路径的上游修复（P1 backport）**：b13120（12-09 merged）的 `topk_moe` 专家选择改用编译期界，`probs[]`/`selection_probs[]` 留寄存器避免 spill、非法项预置 `-INFINITY`。作者微基准 Radeon iGPU 160/288/384 experts 耗时 −19.1%/−11.9%/−13.6%（`test-backend-ops`，负值为提速）。本机 `git log --all --grep='33170\|-INFINITY'` 零命中、fork HEAD `75147a27e` 未含；本机正是 Vulkan + A3B MoE。执行路径：独立 worktree cherry-pick `1352b6e5` → `cmake --build build-moe` → 同 prompt A/B → `test-backend-ops test -o TOPK_MOE -b Vulkan0`；**微基准倍数不外推 gfx1151，未 A/B 通过不得切生产二进制，禁整包升级**。上游 b13120 → b13146，落后约 2290 build。
- **PR #34174（open）`LLAMA_KV_MMAP_DIR`**：q8_0 KV 下 10.9 KB/token 的 QSA K/V 移 host mmap，约 5× ctx/GB VRAM。本机 512K + q8_0 在 96 GiB 池内无压力，当前无收益；未来 1M 设备内存不足时优于「q4_0 KV + 关 MTP」，禁提前改配置。
- **★ PR #34330 XDNA2 NPU 后端（open，P1 观察）**：本机 `/dev/accel/accel0` 存在、`amdxdna` 已加载且被 `amd_pmf`/`gpu_sched` 引用、8219 flm 在用 → 硬件 + 驱动已就绪；但 PR 默认 `GGML_XDNA=OFF`、仅覆盖 bfp16/Q6_K/Q8_0 与 MoE，本机 Q4_K-Medium + Vulkan 当前不可套。待合并且出现 Q4_K/Vulkan 混合证据再评估，禁改启动参数。
- **DFlash2 先验按采样档重标定（gufo 一手，方法可借鉴）**：gufo 12-09 以默认采样重测，Qwen4 C1 +7.9%、greedy 不变，「采样温度减半」被否决（−4.0%）。gufo 为 ROCm 独立引擎、数字不外推，但「先验必须按实际采样档重测」适用于本机未来 DFlash2 上机评估（draft 权重仍零命中）。
- **新档性能**：12-10 decode 61.05（短 n64）/ 64.72（长 n128）、MTP 84.71%；12-11 decode 66.79（短 n64）、MTP 84.70%；VRAM 约 44.5 GiB / 96，进程 PID 641187 自 12-06 起未重启；均落 60–88 噪声带，**不 declare 提升/回归**。prefill 4096 基线仍缺，A2 为 P0。

### 2026-12-12 ~ 12-14 新增（草稿头切换 + 输出质量 P0）

- **★ 草稿头切换为 `mtp-b-em-iq4nl-outq4k.gguf`（1140 MB，12-13 02:22 起在线）**：在自量化 Q4_K_M（1394 MB）基础上把 `token_embd` 从 Q8_0 降到 **IQ4_NL**（与主模型 P1Q5dense 同类型），省 254 MB 常驻显存。该张量在 MTP 里只对草稿 token 做行查表（每步 1 行 8 KB），**不占带宽**；草稿每步真实流量 844 MB（占 decode 单步 3353 MB 的 25%）。五变体实测：基线中位 65.28 → emb→IQ4_NL 64.93（−0.5%，噪声内）、output→Q6_K 62.84（−3.7%）、output→Q2_K+exps Q3_K 63.30（−3.1%）→ **升降两向全负，Q4_K_M 是 Vulkan 局部最优，唯一可采纳 = token_embd→IQ4_NL**。切换后实测 decode 中位 64.74（vs 65.28，−0.8%）、P1 命中率 0.8503（vs 0.8317，+1.9pp）、mean len 1.836，均在噪声内。c/d/e 三变体（IQ4_NL out Q6_K / Q8 out Q2_K exps Q3_K / IQ4_NL out Q4_K exps Q4_0）全部慢于基线，**勿用**。回滚 = 把 `start.sh` 的 `DRAFT` 换回 `mtp-Qwen4-35B-A3B-Q4_K_M.gguf`。来源：本机 `tools/exp-mtp-depth.py`、`tools/bench-decode.py` 实测。
- **★★ nextn（MTP）有效深度 = 3（推翻 12-12 的「深度 2 断崖」）**：2183 步实测条件命中率 P1 **0.779** / P2 **0.387** / P3 **0.102** / P4 0.023 / P5+ ≈0，**平滑指数衰减非断崖**；温度无关（greedy 差 <2%）、n-max 无关（n2 与 n8 差 <1%，证伪 growing-KV 状态污染）。任务跨度大：枚举 1.000/0.842/0.181、数学 0.973/0.476、代码 0.838/0.433、技术 0.739/0.343、叙事 0.480/0.097。旧 `(1.000, 0.000×7)` 作废（只 16 步 + 旧分母把 `n_draft_verif_steps` 当每位置分母）。正解口径 `cond per pos = accepted[i]/verified[i]`，server 侧已加 `n_verified_per_pos` 输出 `verified=(...)`。
- **★★ 树状 MTP 否决（理由更新）**：取不成立的上界假设（深度 2 覆盖从 0.387 抬到 0.78），产出 +33%、成本 +2k，k（draft 一次前向 = k 个 target token）= 0.33~0.88 → 端到端 **−9%~+7%，期望≈0**，不抵 800–1200 行 mask 改动。实测草稿数 ×4（n2→n8）mean len 只 2.25→2.39（+6%）、速度掉 **3.1×**。
- **★ 草稿精度不影响输出内容（结构性质）**：`common/sampling.cpp:705` `common_sampler_sample_and_accept_n` 每个 token 都取自 **target** 的 `common_sampler_sample(ctx_tgt)`；草稿 token 只决定「是否继续验证链」，不一致即用 target 采样值替代并截断。开 dists 走 `:735` 残差采样数学严格无偏。**两条路径输出都 = target 采样序列 → 草稿权重只换速度不换质量**，唯一副作用接受率↓→加速比↓。
- **★★ issue #34491：同硬件同模型族输出 KLD 4×（MTP 质量核对升级 P0）**：395/gfx1151 上 Qwen4-35B `UD-Q6_K_XL` CPU vs Vulkan KLD 0.0325 vs Qwen3.6 的 0.0080；CPU vs CPU 双构建 0.0316 → 非 Vulkan 数学 bug，疑 **MoE router top-k 边界敏感性**（FP32 累加顺序翻转专家路由，他人推测未定论）。症状：greedy 首段一致后漂移、语法错、句中混入 CJK/西里尔/杜撰词。本机同款硬件 + Qwen4 系列 + MTP n1，**必须人工核对中英文输出**（`docs/2026-12-14-daily-report.md` 第五节命令），不可仅凭 t/s 判定。**风险引用 llama.cpp #27950 经 API 核实 Not Found、无法溯源，作废**。
- **★ backend_sampling：请求期字段，本机验证无效**：`params.sampling.backend_sampling` 在 `server-schema.cpp:187` 注册为 completion 请求字段、`server-context.cpp:1862` 从 `task.params` 读（`n_probs>0` 自动禁用）→ 单请求可 A/B、无需重启；`params.draft.backend_sampling` 启动期锁定（本机无 `-bs` 恒 false）。6 场景 ×6–8 次交替：true vs false 仅 **+0.3~0.8%**（噪声带内）、seed42 输出逐字一致（293 字符）。他人 +18% 来自 RX7800XT + 22 层 CPU MoE 卸载，本机 `-ngl 999` 全驻留不可复现。**保持默认 false，不启用**。
- **长上下文 decode 崩塌：实测确凿但未复现（P0 受控复现）**：12-12 短 prompt 40–67 t/s、14,223 → **2.90 t/s**（降 95%）；12-13 同法 4,314/9,004 token → 67/63 t/s 未复现，三变量同变（换头+重启+prompt 分布）。上游 #33937（Vulkan LIGHTNING_INDEXER 无 fp16 落 CPU）提供候选机制，本机 gfx1151 有 fp16、fork 缺修复，不直接受益。**禁改生产、禁发布结论**，须独立只读 llama-bench 分级复现。
- **★ 上游 b13146 → b13171（+25）**：核心 #33937；#34302 rpc qwen4exp custom op 崩溃修复、#33440 CPU RVV F16/F8 dot 均不命中。PR #33745 Vulkan 融合 MoE kernel（他人 RTX5090 Qwen3.6-35B +8.1%、8 MoE 几何均值 +5.6%）本机 fork `git log --grep` 零命中，P1 观察、5090 数据不外推 iGPU。fork HEAD 仍 `75147a27e`（10-24），落后约 2295 build。
- **ngram-cache 四档 A/B 结论（12-14，已固化进 `start.sh`）**：cache 0 / 144 / 576 MiB、direct vs buffered 全部落噪声带（prefill ±1.5%、decode ±5%），随机读被计算完全掩盖，1.3% 覆盖率下缓存是纯冗余 → **默认取 0 省 host RAM**。注意该参数只取 2 的幂档（`n_slots=2^floor(log2(cache/72B))`，`llama-ple-disk.cpp:96-101`），设 256 实际只拿 144 MiB。
- **decode 与 MTP 基线**：12-12 中位 59.95 / 12-13 71.14（换头+重启）/ 12-14 **68.55** t/s，落噪声带不判回归；MTP 84.4% → 83.12%（换头清零）→ 84.42%（启动累计，口径不可横比）。显存约 46.6–46.9 GiB / 96。`start.sh` 已更新为 12-14 版（draft b 头 + ngram-cache 0 + slot-save-path A/B 开关）。

### 2026-12-15 ~ 12-16 新增（prefill 基线闭合 + 换引擎路线排除）

- **★★ 4096 prefill 基线首度闭合 = 988.98 t/s（12-16 本机现场实测）**：`prompt_n=4101 / n_predict=1 / temp0 / cache_prompt=false`，来源 `/completion.timings.prompt_per_second`。此前自 12-06 切 Qwen4 后 4096/16K/32K prefill 长期标注「A2 仍为 P0、基线缺」，本值仅对当前 draft 头 + 512K ctx 有效，作为长上下文崩塌受控复现的对照基准。旧 Qwen3.6 期 pp4096 1463.91 ± 22.39 属不同权重，**不可连趋势**；16K/32K 缺口未补。
- **★ llama.cpp vs Ollama 同 GPU 一手（排除换引擎优化）**：RX5700XT/gfx1010/RDNA1/RADV 26.1.6 上 Qwen3.5 9B Q4_K_M decode 51.9 vs 52.0（差 <0.4%）、prefill 523.9 vs 504.6（llama.cpp +3.8%）；Qwen2.5 7B decode 64.5 vs 64.3。来源 <https://kextcache.com/llama-cpp-vs-ollama/>（12-15，WebFetch 一手，非同硬件）。同权重 decode 差 <0.4% → **不把换 Ollama 列为本机优化项**。
- **★ 高级 drafter 是 decode 差距主因之一（他人实测）**：llamaperf Qwen4-35B Q6_K @Strix Halo 48GB / b13070 Vulkan：无 draft 44–45、Q6_K MTP sidecar prose 47 / code 69（单次 74.5）、**Gufo + DFlash2 drafter prose 73 / code 113–119**、19.8K prompt prefill 756 t/s。本机 fork 的 DFlash2 draft 权重零命中（延续 12-08 P1 判定），不外推。AMD 社区 177B Flash-Next UD-IQ4_XS 自定义 HIP fork decode 44–45（MTP draft2 接受 70–77%）vs 无 MTP 26–28、ROCm10 把 pp8192 ~1075→~1215 t/s → 收益主要在 prefill 且为 HIP 路线，本机 Vulkan 不直接套。
- **★ 12-14 22:49 四项参数变更未归因 `[UNVERIFIED]`**：`--ngram-cache 256→0`（与 gufo #1901「n-gram 表慢存储驻留」方向相反）、新增 `-b 4096` / `--context-shift` / `--cache-idle-slots`；变更动机无记录，decode 67.16（12-15）/ 62.88（12-16）落噪声带，**不据此判增益/回归**，须向操作者核对。
- **上游 b13171 → b13269（+98）→ b13344（+75），落后 2,500+ build**：12-14/15 PR 群（#34730 内嵌 MTP 头跳过警告——本机外挂 `-md` 不受影响；#33830 RDNA4 fp8；#34197/#34104/#34421；#34732 HIP RDNA2；12-15 的 #34837/#34836/#34401/#34832/#32076/#34824/#34267 多为 SYCL/Adreno/CUDA/server）本机 Vulkan gfx1151 **零直接命中**；fork `git log --grep` 对 #33170/#34197/#34104/#34421/#33745/#34730/#33651/#32528/#33937/#34330/#34202/#34398/#34824 全 0 命中，HEAD 仍 `75147a27e`（10-24）。gufo 12-15 `160ac3e3`（GTT 会话状态按 cgroup 计费）对应本机历史 GTT 分歧议题，升级时关注。
- **decode 与 MTP 基线补充**：12-15 中位 **67.16**、12-16 中位 **62.88** t/s（n64 temp0，均落噪声带）；MTP 累计接受率 83.26% / 85.78%（口径窗口不同不可横比），请求级 93.8% 属 32 token 小样本单列；VRAM 45.55 GiB / 96（12-15）；12-14/12-15 两次重启 PID 3726455→108532→3623146。draft 头仍 `mtp-b-em-iq4nl-outq4k.gguf`，n-max 1 不变。

### 2026-12-17 ~ 12-18 新增（v1.2.0 正式版 + PLE 静默劣化 P0）

- **★★ PR #34916：qwen4exp PLE 重叠 head 致静默质量劣化（本机高相关，P0 校验）**：来源 <https://github.com/ggml-org/llama.cpp/pull/34916>（open，12-17）。qwen4exp 加载器将拒绝 PLE（`per_layer_token_embd`）重叠 head 范围。实例：公开 Qwen4-35B-A3B 微调版把 16 个 head 的 `head_vocab_sizes` 全写成 10027008（非素数应为 10000019），bf16 舍入后 head2 与 head3 范围重叠 → **加载成功、能运行、质量静默下降**。本机正用 qwen4exp fork + PLE / n-gram 表 → **必须核对本机 GGUF 的 `head_offsets` 是否素数、fork 加载器是否含 overlap 检查**（`grep -rn "head_offsets\|head_vocab_sizes\|overlap" <fork>/src/llama-model.cpp`）；无检查则记待核验项，**禁止据此改生产参数**。
- **★★ 上游 v1.2.0 正式版（12-16）+ b13385 → b13435（12-17，+50）**：v1.2.0 为 v1.1.1 以来首个稳定版，含 #33963 MoE cache in-graph、#33473 复用 prefill scratch 作 decode cache、#34202 draft/target 共享 buffer、qwen4exp 系列（#33007 QSA K/V row lists、#34164 PLE conv、#34647 Hadamard-fold、#34461 hyper-connection norm 留本层设备、#33702 MTP eh_proj 单 matmul、#33778 MTP hidden 全宽归一化、#29143 d2t draft 词表裁剪）、Vulkan #33170/#33651/#34371/#34104、ggml v1.3.0。b13435 核心为 `--moe-cache-fit`（#34318 系列，cgroup 内存感知 + 借计算 buffer 放大 ubatch + CPU share 规则）——**与第五节已作废的 `--moe-cache-mib` 不同机制，勿混淆**。本机 fork `75147a27e`（10-24）对上述全零命中，落后 2,500+ build；禁整包升级、先备 deb、#32528 + #33651 成对。
- **两条 Vulkan/MTP PR（未落地）**：#35040（open）Vulkan epilogue 替换 MUL_MAT 手工融合（+134/−309，启用 p021/noncontig matvecmul）；#35039（open，Fixes #35004）修共享 meta compute buffer 的 graph reuse 丢失，他人实测 2×RTX3090 Qwen3.8-27B MTP/draft 72→55 t/s 修复后恢复，与 #34202 同主题、本机单 GPU 影响待定。
- **★ MTP 边界新证据（两条同硬件，他人实测）**：llamaperf `382bc728` Strix Halo 128GB / LM Studio UD-Q4_K_XL：**MTP2 优于 off 与 MTP4，MTP4 短文本接受率跌 35%、反低于 off（39.2 vs 42.8 t/s）**；radeon-arena 多引擎对比：llama.cpp Q8_0 单请求 33.0 / UD-Q4_K_M 35.2 t/s，**MTP 草稿头主要帮单用户，32 并发时五组全反降**。本机单用户 n-max1 方向一致；n-max4 明确不取，A4「改 2」仍须受控 A/B + 人工核对。
- **gufo #2115（12-16）96 GiB UMA 诊断与本机一路数一致**：`gufo diagnose` 在 RDNA3.5 检测 `mem_info_vram_total` 正是 103079215104 B（96 GiB），UMA reserve 过高即告警「UMA 设回 512MiB 再按 GTT 建议启动」；本机 UMA 96 GiB 固定路线方向相反，属运维 P1，改布局前必须 deb 备份，禁盲从社区 GTT 176 GiB 路线。另 gufo 12-17 #2122 暴露 Qwen4-35B-A3B traits + HIP 算子实验头（非生产）。
- **社区 boot race 检查（他人实测，可借鉴）**：Level1Techs PRO495 192GB 报告 systemd 早于 amdgpu 初始化时 llama-server 静默全 CPU 跑 24 t/s，解法 `ExecStartPre` 等 `llama-server --list-devices` 出现 Vulkan0。本机 Mesa 26.0.8 + UMA 96GB 路线不同、无此报告，纳入启动前检查备选。
- **decode / MTP / prefill 基线补充**：12-17 中位 **57.10** / 12-18 **59.96** t/s（n64 temp0，进程两次重启 PID 4080205→15160，配置零漂移，噪声带边缘不判回归）；MTP 累计接受率 88.85% / 84.15%（分属两次重启起点，不可横比）；4096 prefill 复测 978.76（pn4601）/ 992.39（pn3101），A2 已闭合但精确 pn=4096 对照仍缺；VRAM 42.63 / 41.17 GiB / 96；12-18 `/props` 的 size/n_params/n_ctx_train 为 null，标「历史值，待核验」。上游 b13385（12-16）→ **b13435**（12-17，+50），落后 2,500+ build，fork HEAD 仍 `75147a27e`（10-24）。质量风险引用 #27950 连续第 2 日 404 作废、仍以 #34491（KLD 4×）替代；任何 n-max≥2 A/B 必须人工核对逐字输出。
- **来源**：`docs/2026-12-17-daily-report.md`、`docs/2026-12-18-daily-report.md`。

## 禁止事项

- 不得启用 `GGML_VK_DENSE_WAVE32`：本 fork 缺 coopmat tile 同步修正，`=1`/`=2` 均产生数值错误与虚高速度；此前「+13.5%」结论已作废。
- 不得用短 prompt 的 `prompt_per_second` 判定 prefill；22 token 样本读出 45 t/s 是固定开销伪值。
- 不得仅凭 `timings.predicted_per_second` 验收内核/量化改动；必须同时跑质量探针。
- 模型权重、量化规则全文、面板配置备份不随本仓库分发。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
