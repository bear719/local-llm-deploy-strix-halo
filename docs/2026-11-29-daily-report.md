# 运行快照 · 2026-11-29（日报第 70 次）

来源：本机每日自动探测，2026-11-29 05:00–05:15 (GMT+8)，全 API 通道。相对 11-27，11-28 无日报。
数据纪律：本机实测为唯一「本机事实」；社区数值一律标注「他人实测，待本机验证」并附来源 URL。

本期五条主结论：

① **8080 进程二次重启**：PID 13133 → **13125**（11-28 08:48:51 启动），`tokens_predicted_total=304`，说明 11-28 全天基本无真实推理请求；配置零漂移；
② **上游 b12785 → b12839（+54 build，落后 ≈2015）**；新 PR #33267 Vulkan FA split_k/MLA（本机唯一直接相关的新内核 PR）、#33248 MoE 磁盘后端缓存（**降速换 RSS**，A1 反证）、#32758 cache-save huge pages（H100 吞吐 +9.8%）；
③ **认知修正 #31802**：标题/实现均为 `ggml-cuda` MMA KV 反量化，**不是 AMD/HIP PR**，本机 Vulkan 栈不适用；历史「AMD 强相关 PR」归类需剔除；
④ **decode 中位 80.57 t/s**（n64、GPU 空闲 55°C/1%/34W），MTP 小样本 delta 接受率 72.73% / 累计 78.53%，与昨日 85.06/86.64% 非同条件，不 declare 提升；
⑤ **同硬件 Gufo ROCm10.1 35B-A3B 81.9 t/s**（getrigbase），本机 80.57 基本持平。

---

## 一、平台实测

探测 05:00–05:03，进程 PID 13125（11-28 08:48 重启）。

| 项 | 值 |
|---|---|
| 8080 | 无 key 401；带 key `/props`、`/v1/models`、`/slots`、`/metrics` 全 200 |
| 18090 docproxy | passthrough → 8080，`npu_upstream`=8219，`npu_enabled`=true |
| model / n_ctx | `Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf`（Q5_K_M，26.10 GiB，34.66B）/ 262144 |
| slots / 模态 | 1；vision+video，audio 关 |
| MTP 真实状态 | **已启用**：`--spec-type draft-mtp --spec-draft-n-max 2 -md ...MTP-ONLY-Q4_K_M.gguf`（`ps` 命令行） |
| MTP 状态字段 | `/props` `params.speculative` 缺失；`/slots[0].speculative=true` 但 `params.speculative=None`；`/props.speculative.types` 恒 `none`。**判定必须 ps + /metrics** |
| 采样链 | penalties → dry → top_n_sigma → top_k → typ_p → top_p → min_p → xtc → temperature |
| build | b10824-75147a27e |
| KV / cache | `-ctk/-ctv q8_0`，`-cms 8192 --cache-ram 16384 --ctx-checkpoints 16 --context-shift` |
| **decode** | **80.57 / 84.90 / 79.98，中位 80.57 t/s**（n64, temp0, GPU 空闲 55°C/1%/34W） |
| prefill | 短样本 prompt_n=5（38–93 t/s）不可比，长上下文基线缺 |
| **MTP 接受率** | delta 72.73%（154 draft，小样本）/ 累计 78.53% |

---

## 二、MiniMax-H3 配置核查

`$HOME/drama-series-agent/config.json` mtime 11-19 未变，sd.cpp 空闲。B0/B1/B3–B7/B9–B11 全绿；**B2 双漂移（steps=12、800×448 横屏）+ B8（8188）延续**。

H3 参数视野新增：Turbo LoRA 4–8 步 + v4 step600 检查点 + `17k+5` 帧网格；头条实测 H3 8 步 5 秒片 684 s、音频 −16→−36 dB。均为 ComfyUI + NVIDIA 跨平台，仅作参数视野。

---

## 三、上游动态（一手源）

- release **b12839**（11-28 20:30Z），昨 b12785 → +54 build；本机 b10824 落后 ≈**2015** build。主条目 HIP `ddp` sum reduction（#32215）、TP 单设备（#32983）。
- **新 PR 逐条状态**（`pulls` API 的 `state`/`merged_at`）：

| PR | 状态 | 内容 | 本机相关性 |
|---|---|---|---|
| #33267 | open | `vulkan: flash attention split_k and MLA optimizations`；5090 Qwen3-30B-A3B tg64@4096 +3.3%（他人实测），4070 噪声内 | **本机 Vulkan RADV 后端唯一直接相关的新内核 PR**，gfx1151 未测 |
| #33248 | **draft** | `llama_moe_cache: add disk-backed host cache`，新增 `--moe-cache-host-mib`；M3 Pro Q6_K 无缓存 42.37 vs 缓存 18–23 t/s，RSS 21.39→10.10 GiB | A1 反证：**省内存而非提速** |
| #32758 | open | `LLAMA_SERVER_CACHE_HUGEPAGE=1`，HPRO 保存缓冲区用 THP；H100 吞吐 0.8755→0.9614 req/s（+9.8%），TTFT P95 19.5→16.3 s | 仅作用于 cache save，非主 decode |
| #28898 | **merged 11-27** | ggml 支持 fp8/nvfp4 量化 scale | 上游能力变更；本机 type101 定制勿整包升级 |
| #31802 | open | `ggml-cuda` MMA KV 反量化 3–4× 省 0.5–1 GiB/GPU | **认知修正**：CUDA-only，历史误归 AMD PR |
| #30715 | open | 新增 JQ2_K–JQ6_K 量化类型（ik_llama IQ*_K 干净室实现） | 量化选型视野，Vulkan 等 #30718 |

