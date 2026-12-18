# 本机大模型运行基线快照（起始 2026-11-06，持续更新至 2026-12-18）

来源：本机每日自动探测（无浏览器、全免登录 API 通道），起始 2026-11-06 05:00 (GMT+8)，随日报滚动修订。
本篇只保留**对部署有复用价值**的部分：实测基线表、参数漂移项、上游动态、优化候选清单、风险项、测速纪律、离线排障。
日报里的一次性条目（当日离线原因、逐条待办编号）已删；逐日明细见同目录 `2026-11-*-daily-report.md`。

> 修订原则：**结论被实测推翻时就地改写作废**，不并列保留两种说法。
> 已作废项：`--moe-cache-mib` 提速（见第五节）、「主 LLM 与渲染器无冲突」（见第八节）、Qwen3.6 期全部 decode / prefill 基线（2026-12-06 主力模型已换，见第十四节）。

---

> **★ 口径切换（2026-12-06）**：主力模型由 `Qwen3.6-35B-A3B-Q5_K_P` 换为 `Qwen4-35B-A3B-abliterated-P1Q5dense`。下文第二节表格为 **Qwen3.6 期历史基线**，不可与新模型数字直接比较；新基线见第十四节与 `models/qwen4-35b-a3b/`。

---

## 一、当日状态（重要：离线是常态而非故障）

| 现象 | 判定 |
|---|---|
| 8080 主推理端口无监听、无 `llama-server` 进程 | **预期行为**：出片前 GPU 仲裁器会暂停 MCSManager 面板的推理实例，渲染结束 `auto_resume` 自动恢复 |
| 18090 docproxy 在线但报 `upstream unreachable: Connection refused` | 上游 8080 被暂停时的正常连带表现 |
| 8000（导播台 API）、8081（localrouter，非推理本体）在线 | 与推理实例生命周期无关 |

**运维结论**：排障时先看「是否正在出片」。出片期间推理端口不通属设计内行为，不要误判为崩溃去重启实例。

---

## 二、Qwen3.6 期运行方案实测基线（历史，2026-11-06 ~ 12-05）

| 项 | 值 | 来源 |
|---|---|---|
| 模型 | `Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf`（Q5_K_M，28 GB，34.66B 参数，MoE 激活 ≈3B） | `/props` + `ps` |
| `n_ctx` / `n_ctx_train` | 262144 / 262144（全量，未截断） | `default_generation_settings` |
| 并发槽位 | `total_slots = 1`（`-np 1`；早期快照曾为 2） | `/props` |
| 模态 | text + vision + video（mmproj f16） | `/props` |
| 投机解码 | `draft-mtp`，`--spec-draft-n-max 2`，MTP head 为 `Q4_K_M` | `/slots[0].params.speculative.types` + `ps` + `/metrics` 三处交叉验证 |
| KV 精度 | `-ctk/-ctv q8_0` | `ps` |
| decode 实测 | **68–88 t/s 区间**（2026-11-18~12-04 连续实测：82.50 / 81.88 / 82.33 / 81.6 / 81.69 / 87.75 / 79.34 / 79.90 / 85.06 / 80.57 / 84.20 / **70.38** / **68.01** / **75.83** / **88.40**；11-18~23 口径 `n_predict=64`、temp 0；11-25 为 `n128`、11-26~12-04 多为 `n64`，**口径不同不可直接比**；短样本抖动 ±5，跨日不 declare 提升。12-03 为进程重启后短窗、12-04 为系统级重启后短窗，配置均零变更，**不 declare 提升/回归**） | 本机实测，`timings.predicted_per_second` |
| MTP 接受率 | 80.6–86.6%（11-18~12-02 实测；11-30 为 85.62%、12-02 为 **86.16%**）；12-03/12-04 短窗为 **68.89% / 87.39%**，分属两次重启后的不同起点，**不并入趋势** | `/metrics` |
| 二进制 | b10824-75147a27e（上游已达 `b12969`，落后 ≈2145 build） | 本机 `/props` + releases API |
| 监听地址 | `0.0.0.0`（连续 56+ 日未收窄；8080 已加 `--api-key-file`，无 key 访问 401） | `ps` |
| prefill 基线（12-01 闭合） | **pp4096 1463.91 ± 22.39 t/s**（复测 1438.09 ± 13.39），`llama-bench -p4096 -n0 -r3 -ngl99 -ctk/-ctv q8_0 -b4096 -ub1024 -fa on`；`-fa off`/`-ub 2048` 与常驻实例共存报 `failed to create context`，不构成 A/B | 本机 `llama-bench` |

> 交叉验证方法值得复用：`/slots` 的 `speculative.types`、进程命令行参数、`/metrics` 里的 draft 计数三处若不一致，说明配置没真正生效。

---

## 三、参数漂移核查（config.json vs 旧记录）

出片侧配置与文档记录不一致时，**一律以 `config.json` 当日实际值为准**，并把旧记录作废。

| 项 | 旧记录 | 当日实际 | 判定 |
|---|---|---|---|
| 画布分辨率 | 576×1024 | `render 800×448`、`master 1920×1080`、`image 1024×576` | 旧记录过期 |
| `render.steps` | 20 | **12** | 低于社区质量档共识（20–30），建议回滚 20 |
| `cfg_scale` | 1.0（draft 档） | 1.0 | 一致 |
| `lora_scale` | draft 档须走环境变量 | `render.lora_scale = 0.0` + `SDCPP_LORA_SCALE=1.0` | 一致（config 内改 LoRA 无效是已知坑） |
| `SDCPP_EXTRA_ARGS` | `--vae-tiling` | `--vae-tiling` | 一致 |
| 仲裁器 `need_gib` | 64 | 64，`auto_resume=true` | 一致 |
| 附加核实 | — | sampler `res_multistep`、scheduler `simple`、fps 24、母版 libx264/crf18/veryfast、音频 `loudnorm I=-16:TP=-1.5:LRA=11` + 44100 Hz | 与质检修复结论一致 |

**字段探针纪律（11-25 修正）**：判定「某字段缺失」前必须先核对字段实际路径与拼写 —— 11-24 日报记「cfg 字段缺失」，11-25 复核发现 `cfg_scale=1.0` 实际存在且值正确（蒸馏模型保持 1.0），属探查脚本字段路径写错导致的误报。

**MiniMax-H3 参数社区共识**（用于校准，非本机实测）：

- 质量档：steps **20–30**、CFG 3–7
- 低显存 / ComfyUI 档：steps 14、CFG 5.0、736×416、8 帧
- Turbo LoRA（draft 档）：steps **4–8**、CFG 1.0–7.0、LoRA 权重 0.7–1.0 → 本机「4 步 + LoRA 1.0」获社区背书
- block cache / 上下文帧数 1–4 可降显存

---

## 四、现状 vs 社区同硬件最优（差距表）

