# 运行快照 · 2026-11-26（日报第 68 次）

来源：本机每日自动探测，2026-11-26 05:00–05:15 (GMT+8)，全 API 通道。
数据纪律：本机实测为唯一「本机事实」；社区数值一律标注「他人实测，待本机验证」并附来源 URL。

本期四条主结论：

① **decode 三测 78.59 / 79.90 / 81.92 → 中位 79.90 t/s**（n128、temp 0、cache=false、GPU 59°C），落 68–88 区间中部；
② **`/slots` 字段结构漂移**：`params.speculative` 消失（昨为 `"none,draft-mtp"`），仅顶层 `speculative=true` —— MTP 判定固定为 `ps` + `/metrics` 交叉验证，禁依赖单一字段；
③ **上游 b12686 → b12728（+42 build）**，本机落后 ≈1904 build；AMD 强相关新 PR #33045（ROCm CI tile FA 修正）、#33063（CUDA+HIP indexed bias FA）；
④ **模型 C 文件名核实**：清单 `...v2-ple16.gguf` 不存在，实际为 `...imatrix-v2.gguf`（88G）+ `...MTP-ROCmFP4-FAST.gguf`（2.3G）。

> 带 key 调用的通用形式：`curl -H "Authorization: Bearer <本机key文件读取>" http://127.0.0.1:8080/props`；key 存 600 权限文件，命令中禁止出现明文。

---

## 一、平台实测（全字段）

探测 05:00–05:02，进程 PID 538446（与昨日同一 PID，未重启，uptime ≈2 天 7 小时）。

| 项 | 值 |
|---|---|
| 8080 | `/health`=`{"status":"ok"}`；`/props`、`/v1/models`、`/slots`、`/metrics` 无 key 401，带 key 全 200 |
| 18090 docproxy | passthrough → 8080，`npu_upstream`=8219，`npu_enabled`=true |
| model | `Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf`（Q5_K_M，26.1 GiB，34.66B） |
| n_ctx / n_ctx_train | 262144 / 262144；n_embd=2048（与 mmproj-F32 5120 **不兼容**，勿混用） |
| slots / 模态 | 1；vision+video，audio 关 |
| MTP（/props） | `"none"` ← **不可信，勿据此判 MTP 关闭** |
| MTP（/slots） | 顶层 `speculative=true`；**`params.speculative` 字段今日消失** |
| 启动交叉验证 | `-md ...MTP-ONLY-Q4_K_M.gguf --spec-type draft-mtp --spec-draft-n-max 2` |
| 采样链 | penalties → dry → top_n_sigma → top_k → typ_p → top_p → min_p → xtc → temperature |
| chat_format / reasoning | peg-native / deepseek（`reasoning_in_content=false`） |
| build | b10824-75147a27e（源码 HEAD 75147a27e） |
| KV / cache | `-ctk/-ctv q8_0`，`--cache-idle-slots -cms 8192 --cache-ram 16384 --ctx-checkpoints 16` |
| **decode** | **78.59 / 79.90 / 81.92，中位 79.90 t/s**（n128, temp0, cache=false, GPU 59°C） |
| prefill | 短样本 prompt_n=4/11，**不可比，长上下文基线仍缺失** |
| **MTP 接受率** | **84.09%**（draft 53,709 / accepted 45,165，进程启动后累计约 2.3 天） |

端口拓扑：`8080`=200（/health）｜`8081`=404（jev-local router）｜`8000`=404｜`8219`=404｜`8082/8010/8086/11434`=000。

**MTP 交叉验证结论：启用**。判定链：`/props.speculative.types=none`（误导项，弃用）→ `/slots[0].speculative=true` → `ps` 的 `-md ...MTP-ONLY... --spec-type draft-mtp --spec-draft-n-max 2` → `/metrics` 非零累计。后三项一致即在线。

---

## 二、MiniMax-H3 配置核查

`$HOME/drama-series-agent/config.json` mtime 11-19 未变，sd.cpp 空闲。

| 编号 | 检查项 | 结论 |
|---|---|---|
| B2 | steps=12、800×448 横屏、`cfg_scale=1.0` | ⚠️ 双漂移延续（steps/画布）；蒸馏模型 cfg 保持 1.0 |
| B8 | `comfyui_url`=`127.0.0.1:8188` | ⚠️ 8188 无监听，仅噪音 |
| 其余 | B0/B1/B3–B7/B9–B11 | ✅ 零漂移（Vulkan SDCPP、loudnorm 母版、voice_first 音色绑定、Mesa 6 包 hold、need_gib=64） |

**P2 新增 H3 一手部署实录（4060Ti 8G + ComfyUI，他人实测）**：Turbo LoRA 8 步 strength 1.0 + 采样 8 步、`res_multistep+simple`、864×480、帧数落 `17k+5` 网格、`--disable-pinned-memory`、**禁 `--fast`/`--fp16-unet`**（H3 为 bf16，会生成全黑帧）。该证据为 8GB NVIDIA + ComfyUI，本机为 sd.cpp Vulkan APU，**仅作对照，勿直接套用**。

---

## 三、上游动态（一手源）