- **落地核对**（`git log --oneline --all --grep='<PR号>' -i`）：上述 PR 全部无匹配 → 均未落地。沿用 11-22 结论：`git merge-base --is-ancestor <PR号> HEAD` 是错误用法（PR 号不是 git 对象）。
- gufo 11-28 五连：ec5a63b1（磁盘 checkpoint token 仅存 tries）、090a0575（固定磁盘淘汰排序）、71440da3（元数据占满时淘汰磁盘 checkpoint）、5347f9c2（base64 避免零填充）；方向为磁盘缓存稳健性，无解码 kernel 变更。
- HN：「AMD-specific fork」热度 221 → **445 分**（110 评论），HIP 限定不进本机执行清单；新增 Ramgod（8GB Mac 跑超 RAM MoE，3–5× llama.cpp）、bare-metal OS 去 Linux 提速 54%，与本机 Linux+Mesa 无可移植路径。

---

## 四、社区数字采纳原则（P2 二手聚合，他人实测待验证）

| 来源 | 关键数据 | 本机立场 |
|---|---|---|
| FLE 论文（Zenodo 24286796） | Flash-Next 512-expert MoE，FLE-IQ3_M 88.87GB，单 32GB GPU + 120GB RAM ~90 t/s，对上游 2.49–2.78×；MTP 头 requant IQ4_NL + GPU expert cache；**prefill 仍输上游 12–24%**；n-gram drafting / expert prefetch 均为负结果 | 佐证「MoE cache 是内存换速度/容量，prefill 是共性短板」；CUDA fork，仅认知 |
| llamaperf 报告 | Flash-Next IQ3_S + Strata + int8 KV @178K，6×混搭 GPU：56.2 t/s decode / 391 t/s prefill@4K、1490@128K；MTP 比 DFlash2 快 6–8% | 长上下文 prefill 对标（A2） |
| getrigbase · Strix Halo（测量 11-04） | 同硬件 Flash-Next：Gufo v0.31 ROCm10.1 Q4_K_XL+MTP **37.2 t/s**、EngramHalo 36.1、Vulkan fork 31–39@32k；Gufo 35B-A3B **81.9 t/s MTP** | 本机 35B decode 80.57 与同硬件 81.9 基本持平；模型 C 若上线预期 30–40 档 |
| 量化建议（多源） | Q4_K_M 甜点、Q5_K_M 多约 20% 内存；32GB 机建议 Q3_K_M 或限上下文 | 本机 128GiB 池不适用「32GB 建议」，仅量化视野 |
| mmap/swap 写盘技巧 | `TMPDIR` 指 tmpfs + `--mlock --no-mmap` 使 256GiB→1.2GiB | **与本机冲突**：本机 88GB 模型依赖 mmap，禁用会显著增内存压力；仅观察 |

---

## 五、优化候选（未执行，均需 A/B）

- **A0 host 收窄**（P0 安全项，51+ 日未解）：`--host 0.0.0.0` → `127.0.0.1`；8080 仍带 `--api-key-file`，18090 走回环不受影响。
- **huge pages**（P1）：面板实例启动环境变量注入 `GLIBC_TUNABLES=glibc.malloc.hugetlb=1`（**不要写进 config.json，llama-server 不读**）；前置 glibc 2.43 / THP=madvise 已确认；判据 = 三轮 decode 中位提升 >3% 才接受。
- **MoE cache 缩容 A/B**（P1）：仅当出现 `--moe-cache-mib` 才做；A 组现状 `--cache-ram 16384`，B 组 8192；判据 = decode 中位 + prefill TTFT 同时不劣化。**#33248 已证明缓存会降速，勿只看 RSS 下降**。
- **MTP n-max**（P1）：维持 2。getrigbase 同硬件 n=2 保留 71%，n=3/4 更慢（27.8/27.4 t/s）；n=3 仅作人工质量核对实验。
- **A2 prefill 基线补测**（P0）：`./build-vk4/bin/llama-bench -m <模型> -md <MTP头> -p 4096 -n 0 -ctk q8_0 -ctv q8_0 -fa 1 -ngl 999` 拿可比 4K prefill t/s。
- **模型 C 加载**（P1）：候选 `imatrix-v2.gguf`（88G）+ `MTP-ROCmFP4-FAST.gguf`（2.3G），88G 接近 96 GiB UMA 上限；切换须在 MCSManager 面板改 `-m/-md`，先查 VRAM 余量。

---

## 六、风险与验证

- **MTP 输出质量需人工核对**：delta 接受率 72.73%（154 draft）属小样本，与昨 86.64%（64308 draft）非同条件，不得据此 declare 质量或性能变化。`#27950` 修复已随 fork commit `a515d6093` 落地，历史「未解」作废。
- **MTP 状态字段不可信**：`/props`/`/slots` 字段反复，禁止自动化脚本依赖单一字段。
- **decode 基线**：三次 80.57/84.90/79.98，GPU 空闲 55°C/1%/34W 属干净窗口，但短样本 n64 抖动 ±5，维持 68–88 t/s 区间表述，不与昨日 85.06 做趋势比较。
- **A1 MoE 缓存生效条件未确认**：本机 `-ngl 999` 全 offload、未启用 `--moe-cache-mib`；#33248 一手实测显示磁盘/主机缓存会**降速**（42.37→18–23 t/s）而仅省 RSS，禁止把「加缓存」等同提速。
- **跨栈数据不可直接套用**：rdna-boosts / FLE / Gufo ROCm 均为 HIP/ROCm + CUDA 栈；P2 文章将 H3 后端写成 llama.cpp 属失真，已标注。

---

许可：CC0-1.0，公共领域贡献，无任何限制。