| 维度 | 本机现状 | 社区同硬件参考 | 差距 / 动作 |
|---|---|---|---|
| decode（35B-A3B MoE） | **68–88 t/s 区间**（2026-11-18~12-04，MTP n=2；11-30 中位 84.20、12-04 中位 88.40 为上沿、12-03 为 75.83） | 同硬件 Gufo ROCm10.1 35B-A3B **81.9 t/s**（getrigbase），本机基本持平；同模型 Q4_K_M + MTP 93 t/s（同硬件 Vulkan）；无 MTP 62 t/s | 已第一梯队；`--moe-cache-mib` 在 `-ngl 999` 下被自动禁用，**该候选作废**；同硬件证据 n=3/4 更慢，**维持 n=2** |
| prefill | **pp4096 1463.91 ± 22.39 t/s**（12-01 `llama-bench` 闭合；HTTP 短样本仍无效） | pp512 414（27B Q4）；同硬件 Vulkan 16k 633 / 32k 578 / 64k 491（kblip，他人实测） | 4K 已有有效基线；**16K/32K/64K 长上下文缺口未补**，须先暂停常驻实例再测；跨上下文不可横比 |
| 上下文 | 262144 全量 | 社区多默认 128k 规避长 prefill；**实测长窗口会吃掉大部分 MTP 收益（空窗 3.1× → 256K 1.15×）** | 本机满配，长会话下需单测 MTP on/off |
| KV cache | q8_0 | 上游有 Vulkan Q4_0 KV fast path（未合并进本机 build）；AMD 侧 #31234（HIP FATTN q4_0/q8_0 KV）未落地 | 可 cherry-pick |
| MTP 加速 | n-max 2，接受率 80.6–86.6%（稳态；12-03/12-04 重启后短窗 68.89% / 87.39% 不并入趋势） | n=2→73.0 / n=3→76.0 / n=4→77.7 / n=5→74.7 t/s（M2 Ultra 同模型）；同硬件 n=2 保留 71%、n=3/4 更慢（getrigbase）；**采样器必须与 drafter 对齐**，否则接受率 59.6%→45.7% 且墙钟慢 2.8× | **维持 n-max 2**，提 n-max 需 A/B 质量人核；JSON 转义只打崩 ngram-mod（79%→10.9%），native MTP 不受影响；**#27950 的 fix 已落地本机，见第七节** |
| 上游版本 | b10824（12-04 落后 **2145** build） | b12969（12-03 19:27Z，核心 `model: qwen4 (#33626)`，9 文件、未触及 Vulkan 与量化类型）；v1.1.0 已弃用 `llama_batch`、MoE cache 移出 graph | 定制 fork **不可整包替换**，只做 cherry-pick 评估；#33626 不含 Vulkan kernel / 私有 type 101，离线 Flash-Next 不会自动可用；先备 mesa deb |
| 驱动栈 | Mesa 26.0.8 **钉死 + apt-mark hold** | 新版本可用但曾致 Vulkan 全崩 | 稳定性优先，刻意不跟 |
| 出片 steps | 12 | 20–30 | 回滚 20 |

---

## 五、可立即执行的优化候选（含代价）

### 改启动参数即可（经面板重启实例，禁止裸跑二进制）

```bash
# 【P0，2026-11-18 新增】让 glibc malloc 走 huge pages：零代码、零 root、无需改任何 llama flag
#   前置：glibc >= 2.35（本机 2.43 ✅）、THP 含 madvise（本机 `always [madvise] never` ✅）
GLIBC_TUNABLES=glibc.malloc.hugetlb=1 <原启动命令，参数不变>
#   验证生效（非 0 才算生效）：
grep AnonHugePages /proc/$(pidof -s llama-server)/smaps_rollup
#   他人实测：H100 tool-calling +21% RPS / 首 token +22%；L4 +6.5%；8B plain chat 无增益；
#   页错误 ~124,000 → ~1,850 次/请求。收益与 GPU 速度正相关，本机 82.5 t/s 档预计中等。
#   ⚠️ 必须交错 A/B（预热 2 次丢弃 → 加/不加各 3 轮交替），分组跑会被温升污染。

# MTP draft 数从 2 提到 3（社区 n=3 拐点，但接受率 86%→78%、PP 掉约 17% + 质量人核）
--spec-draft-n-max 3

# 收窄监听地址（长期 0.0.0.0 属暴露面）
--host 127.0.0.1
```

> ⚠️ **`--moe-cache-mib 8192` 已被判定作废（2026-11-16）**，别再照抄。
> 机制：缓存只服务于**留在主机内存**的专家权重，必须配合 `-cmoe` / `-ncmoe` / `-ot` 让部分专家层不上显存，
> 且只对 **≤32 token batch（decode）**生效；`-ngl 999` 全 offload 时"没有任何层的专家留在主机内存"，
> llama.cpp 会**警告并自动禁用缓存**。要做就必须先搭 A/B（A 组全 offload 基线 / B 组用 `-ncmoe` 留层后再开缓存），
> 且作者在 RTX 5090 上的 2.2×、双卡测试者反而变慢 —— **不可跨硬件外推**。

### 出片侧

```bash
# 回到社区质量档基线（编辑出片工作台 config.json）
# render.steps: 12 -> 20
```

### 需要重启或重建

```bash
# 升级 llama.cpp 前先备份 Vulkan 驱动包（升级破坏 Radv 是高频事故）
apt-get download mesa-vulkan-drivers libgl1-mesa-dri libglx-mesa0 libegl-mesa0 mesa-libgallium libgbm1

# fork 分支重建（上游 master 不认私有量化类型）
cd $HOME/llama-qwen4exp-rocmfpx && git pull && cmake --build build-vk4 --target llama-server -j16

# Mesa 维持 apt-mark hold，任何系统级升级后先 vulkaninfo 验证再上生产
```

> `--mlock --no-mmap` + tmpfs 承载模型可把写放大从 6:1 降到 1:1，但前提是 tmpfs 容量 ≥ 模型体积，host RAM 不足时不可用。

---

## 六、风险清单

| 等级 | 风险 | 处置 |
|---|---|---|
| 高 | **MTP 输出质量**：接受率回落（85.8% → 77.1%）；社区实测采样器与 drafter 不一致时接受率 59.6%→45.7%、墙钟耗时 2.8× | 保持 `--temperature 0.0` + `--spec-draft-p-min 0.0` 对齐 drafter；提 n-max 后必须人核输出 |
| 中 | 8080 离线被误判为崩溃 | 先确认是否在出片；仲裁器 `auto_resume` 会在渲染结束后恢复 |
| 中 | 上游 HIP MoE prefill 回退 15–50% | 升级前在长 prefill 场景做对照，避免引入回退 |
| 低 | Vulkan 驱动栈漂移 | Mesa 26.0.8 钉死有效，26.2.x 曾致 Vulkan 全崩；升级前备 deb + `vulkaninfo` |

---

## 七、社区结论采纳原则（怎么读别人的数字）