- releases：**b12728**（11-25 15:18Z），较昨 b12686 +42 build；本机 b10824 落后 ≈**1904** build。来源 `api.github.com/repos/ggml-org/llama.cpp/releases?per_page=5`。
- 新 PR（11-25 19:53–20:56Z）：**#33045**（CUDA: fix ROCm CI，勿为 DKQ 576 非匹配 GQA ratio 选 tile FA kernel）、**#33063**（ggml/CUDA+HIP: Flash Attention with indexed bias）、#33064（CUDA 13 dp4a MMQ hint）、#33034（metal 短 mat-vec lane）、#32706（vulkan coopmat Intel）、#32761（GGUF 张量溢出保护）、#33049（spec DFlash2 acceptance）。
- issue：#21690 closed（Gemma 4 MMProj 异常吃 RAM）、#30301（SYCL RMS_NORM 启动失败）。
- **落地判断**（`git log --oneline --all --grep="#<号>" -i`）：#32839/#31234/#32936/#33045/#33063 **均未落地**；**#27950 已落地** —— fork commit `a515d6093`（2026-10-12，spec MTP rejection sampling #27694 + MoE GPU cache #29887/#29943）。历史「#27950 未解」表述作废。
- gufo-org/gufo 11-25 五连：**684b716a**（release 0.37.0）、4060f397（inkling2 并发/采样提速 + 捕获 prefill）、ab488285（vision encoder 提速 2–2.5× 且 bit-identical）、9db32e44（tokenizer.json 改 Rust 加载）、339605d0（GGUF digest cache ctime）。

---

## 四、社区数字采纳原则（P2 二手聚合，他人实测待验证）

| 来源 | 关键数据 | 本机立场 |
|---|---|---|
| getrigbase · Strix Halo | Max+ 388（64GB）35B-A3B 68.0 t/s，256K 降至 21.7；395（128GB）27B Q4_K_M 12.82；Vulkan 量化阶梯 q4_0 11.28 / q6_k 8.1 / q8_0 6.46 | 本机 79.90 高于同硬件公开值；模型/量化/引擎不同非严格等价 |
| llamaperf · 125B Flash-Next | RTX PRO 6000，UD-Q4_K_XL，b12315，107.24 t/s decode / 1086.36 prefill；加 MTP Q8_0 头（3.9 GiB）→ 137.12 t/s（+27.9%），接受率 75.59%，但 prefill 降至 823.67（−24%） | MTP 头提速但牺牲 prefill，本机内嵌 MTP 已够用 |
| llama.cpp discussion #32540 | 177B MoE 在 3080 10GB + NVMe mmap，CPU-pinned MTP drafter（`--cpu-mask-draft 0xfff`）9.86→14.09 t/s（+43%） | drafter 固定 CPU 换回显存，属内存受限场景，本机 96 GiB 不适用 |
| llama.cpp discussion #32472 | RX 7800 XT，MoE cache 4736 MiB + CPU share 0.95 = 22.2 t/s，9152 MiB 反降至 15.6（内存压力） | **缓存不是越大越好**，支撑 A1 缩容 A/B 候选 |
| 四台 Strix Halo RPC 集群 | 4×Max+ 395 组 512GB 跑 300B+；瓶颈为内存容量与 256GB/s 带宽 | 认知项，本单机不组集群 |

---

## 五、优化候选（未执行，均需 A/B）

- **huge pages**（P1）：`GLIBC_TUNABLES=glibc.malloc.hugetlb=1`，前置 glibc 2.43 / THP=madvise / HugePages_Total=0 已满足；他人实测 H100 +21% / L4 +6.5%。须面板实例环境变量注入，改后确认 `tr '\0' '\n' < /proc/<pid>/environ | grep GLIBC_TUNABLES`。
- **RADV GTT 溢出**（P2）：`RADV_PERFTEST=nogttspill`，可与 huge pages 合并注入。
- **host 收窄**（P1）：`--host 0.0.0.0` → `127.0.0.1`，18090 走回环不受影响，**49+ 日未改**。
- **MoE cache 缩容**（P1）：`--cache-ram 16384` → 8192 做 A/B；依据 #32472 4736 MiB 优于 9152 MiB。
- **MTP n-max=3**（P2）：仅作人工质量核对项，不作性能手段（同硬件 n=2 保留 71%，n=3/4 更慢）。
- **模型 C 加载**（P2）：清单 `v2-ple16` 不存在；候选 `imatrix-v2.gguf`（88G）接近 96 GiB 上限，切换须在面板改 `-m/-md` 路径并先查显存余量。

---

## 六、风险与验证

- **MTP 输出质量需人工核对**：接受率 84.09% 较昨 84.78% 微降但非同条件；`#27950` fix 已落地（ fork commit `a515d6093`），历史「未解」作废。n-max 由 2 改 3 后仍须人工比对输出文本，禁止仅看 t/s。
- **MTP 字段结构漂移**：`/slots[0].params.speculative` 今日消失，依赖该字段的脚本会失效，改用 `ps` + `/metrics`。
- **h3 假 key 风险**：config `llm.api_key="llamacpp"` 非真实 key，靠 docproxy 注入 Bearer；若改 docproxy 模式或直连 8080，须同步真实凭据，否则分镜/剧本 LLM 调用 401。
- **数据校验**：P2 均为二手聚合，未采信站内直采；RTX 6000 / 5090 / RX 7800 XT 与本机单 APU Vulkan 不可直接比较。`/v1/models.meta.created` 为请求时刻动态值，非模型文件创建时间，已排除误用。
- **任何 GPU 栈改动前**先备份可用 mesa deb（`apt-get download <pkg>=<ver>`）、`vulkaninfo | grep STRIX_HALO` 验证后再重启业务。

---

许可：CC0-1.0，公共领域贡献，无任何限制。