| 结论 | 原文要点 | 本机怎么用 |
|---|---|---|
| MTP 数并非越大越好 | 某 Strix Halo 128 GB 实测 n=5 最佳、MTP 带来 2.3–3.1×；`--temperature 0.0` 时接受率 59.6%，官方采样降到 45.7% | 取「采样器对齐 drafter」这条方法论，不取绝对值 |
| n-gram 表不占权重 | 176B 模型里有 51B 是 n-gram 查表（非权重），故 85 GB 量化可在 64 GB 机器上以 36 t/s 跑，表常驻 SSD | 解释了 Flash-Next 的 `--ngram-on-disk` 收益来源 |
| 自动 fit 会误分配 | llama.cpp 自动 fit 在超大模型上会误分配导致 OOM，须 `-fit off` | 加载 Flash-Next 类超大模型时必填 |
| 同硬件 27B Vulkan 横评 | Q4_K_M 16.8 / Q6_K 14.2 / Q8_0 11.3 t/s | 仅作旁证，与 MoE 35B-A3B 不可比 |
| 低可信度内容 | 有文称 176B 模型 BF16 仅 8.6 GB，与体量严重矛盾 | `[UNVERIFIED]`，只采信其中可独立验证的部分（如「Vulkan 后端须自行编译」） |
| 「MoE 投机陷阱」-60% | 35B-A3B UD-Q4 无 draft 43.1 t/s，加 1.5B **独立 draft 模型**降到 17.5 t/s，归因「专家加载税」 | **不适用于内嵌 MTP**：本机 draft 是主模型自带的 MTP heads（`-md` 只加载 heads），实测 80–88 t/s。该文的结论边界是「独立 draft 模型 + 专家模型」组合，**不要拿来否定 MTP** |
| 判断「上游 PR 是否已在本机」 | — | **禁用 `git merge-base --is-ancestor <PR号> HEAD`**（PR 号不是 git 对象，报 `Not a valid object name` 且失败分支常被 `if` 静默吞掉）。正解：`git log --oneline --all --grep='<PR号>' -i`。据此核实 **`#27950` 已落地**：fork commit `a515d6093`（2026-10-12）cherry-pick 上游 #27694，说明含 `Fixes #27950`；历史「未解」作废。11-24 新增 AMD 强相关项 #32839 / #31234 / #32936 未落地 |

> 通用纪律：任何外部速度数字先核对**模型量级、量化格式、窗口长度、后端**四要素，缺一项不得直接与本站基线比较。

---

## 八、测速纪律：并发渲染会污染一切数字（2026-11-15 实测）

| 指标 | 空闲态基准 | 渲染并发窗口内 | 幅度 |
|---|---|---|---|
| decode | 72.41 t/s（11-04，temp0） | **17.28 t/s** | **-76%** |
| prefill | ~400 t/s（09-24） | 621 t/s（4001 tok / 6.44 s） | 数值反而更高，**同样不可用** |

根因：`gpu_arbiter` 对 image 档（800×448 / 20 步）判定在预算内，**不会暂停 llama**，
于是主 LLM 与 sd.cpp 在同一 GPU 后端上硬争抢。端口层面确实"无冲突"，**负载层面冲突极严重**。

**三条铁律**：

1. 测速前先 `pgrep -c sd-cli`，**返回非 0 则本次数字全部作废**，不做解释性辩护。
2. prefill 在争用下会"看起来更快"，单次测量完全不可信 → 必须多次均值 + 方差，且与无干扰对照跑。
3. 要保主 LLM 响应质量，要么提高 `arbiter.need_gib` 让 image 档也触发暂停，要么错峰调度渲染。

> 反过来说：**旧文档里"主 LLM 与渲染器无冲突"的表述只在空闲态成立**，已在本条作废。

---

## 九、离线排障：三种"不通"必须分清（2026-11-16）

| 现象组合 | 判定 | 处置 |
|---|---|---|
| 8080 不通 + 有渲染进程 + 显存占用高 | 仲裁器**按设计**暂停了推理实例 | 等渲染结束 `auto_resume`，**不要重启** |
| 8080 不通 + 无渲染进程 + **显存占用 0%** | **实例根本没被拉起**（非崩溃、非争用） | 经面板 API 拉起实例，别去翻崩溃栈 |
| 8080 通但 18090 报 `upstream unreachable` | 代理与模型是**独立进程**，一个通 ≠ 另一个通 | 先修 8080 再验 18090 |

**端口指纹**（根路径 404 不等于服务坏了）：

| 端口 | 身份 | 健康形态 |
|---|---|---|
| 8080 | llama-server 真模型 | `/props`、`/v1/models` 返回正常 JSON |
| 18090 | docproxy 代理 | `{"status":"ok","proxy":"docproxy","mode":"passthrough",...}` |
| 8219 | flm NPU 微服务（翻译/ASR/embedding） | 根路径 404 属正常 |
| 8000 | 导播台 API（FastAPI） | 根路径 404 `{"detail":"Not Found"}` 属正常 |
| 8081 | localrouter 路由层 | 根路径 404 属正常 |
| 5173 | 导播台前端 | HTTP 200 |
| 8188 | ComfyUI（已弃用） | 000 无监听 |

> 另一类隐性坑：**MTP 累计接受率跨重启不可比**。`/metrics` 计数器随服务重启归零，
> 比较接受率前先看进程 `lstart`；若当日有重启，前一日的稳态值直接作废。

---

## 十、配置类修复的验证纪律（2026-11-23）

典型复发案例：`comfyui_url` 在某个时间点「已清空」，几天后巡检又发现指回 `127.0.0.1:8188`。

原因不是没改，而是**改完没回读**——写盘失败、被默认值回填、或被另一次配置写入覆盖，都能让改动在无人察觉时消失。

三条纪律：

1. **改完立即回读**，打印关键字段实际值（不是打印「已改为 X」）；
2. **改动前 `cp -a config.json config.json.bak.$(date +%Y%m%d-%H%M%S)`**，备份才允许回滚；
3. **配置类修复与文本类修复分开记账**，配置是「状态」，会漂移，需要每轮巡检复核；文档是「快照」，不需要。

> 同理适用于启动参数：面板改完要从 `ps` 命令行回读一遍，确认新参数真的进了进程。

---

## 十一、2026-11-26 ~ 11-30 增量结论

四条新增判据，均为「推翻旧口径」或「锁定边界」性质：

1. **JSON escaping 只打崩 ngram-mod，native MTP 不受影响**（P0 一手技术原文，Mac Studio M5 Ultra 2400+ runs）：`--spec-type ngram-mod` 在 plain-code 接受率 79% / +56% decode，包装成 JSON tool-call 后降到 **10.9% / 净加速 0%**；native MTP 在 JSON 场景仍 79–82% / +61–63%。根因是 prompt lookup 靠 token ID 字面精确匹配，JSON 转义（`\n`、`\"`、`\\`）打碎公共前缀；MTP 从 hidden states 预测不依赖复制。**本机 `--spec-type draft-mtp` 正确，禁止切 ngram-mod**。边界：strict `json_schema` + low effort 下 DeepSeek MTP 出现过 4096-token whitespace loop，结构化输出仍须人工核对。
2. **MTP 状态字段持续漂移，单一字段判据彻底作废**：`/props.speculative.types` 恒为 `"none"`；`/slots[0].speculative` 为 bool；`params.speculative` 字段在 11-26 消失、11-27 又出现、11-29 再缺失。固定判据 = `ps` 的 `--spec-type draft-mtp -md ...MTP-ONLY...` + `/metrics` 非零计数，两处交叉。
3. **MoE cache 是「省内存」不是「提速」**（#33248 draft + FLE 论文双证据）：M3 Pro Q6_K 磁盘 host cache 使 42.37 → 18–23 t/s（RSS 21.39→10.10 GiB）；FLE 的 n-gram drafting / expert prefetch 均为负结果。**A1 候选择弃，禁止把加缓存等同提速**。
4. **prefill 短板有对标方向了**（P2 同硬件 kblip）：Strix Halo Vulkan pp 修复后 vs ROCm —— 16k 633/346、32k 578/213、64k 491/117 t/s；depth 0 时 ROCm 略胜。支持本机维持 Vulkan RADV 栈，A2 补测仍用固定 `llama-bench -p 4096 -n 0`。

**口径纪律补充**：11-26~30 的 decode 多为 `n64`（与 11-25 的 `n128` 不同），短样本抖动 ±5 t/s；79.90 / 85.06 / 80.57 / 84.20 四个中位数的差异全部归为条件抖动，**不做趋势判断、不 declare 提升**。接受率同上（delta 小样本 72.73% 与累计 78.53% 不可混用）。

**上游版本**：v1.1.0（11-26）弃用 `llama_batch`、MoE cache 移出 `llama-graph`、ggml 升 v1.1.1；11-30 上游 b12847，本机落后 ≈2023 build。本机 fork 含 type 101 定制，**整包升级路径受阻，只做逐 PR cherry-pick**。`stew675/llama-cpp-rdna-boosts`（HN 446 分）明确支持 gfx1151，但为 HIP/ROCm 补丁集，本机 Vulkan 栈不可直接套用。

---

## 十二、2026-12-01 ~ 12-02 增量结论

三条新判据 + 一条锁定边界：

1. **prefill 基线闭合（A2）**：`llama-bench -p4096` 实测 **1463.91 ± 22.39 t/s**（复测 1438.09 ± 13.39），长期「无有效基线」状态结束。此前引用的 `/metrics` avg 365 与 HTTP 短样本一律作废。16K/32K 仍缺，必须暂停常驻实例后测。
2. **#32224 是 HIP/ROCm 专用，不可照搬**：gfx1151 上 `ub=8` 70.2→92.7 t/s（+32%）已 merged，但本机 Vulkan RADV 栈不适用，`git log --grep` 确认 fork 未落地。#27638（Vulkan/ANV FA 回退）触发条件是 Intel Xe2 缺 coopmat，本机 `KHR_coopmat=1`，无直接影响。
3. **#32528（b12904）为 int8 MMQ 路径优化**：独显实测 pp +3.36~14.69%，本机 Q5_K_M 是否命中 cm1 int8 MMQ 路径未经 A/B，未落地前**不进生产**。上游落后扩大到 ≈2080 build，v1.1.0 破坏 `llama_batch` + 私有 type 101 → 只逐 PR cherry-pick，禁整包升级。
4. **出片侧：时长比分辨率更敏感**（魔搭 AMD 48G 他人实测）：H3 8 步 + Turbo LoRA 263.3 s vs 20 步 618.9 s（省 57.5%）；5 秒→10 秒帧数翻倍使耗时 **4.82×**。本机 4 步 LoRA 5.5× 提速方向一致，但跨平台仅作参数视野；合规预算仍 `576×1024 / 90 帧 / 3.75s`，默认 duration 9.4167 s 偏长。

**口径纪律补充**：12-01 decode 70.38、12-02 decode 68.01 低于此前中位，但进程连续运行未重启、配置零变更，与短样本抖动合并归入 68–88 区间，**不 declare 回归**；MTP 86.16% 与 85.63% 非同一起点，同样不 declare 提升。

---

## 十三、2026-12-03 ~ 12-04 增量结论

四条新判据，重点是**区分事实层级与适用边界**：

1. **重启层级判定优先于进程 PID**：12-04 的 llama PID 变化源于 **系统级重启**（`uptime -s` / `who -b` = 12-03 06:58:54），不是 MCSManager 单独拉起。排障顺序固定为「系统启动时间 → 进程 `lstart` → `/metrics` 起点」；仅看 PID 会把系统重启误记为服务重启，并把 68.89% → 87.39% 的 MTP 接受率变化误读为调优效果。12-03 的 75.83 t/s、12-04 的 88.40 t/s 均为重启后短窗，配置零变更，不 declare 提升/回归。
2. **一手源码核验伪开关**：二手源传播的 `GGML_VK_FA_QTOK_FOLD` 在上游 `ggml/src/ggml-vulkan/` 全部 8 个源/头文件与本机 fork 同目录均零命中 → `[UNVERIFIED]`，禁止写入启动命令。通用规则：环境变量/参数名落地前必须双端 grep 符号名。
3. **上游 qwen4 主线落地 ≠ 本机模型可用**：b12969 的 #33626 改动 9 个文件、未触及 Vulkan 后端与量化类型；本机 fork 的私有 ggml type 101（ROCmFP4）不受覆盖，离线 Flash-Next imatrix-v2 不因此可用。版本差扩大到 b12969 / ≈2145 build，仍只逐 PR cherry-pick。同期 #33221（pool1d subgroup，Intel ANV 实测）与 issue #33326（RDNA3 NVFP4 MoE 专家权重滞留 CPU）均不命中当前 Q5_K 生产配置。
4. **h3-ncnn-vulkan 是同 Vulkan、跨 GPU 的候选，不是本机结论**：README 一手 A/B（RX9060XT / RDNA4）为 1.64×（T2VA）/ 1.81×（FL2VA rough0）于 sd.cpp Vulkan；本机 gfx1151 APU 未安装、未实测，权重 128–206 GB，仅列 P1 A/B 候选，试跑须先暂停 llama 且 rough 3 不得用于成片。详见 `docs/2026-12-04-daily-report.md` 与 `models/minimax-h3/README.md` 的部署边界。

**基线订正**：decode 区间补 75.83 / 88.40；接受率稳态区间不变（短窗值单列）；上游 b12904 → **b12969**、落后 ≈2080 → **≈2145** build；host 未收窄 53+ → **56+ 日**；prefill 基线仍为 pp4096 1463.91 ± 22.39 t/s，16K/32K 缺口未补。

---

## 十四、2026-12-05 ~ 12-07 增量结论（Qwen4 期）

三条方法级判据 + 一次模型切换导致的基线重置：

1. **环境变量必须以合入源码核验**：二手传播 `GGML_VK_FA_QTOK_FOLD=1` 为 #30190 开关 —— 证伪。合入提交 `2f94007cc` 中的真实变量名是 **`GGML_VK_FA_QTOK_FOLD_DISABLE`**（默认开启，变量存在即关闭），本机 fork 全树零命中。规则：环境变量 / 参数名进入启动命令前必须上游 + fork 双端 grep 符号名。
2. **主力模型切换，旧基线全部作废**：Qwen3.6-35B-A3B-Q5_K_P → `Qwen4-35B-A3B-abliterated-P1Q5dense`（56.38B 参数 = 35B 主干 + ~20B PLE + ~2B MTP，33.14 GiB，1M 原生 ctx，来源 `[UNVERIFIED]`）。新基线：12-06 decode **62.35 t/s**（1M，MTP n=1）、12-07 **66.50 t/s**（512K，`--cache-ram 8192` / `--ctx-checkpoints 1` / `--fit off` 三项同时变更，**不 declare 提升**）；MTP 接受率 84.82% → 77.26%（不同窗口，不可连成趋势）。旧 4K prefill 1463.91 t/s 属 Qwen3.6，新模型 4096/16K/32K 全缺，**A2 仍为 P0**。上游 b12995 → b13023 → **b13034**，落后 ≈2210 build；host 未收窄 **59+ 日**。
3. **★ 思考链关闭方式定案**：Qwen4 把正文写进 `reasoning_content`、`content` 为空。实测矩阵：单传 `{"reasoning_effort":"off"}` → **HTTP 500**（`Conflicting thinking settings: enable_thinking=true with reasoning_effort=off`）；`{"chat_template_kwargs":{"enable_thinking":false}}` → **200 且 `reasoning_content=None`**；两者都传 → 200。经 18090 的代理注入可兜底，直连 8080 必须显式注入。12-06 文档中的 `reasoning_effort=off` 直连命令**作废**。
4. **显存反常增长须参数归因**：上下文 1M → 512K 而显存 41.73 → **48.89 GiB**；主要来自 `--cache-ram 4096 → 8192` 的预分配，不能按 KV 尺寸推算。四源交叉判据不变（`props.speculative.types` 恒不可信）。
5. **运维补充**：8219 是 `flm serve hy-mt2-flash`，不是 llama-server；`/var/cache/apt/archives` 无 Mesa deb 备份，须 `apt-get download mesa-vulkan-drivers libgl1-mesa-dri libglx-mesa0 libegl-mesa0 mesa-libgallium libgbm1` 预置。上游 v1.1.x 有 `llama_batch_ext` 破坏性 API 变更且丢失私有 type 101 → **禁整包升级，只逐 PR cherry-pick**。

详见 `docs/2026-12-05-daily-report.md` ~ `docs/2026-12-07-daily-report.md` 与 `models/qwen4-35b-a3b/`。

---

## 十五、2026-12-08 ~ 12-09 增量结论（Qwen4 期）

**基线订正**：decode 区间补 12-08 **62.57** / 12-09 **69.32** t/s（均 n64、temp0、配置零变更，归 60–88 噪声带，不 declare 提升/回归）；MTP 接受率补 85.25% / 84.86%（启动累计，同口径窗口同步增长）；上游 b13034 → b13053 → **b13082**，落后 ≈2210 → **≈2258 build**；host 未收窄延续（12-07 记 59+ 日，按日递增）。新模型 4096/16K/32K prefill 基线仍缺，**A2 仍为 P0**。

1. **★ DFlash2 投机候选（一手核验，未实测）**：lemonade #4293 同硬件 gfx1151 / ROCm b12817 实测，Qwen3.6-35B-A3B-UD-Q4_K_XL + 544 MB Q8_0 draft、`--spec-type draft-dflash --spec-draft-n-max 7` → B=1 decode **34.79 → 84.61–97.1 t/s**（3/3 编码/JSON/死锁测试通过）。本机 fork `--help` 确认支持 `draft-dflash` / `draft-dspark`，但模型目录 `*dflash*` / `*dspark*` **零命中**。两点未验证：draft 头为 Qwen3.6 训练、与 Qwen4 P1Q5dense 兼容性 `[UNVERIFIED]`；实测为 ROCm/HIP 路线，本机 Vulkan RADV 倍数不可外推。列 P1：下载到 `$HOME/models` → 离线 smoke test → A/B，**不进生产**。
2. **★ 上游 RDNA3 RADV prefill 回退：#32528 必须成对 #33651**：#32528（12-01 merged）对所有 `AMD_RDNA3` 开 `cm1 MMQ magic bias`；#33651（open）主张仅在 `eAmdProprietary` 保留，实测 890M pp4096 **526→567（+7.8%）**、780M +3.5~3.7%。本机 fork b10824 早于两者 → **当前不受影响**。规则：**禁止单独 cherry-pick #32528**；未来升级须两者成对带入，升级前后各跑 `llama-bench -p4096 -r3` 对比。
3. **1M ctx + MTP 硬约束**（二手聚合，待本机验证）：1M 下开 MTP 触发 `failed to allocate compute buffers`，须 q4_0 KV 且关 MTP；本机 512K + q8_0 + MTP n-max1 为安全档，**禁止直接把 `-c` 拉 1M 并保持 MTP**。
4. **外部 draft 与内置 MTP 双加载（PR #34129，open）**：加载外部 MTP drafter 时若模型自带 MTP，两者都会加载。当前走内置 `draft-mtp` 不命中；若上 DFlash2 外部 draft 须关注重复加载（本机 fork 无此 PR）。另 PR #34141（Vulkan cm2 尾部整块加载，RTX 5090 pp512 +1.5~15.2%）为 NVIDIA 编译器平台数据，gfx1151 RADV 无数据，P2 观察禁外推。
5. **MTP n-max 1 边界再获佐证**：CyberQ（12-04，二手聚合）16 GB 卡 / 26 层落 CPU，草稿 3 接受率约 37%、长文反慢，草稿 1 接受率 76–82%、temp0 +26%；本机 n-max1 / 84.86% 与上沿一致 → **维持 n-max1，A4「改 2」仍需面板 A/B**，倍数不可跨卡外推。
6. **同硬件路线判断**：llamaperf（12-02，一手）Strix Halo 128GB 实测 Vulkan decode 21.7 vs ROCm 16.9、prefill@32K 308 vs 211 → **佐证保留 Vulkan RADV 栈**；Loom 0.2.0 + dspark 63.2 t/s 为独立引擎，不可与本机 llama.cpp 直接比较。AkitaOnRails（12-04）Qwen4 ROCm UD-IQ4_NL + MTP n2 decode 44.9→65.2 t/s（MTP +40.5%）、32K prefill 974 t/s，与本机 62.57/69.32 量级接近但量化/后端均不同，不作同条件比较。
7. **fork 开关一手核验**：`llama-server --help` 实测存在 `-lm/--load-mode`、`-lzm/--lazy-mode`、`--ngram-on-disk`、`-mp/--model-ple`、`--moe-cache-mib`、`draft-dflash/draft-dspark`，当前均未启用；只用 `--ngram-cache 256` + `--ngram-io-threads 64`。`--load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU` 将 20B PLE 留内存/SSD 列 P2 评估，须先确认 P1Q5dense Engram 布局。
8. **上游批次甄别**：b13053 核心 `#33267`（Vulkan FA split_k / MLA，本机 GQA 收益未知、未落地）；b13082 五个 release 核心全为 Metal/CUDA（`#33999 / #34025 / #33682 / #33990`）+ 平台无关 `#33709`。本机 Vulkan APU 对本批改动无直接收益，继续只逐 PR cherry-pick。
9. 出片侧 h3 配置零漂移（B2/B4/B7/B8/B12 延续），Mesa deb 备份仍缺失、h3-ncnn-vulkan 仍为 P1 未实测候选。

详见 `docs/2026-12-08-daily-report.md`、`docs/2026-12-09-daily-report.md` 与 `models/qwen4-35b-a3b/`。

---

## 十六、2026-12-10 ~ 12-11 增量结论（Qwen4 期）

**基线订正**：decode 补 12-10 短 n64 **61.05** / 长 n128 **64.72**、12-11 短 n64 **66.79** t/s（均 temp0、配置零变更、进程 PID 641187 未重启，归 60–88 噪声带，不 declare 提升/回归）；MTP 接受率补 84.71% / 84.70%（启动累计，同口径窗口同步增长）；上游 b13082 → b13120 → **b13146**，落后 ≈2258 → **≈2290 build**；host 未收窄延续递增（12-07 记 59+ 日）。新模型 4096/16K/32K prefill 基线仍缺，**A2 仍为 P0**。VRAM 约 44.5 GiB / 96（46%）。

1. **★ #33170 是第一条直接命中本机 Vulkan + MoE 路径的上游修复（P1 backport）**：b13120 的 `topk_moe` 专家选择改用编译期界，`probs[]` 留寄存器避免 spill、非法项预置 `-INFINITY`。作者微基准 Radeon iGPU 160/288/384 experts −19.1%/−11.9%/−13.6%。本机 `git log --all --grep='33170\|-INFINITY'` 零命中、fork HEAD `75147a27e` 未含；本机同为 Vulkan + A3B MoE。禁整包升级，**在独立 worktree cherry-pick 1352b6e5 → 重建 → 同 prompt A/B → `test-backend-ops test -o TOPK_MOE -b Vulkan0`**，微基准倍数不外推 gfx1151。
2. **★ PR #34330 XDNA2 NPU 后端：硬件具备、后端缺失（P1 观察）**：`/dev/accel/accel0` 存在、`amdxdna` 已加载且被引用、8219 flm 在用；但 PR open、`GGML_XDNA=OFF` 默认、仅覆盖 bfp16/Q6_K/Q8_0 与 MoE，本机 Q4_K-Medium + Vulkan 当前不可套。待合并且出现 Q4_K/Vulkan 混合证据再评估，禁改启动参数。
3. **PR #34174 `LLAMA_KV_MMAP_DIR`（open）**：q8_0 KV 下 10.9 KB/token 的 QSA K/V 移 host，约 5× ctx/GB VRAM。本机 512K + q8_0 在 96 GiB 池内无压力，当前无收益；未来 1M 设备内存不足时优于「q4_0 KV + 关 MTP」。禁提前改配置。
4. **「先验必须按实际采样档重测」方法（gufo 一手）**：gufo 12-09 提交以默认采样重标定 DFlash2 先验，Qwen4 C1 +7.9%、Flash-Next +1.7~1.8%、greedy 不变，「采样温度减半」被否决（−4.0%）。gufo 为独立 ROCm 引擎、数字不外推，但该方法适用于本机 DFlash2 候选（draft 权重仍零命中）。
5. **MTP n1 与 `-ub 1024` 再获佐证（他人实测）**：16GB 卡扫描 n24 接受率 0.954/70.8 t/s、`moe-cache-mib 2000` 反慢、`-ub 512→1024` prefill +44%；8GB 卡 MTP 外挂 4090 2.9× vs 5060 1.27× → **显存带宽决定 MTP 收益上限**，与本机接受率高但 decode 受带宽限制一致。维持 n-max1、`-ub 1024`，不动 `moe-cache-mib`。
6. **二手 Vulkan 开关须核对适用平台**：b13121 的 128×128 matmul tile 仅 RADV/Vega20（GCN）实测，本机 RDNA3.5（gfx1151）不命中；延续「环境变量/参数名进入启动命令前必须上游 + fork 双端 grep 符号名」纪律。
7. **出片侧 h3 配置零漂移**（B2/B4/B7/B8/B12 延续），Mesa deb 备份仍缺失、h3-ncnn-vulkan 仍 P1 未实测。

详见 `docs/2026-12-10-daily-report.md`、`docs/2026-12-11-daily-report.md` 与 `models/qwen4-35b-a3b/`。

---

## 十七、2026-12-12 ~ 12-14 增量结论（Qwen4 期）

**基线订正**：decode 12-12 中位 59.95（8 次，含冷启动弃用）/ 12-13 中位 71.14（换头+重启，变量不唯一）/ 12-14 中位 **68.55** t/s（3 次，n64 temp0，PID 3726455 未重启），配置零变更、均落 **59.95–71.14 噪声带**，**不判提升/回归**。MTP 接受率 84.4% →（换头清零）83.12% → **84.42%**（均为启动累计，口径窗口不同不可横比；换头后 draft 从 Q4_K_M 换为 `mtp-b-em-iq4nl-outq4k`，1140 MB）。上游 b13146 → **b13171**（+25，12-11），落后约 2290 → **2295 build**；fork HEAD 仍 `75147a27e`（10-24）。VRAM 46.6 / 46.87 GiB / 59%，温度 53–55 °C。host 未收窄延续递增（12-07 记 59+、12-13 记 65+ 日）。4096 prefill 标准基线对新 draft 头**仍缺**，**A2 仍为 P0**。

1. **★ 长上下文 decode 崩塌：实测确凿但未稳定复现（P0 受控复现，禁改生产）**：12-12 同进程测得短 prompt 40.68–66.98、n_prompt=1,778 → 12.70、14,223 → **2.90 t/s**（降 95%）；12-13 同法 1,657/4,314/9,004/3,004 token → 60.73/67.38/62.83/61.71 t/s，**未复现**。变量不唯一（换头+重启+prompt 分布），310k 字符仅 3,004 token 说明重复文本被 tokenizer 高度压缩。上游 #33937（Vulkan LIGHTNING_INDEXER 无 fp16 设备落 CPU）提供候选机制，本机 gfx1151 有 fp16、fork 缺该修复，理论上不直接受益。**判定：单次现象、机制未定论**；须独立只读 llama-bench 分级复现（`-p 128,2048,8192,16384`）后再定论，复现前不改配置、不对外发布结论。
2. **★ issue #34491：同硬件同模型族输出 KLD 4×，MTP 质量核对升级 P0**：395/gfx1151 上 Qwen4-35B `UD-Q6_K_XL` CPU vs Vulkan KLD 0.0325 vs Qwen3.6 的 0.0080；CPU vs CPU 双构建 0.0316 → 非 Vulkan 数学 bug，疑 MoE router top-k 边界敏感（他人推测）。症状：句中混入 CJK/西里尔/英文词、杜撰词、语法错误。本机同款硬件 + Qwen4 系列 + MTP n1，必须做中英文人工核对，不可仅凭 t/s 判定。**风险引用 llama.cpp #27950 经 API 核实 Not Found、无法溯源，作废**；以 #34491 为替代一手证据。
3. **★ backend_sampling 开关：P1 → 已验证无效，不启用**：本机 fork `params.sampling.backend_sampling` 注册为**请求期字段**（`server-schema.cpp:187`、`server-context.cpp:1862`，`n_probs>0` 自动禁用），无需重启；`params.draft.backend_sampling` 启动期锁定（本机无 `-bs`，恒 false）。6 场景 ×6–8 次交替 A/B：true vs false 仅 **+0.3~0.8%**（噪声带内），seed42 输出逐字一致（293 字符）。他人 +18% 场景为 RX7800XT + 22 层 CPU MoE 卸载，本机 `-ngl 999` 全驻留无可卸开销。保持默认 false。
4. **MTP draft 头量化 A/B 方向（他人一手佐证）**：llamaperf f51751c0 @8060S：Q4_K_M + q8_0 KV + **Q8_0 MTP 头 + 2 draft** → 53.9 decode / 626 prefill，「MTP 头 BF16→Q8_0 是最大增益」，3 tokens 反降 35–40。本机自建 `*-em-*` 变体（b=IQ4_NL experts + Q4_K out 在线，c/d/e 未 bench `[UNVERIFIED]`）方向一致但接受率未超昨日头；n-max 维持 1。llamaperf 56a3d4a5（同款 395）：MTP 64K 内无益、128K +4%、256K +12%，佐证长 ctx 下投机收益与后端路径强相关。
5. **上游 #33937 + #34330 + 本机 fork 状态**：#33937（merged 12-10）为 QSA indexer 无 fp16 设备落 CPU 的修复，本机有 fp16 不直接受益、仅作长上下文候选机制；PR #34330 XDNA2 NPU 后端仍 open、默认 OFF、无 Q4_K/Vulkan 覆盖；12-12/13 PR 群（#34489 跨设备 copy 竞态、#34517 OpenCL、#33479 MoE TP、#34350 serve service mode、#34622/29534/34619 等）均不命中本机 Vulkan iGPU。gufo 12-12/13 五连 + kyuz0 12-11 三连（FAST MTP 服务化迭代）为 ROCm/NPU 路线，不直接套用。
6. **PR #33745 Vulkan 融合 MoE kernel**（他人实测 RTX5090 Qwen3.6-35B +8.1%、8 MoE 几何均值 +5.6%）：本机 fork `git log --grep` 零命中，未落地；5090 数据不外推 iGPU，P1 观察。
7. **出片侧 h3 配置连续零漂移**（B2 画幅 800×448/steps12、B4 母版 1920×1080、B7 `.env` 生效范围、B8 ComfyUI 8188 无监听、B12 llm.model 不同步、B13 api_key 占位 + Mesa deb 备份缺失均延续）；`out_range=tv`、draft LoRA `SDCPP_LORA_SCALE=1.0`、每段 sd-cli 重载 ~40 GiB / 2.5 min 固定开销为真绿项。ncnn-vulkan 仍 P1 未实测、不进生产。

详见 `docs/2026-12-12-daily-report.md`、`docs/2026-12-13-daily-report.md`、`docs/2026-12-14-daily-report.md` 与 `models/qwen4-35b-a3b/`。

---

## 十八、2026-12-15 ~ 12-16 增量结论（Qwen4 期）

**基线订正**：decode 12-15 中位 **67.16**（4 次 n64 temp0，取后 3 次）/ 12-16 中位 **62.88**（3 次 n64 temp0），均落 **59.95–71.14 噪声带**，不判提升/回归（12-16 −6.4% 系重启后负载/采样噪声，配置零漂移）。MTP 累计接受率 12-15 **83.26%** / 12-16 **85.78%**（启动累计，口径窗口不同不可横比；请求级 93.8% 属 32 token 小样本，单列不并表）。上游 b13171 → **b13269**（+98，12-14）→ **b13344**（+75，12-15），落后约 2295 → **2,500+ build**；fork HEAD 仍 `75147a27e`（10-24）。VRAM 45.55 GiB / 96（47.4%，12-15）；进程 12-14 22:49 重启 PID 3726455→108532，12-15 再重启→3623146。host 未收窄延续递增（12-13 记 65+ 日、12-15 记 66+ 日）。**4096 prefill 基线首度闭合：988.98 t/s（prompt_n=4101，12-16 现场实测，A2 从 P0 转已闭合）**；旧 Qwen3.6 期 pp4096 1463.91 属不同权重不可连趋势；16K/32K 缺口未补。

1. **★★ A2 空基线闭合**：12-16 现场 `prompt_n=4101 / n_predict=1 / temp0 / cache_prompt=false` 得 988.98 t/s。此前自 12-06 切 Qwen4 后 4096/16K/32K 长期缺口，本值仅对当前 draft 头 + 512K ctx 有效，用于长上下文崩塌受控复现的对照基准。
2. **★ 12-14 22:49 四项参数变更，动机未记录 `[UNVERIFIED]`**：`--ngram-cache 256→0`、新增 `-b 4096`、`--context-shift`、`--cache-idle-slots`；同日 gufo `de9691c7`（#1901）反方向让 n-gram 表慢存储驻留。变更不可归因，不据 decode 数字判增益/回归，须向操作者核对。
3. **★ llama.cpp vs Ollama 同 GPU 一手（排除换引擎路线）**：RX5700XT/RDNA1/RADV 26.1.6 上 Qwen3.5 9B Q4_K_M decode 51.9 vs 52.0（差 <0.4%）、prefill 523.9 vs 504.6（llama.cpp +3.8%）；Qwen2.5 7B decode 64.5 vs 64.3。<https://kextcache.com/llama-cpp-vs-ollama/>（12-15，WebFetch 一手）。非同硬件，但同权重 decode 差 <0.4% → **不把换 Ollama 列为优化项**。
4. **★ 高级 drafter 是 decode 差距主因之一**：llamaperf Qwen4-35B Q6_K @Strix Halo 48GB / b13070：无 draft 44–45、Q6_K MTP sidecar code 69–74.5、**Gufo + DFlash2 drafter code 113–119**、19.8K prefill 756 t/s。本机 fork 无 DFlash2 权重（零命中），不外推；与 12-10 的 DFlash2 P1 候选判定一致。AMD 社区 177B Flash-Next UD-IQ4_XS 自定义 HIP fork decode 44–45（MTP draft2 接受 70–77%）vs 无 MTP 26–28、ROCm10 把 pp8192 ~1075→~1215 t/s → 收益主要在 prefill 且为 HIP 路线，本机 Vulkan 不直接套。
5. **上游 12-14/15 命中核查**：PR #34730（内嵌 MTP 头跳过警告，本机 draft 为外挂 `-md` 不受影响）、Vulkan 群 #33830（RDNA4 fp8）、#34197/#34104/#34421（本机 Q4_K 不命中）、#34732（HIP RDNA2）、12-15 群 #34837/#34836/#34401/#34832/#32076/#34824/#34267（SYCL/Adreno/CUDA/server）**本机零直接命中**；fork `git log --grep` 对 #33170/#34197/#34104/#34421/#33745/#34730/#33651/#32528/#33937/#34330/#34202/#34398/#34824 全 0 命中。gufo 12-15 `160ac3e3`（GTT 会话按 cgroup 计费）对应本机历史 GTT 分歧议题，升级时关注。
6. **出片侧 h3 连续零漂移**：config mtime 仍 11-19；B2 steps=12/800×448、B4 母版横屏、B7 `.env` 仅面板生效、B8 ComfyUI 8188 无监听、B12 llm.model 旧名、B13 api_key 空、Mesa deb 备份缺失均延续；本机走 C++ sd-cli 路线（build-vk6 无）。ncnn-vulkan（1.64–1.81×，rough-mode K/V 复用）本机未装未测、禁进生产；P2 旁证 EVO-X3 ComfyUI+ROCm 1344×768/8 steps/99.5GB 组件与本机路线不同，仅作旁证。
7. **风险引用状态**：llama.cpp #27950 经 API 核实 Not Found（作废，延续）；替代一手仍为 #34491（KLD 4×，MTP 质量核对 P0），任何 n-max≥2 A/B 必须人工核对逐字输出。

详见 `docs/2026-12-15-daily-report.md`、`docs/2026-12-16-daily-report.md` 与 `models/qwen4-35b-a3b/`。

---

## 十九、2026-12-17 ~ 12-18 增量结论（Qwen4 期）

**基线订正**：decode 12-17 中位 **57.10** / 12-18 中位 **59.96** t/s（均 n64 temp0，各 3 次，进程两次重启 PID 4080205→15160，配置零漂移、落 59.95–71.14 噪声带边缘，**不判回归**）；MTP 累计接受率 12-17 **88.85%** / 12-18 **84.15%**（分属两次重启的不同起点，**不可横比**）；上游 b13171 → b13269 → b13344 → **b13385**（12-16）→ **b13435**（12-17T19:03Z，+50），落后约 2,500+ build；fork HEAD 仍 `75147a27e`（10-24）。VRAM 42.63 / 41.17 GiB / 96（44.4% / 42.88%），GPU 44–47°C。host 未收窄延续递增（12-15 记 66+ 日、12-17 记 67+、12-18 记 68+ 日）。4096 prefill 复测稳定：12-17 **978.76**（pn4601）/ 12-18 **992.39**（pn3101），A2 已闭合但精确 pn=4096 对照仍缺。12-18 `/props` 的 size/n_params/n_ctx_train 为 null，标「历史值，待核验」。

1. **★★ 上游 v1.2.0 正式版发布（12-16）+ PLE 静默劣化风险 P0**：v1.2.0 为 v1.1.1 以来首个稳定版，含 #33963 MoE cache in-graph、#34202 draft/target 共享 buffer、qwen4exp 系列（#33007/#34164/#34647/#34461/#33702/#33778/#29143）、Vulkan #33170/#33651/#34371/#34104，ggml v1.3.0；本机 fork `75147a27e` 对上述全零命中。**PR #34916（open，12-17）**：qwen4exp PLE（`per_layer_token_embd`）重叠 head 范围致「加载成功、运行、质量静默下降」——公开微调版把 16 head 的 `head_vocab_sizes` 写成非素数 10027008，bf16 舍入后 head 范围重叠。本机正用 qwen4exp fork + PLE / n-gram 表 → **高相关 P0 校验**：核对本机 GGUF `head_offsets` 是否素数、fork 是否含 overlap 检查；无则记待核验，禁改生产。
2. **★ 两条 Vulkan/MTP PR 未落地**：#35040（open）Vulkan epilogue 替换 MUL_MAT 手工融合（+134/−309），启用 p021/noncontig matvecmul；#35039（open，Fixes #35004）修共享 meta compute buffer graph reuse 丢失，他人实测 2×RTX3090 Qwen3.8-27B MTP 72→55 t/s 修复后恢复，与 #34202 同主题、本机单 GPU 影响待定。均 open，禁提前改配置。
3. **★ `--moe-cache-fit` 登场（#34318，b13435）**：自动选 MoE 缓存参数（cgroup 内存感知、按需加载张量排除 RAM 检查、借计算 buffer 放大 ubatch、CPU share 规则）；本机 fork 无该开关。与第五节已作废的 `--moe-cache-mib`（`-ngl 999` 下自动禁用）是不同机制，勿混淆。升级后再评估。
4. **★ gufo #2115 一手：BIOS UMA reserve vs GTT 诊断，测试值 96 GiB 与本机一路数一致**：`gufo diagnose` 在 RDNA3.5 APU 上检测 `mem_info_vram_total`（正是 103079215104 B = 96 GiB），UMA reserve 高于 512MiB+1GiB 即告警「UMA 设回 512MiB 最小再按 GTT 建议启动」。本机 UMA 96 GiB 固定路线与该建议方向相反，属运维 P1；改 UMA/GTT 前必须 deb 备份，禁盲目照搬社区 GTT 176 GiB 路线。
5. **★ MTP 边界再获两条同硬件证据**：llamaperf `382bc728` Strix Halo 128GB / LM Studio UD-Q4_K_XL：MTP2 优于 off 与 MTP4，**MTP4 短文本接受率跌 35%、反低于 off（39.2 vs 42.8 t/s）**；radeon-arena 多引擎对比：MTP 草稿头主要帮单用户，**32 并发时五组全反降**（llama.cpp 单请求 33–35 t/s、32 并发 118–129）。本机单用户 n-max1 方向一致；A4「改 2」仍须受控 A/B + 人工核对，n-max4 明确不取。
6. **★ tela C++ H3 引擎核验：仅 NVIDIA，本机排除**：WebFetch 一手 `https://aigcbbs.com/t/tela-h3-cpp-inference-6gb-vram/195`（12-04）。C++20+CUDA 裸机、无 Python 依赖；他人实测 4090 INT8 换角色 48.5→38.7s（1.25×）、冷启动 DiT 加载 3.22×。**官方明示不支持 AMD/macOS**，本机 gfx1151 + Vulkan RADV 不可移植 → h3 继续 sd.cpp / ncnn-vulkan 路线，tela 不构成可用优化项。4 步 pi-H3 DWD / TeaCache 为 NVIDIA 口径思路，是否可借鉴需查本机 `--help`。
7. **★ 社区 boot race 运维坑（他人实测，可借鉴检查）**：Level1Techs PRO495 192GB + Mesa 26.1.6 报告 systemd 早于 amdgpu 初始化时 llama-server 静默全 CPU 跑 24 t/s，解法 `ExecStartPre` 等 `llama-server --list-devices` 出现 Vulkan0。本机已钉 Mesa 26.0.8 + UMA 96GB、路线不同、无此报告，但纳入 MCSManager 启动前检查清单备选。另 Mesa 25.0 + 1GB carve-out 使 GTT 落 device-local heap decode 掉 21–22 t/s，佐证本机大 UMA carve-out + 禁 NPU 的分法选择。
8. **质量风险引用状态**：#27950 连续第 2 日经 API 核实 404、无法溯源、**作废**；替代一手仍为 #34491（KLD 4×，疑 MoE router top-k 边界敏感，他人推测未定论）。任何 n-max≥2 A/B 必须人工核对逐字输出。
9. **出片侧 h3 连续零漂移**：config mtime 仍 11-19；B2/B4/B6/B7/B8/B12/B13 延续、Mesa deb 备份缺失；ncnn-vulkan 3GB 分块（他人 720p 6.63GB、RX9060XT rough-mode 19.43s/步）本机未装未测、禁进生产。新增工具 `tools/wb-openai-adapter.py`（WorkBuddy 官方 CLI 网关 → OpenAI 兼容适配器，归 `tools/`）。

详见 `docs/2026-12-17-daily-report.md`、`docs/2026-12-18-daily-report.md` 与 `models/qwen4-35b-a3b/`。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
