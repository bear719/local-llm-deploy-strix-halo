<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-12

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / git / GitHub + HN 免登录 API + WebSearch，无浏览器、无站内直采）。二手数字均标注「他人实测，待本机验证」；`[UNVERIFIED]` 项不作决策依据。密钥读作 `$HOME/.llama-api-key`（600 权限文件），命令中以 `<本机密钥文件>` 占位。

---

## 一、★ 两项增量

1. **★ 长上下文 decode 崩塌（本机新实测，最高优先级）**：同一进程、同一模型、同一上下文配置下，用 `/v1/completions`（`temperature=0`、`ignore_eos=true`、`max_tokens=48`、重复英文句构造不同长度 prompt）测得：短 prompt（4–5 token）40.68–66.98 t/s；n_prompt=1,778 → **12.70 t/s**（降约 75%）；n_prompt=14,223 → **2.90 t/s**（降约 95%）。**机制未定论，禁止直接归因**：上游 PR #33937（merged 12-10）记录同类现象——`qwen4exp` QSA indexer 在无 `shaderFloat16` 设备上落 CPU，Qwen4-35B-A3B 空上下文 23.6 → 100k 时 3.7 t/s；本机 gfx1151 **有 fp16**，理论上走 f16 路径；本机 fork HEAD 停留 10-24，缺后续 QSA 合入（`git log --grep` 零命中）。也可能与 `--cache-ram 8192` / `--ctx-checkpoints 1` / `--fit off` 或重复文本分布相关。定位为「实测现象确凿 + 上游提供候选机制」，须受控 A/B 验证后方可改生产。来源：本机实测 + <https://github.com/ggml-org/llama.cpp/pull/33937>。
2. **上游 b13146 → b13171（+25 build）**：核心 #33937 `vulkan: support LIGHTNING_INDEXER on devices without fp16`（PR body：无 `shaderFloat16` 的设备上 indexer 被 `supports_op` 拒绝、落 CPU，每步把 pooled indexer keys 搬 host、scores 搬回；修复后 100k decode 3.7 → 17.1 t/s、prefill 42 → 154 t/s，f32 变体需 ~38 KB 共享内存）。其余 b13170 = #34302（rpc qwen4exp custom op 崩溃修复）、b13159 = #33440（CPU RVV F16/F8 dot），本机均不命中。本机 `git log --all --grep '#33937'` 零命中；有 fp16 走未改动 f16 变体，理论上不直接受益。来源：<https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=5>、<https://api.github.com/repos/ggml-org/llama.cpp/pulls/33937>（2026-12-11T06:49:18Z）。

## 二、配置与性能判据

| 项 | 实测 | 来源 |
|---|---|---|
| model_path | `$HOME/models/qwen4-35b-a3b-abliterated/P1Q5dense-00001-of-00002.gguf`（-mp 第二分片） | `/props` |
| 别名 / ftype / size / 参数 | Qwen4-35B-A3B-abliterated-P1Q5dense / Q4_K-Medium / 35,574,636,032 B（33.14 GiB）/ 56.38 B | `/props`、`/v1/models.meta` |
| n_ctx（运行 / 训练） | 524,288 / **1,048,576**；`total_slots=1`；vision/video=true、audio=false | `/props` |
| speculative | `/props.speculative`=None（**不可信**，历史多次反复）、`/slots[0].speculative=true` 但 `params=None`；**以 ps + /metrics 为准** | 双源 |
| 采样默认 | temp=1.0 / top_k=20 / top_p=0.95 / min_p=0.05 / repeat_last_n=64 / seed=4294967295 | `/props` |
| build / fork HEAD | b10824-`75147a27e`（10-24） | `git rev-parse` |
| 进程 | PID 641187 → **3031757**（12-11 23:57:52 启动，探测时运行 5h07m）；MTP 计数随重启清零 | `ps` |
| MTP | ps `-md ... draft-mtp --spec-draft-n-max 1`；探测起 131 draft / 86 accept，测试后 474 / 400 → 累计 **84.4%** | `/metrics` |
| decode（短上下文） | 首请求含冷启动 23.87；稳定态 59.95 / 61.28；B 批 66.98 / 40.86 / 40.68 → 合并中位 **59.95 t/s**（与昨 66.79 同噪声带，配置零变更，**不判提升/回归**） | 本机 8 次实测 |
| prefill | 4096-token 基线（旧模型 1463.91±22.39，12-01）对新模型**仍缺**，短样本不可比 | — |
| VRAM / 温度 / 功耗 | 50,043,445,248 B = 46.6 GiB / 96（48.6%）；55 °C；96.7 W、利用率 73% | `mem_info_vram_used`、`rocm-smi` |
| Vulkan / Mesa | RADV STRIX_HALO、apiVersion 1.4.335、driverVersion **26.0.8**；6 包 `apt-mark hold` | `vulkaninfo` |
| 端口矩阵 | 8080=200（需 Bearer）、18090=200（passthrough→8080、npu8219 enabled）；8081/8000/8219=404；8082/8010/8086/11434/8188=000 | 逐端口 `curl` |

**启动参数关键项**：`-ngl 999 -c 524288 -np 1 -b 4096 -ub 1024 --alias ... -ctk q8_0 -ctv q8_0 --context-shift --cache-idle-slots -cms 8192 --cache-ram 8192 --ctx-checkpoints 1 --fit off --metrics --host 0.0.0.0 --port 8080 --api-key-file <本机密钥文件>`。与昨日配置**零差异**，仅进程重启。

> 注：用户清单「统一内存 107 GiB / GPU 显存 32 GB」为早期数据。本机 `rocm-smi` 实测 VRAM Total = 96 GiB（BIOS UMA carve-out），以此为准。

## 三、出片工作台（h3）逐条结论

项目 `$HOME/drama-series-agent`，渲染后端 stable-diffusion.cpp（非 ComfyUI）。config mtime = 2026-11-19 06:59:06，**未变** → 连续多日零配置漂移。

- ✅ 绿：后端 `sdcpp`；`sd-cli` 在 `$HOME/sdcpp-git/build-vk4/bin/`（84,081,928 B）、build-vk6 不存在；`render.concurrency=1`；VAE 分块 `.env` 中 `SDCPP_EXTRA_ARGS="--vae-tiling"`；gpu arbiter `need_gib=64, force_pause=true, instance_uuid=<实例UUID>`（UUID 正确；性能瓶颈实为温度降频，不当性能手段）；仅 build-vk4；Mesa 6 包 hold；无渲染进程在跑。
- ⚠️ 延续：画布/步数 `width=800, height=448, steps=12`，与生效档 576×1024 / 90 帧 / 20 步**双漂移**，`cfg=1.0` 未改；母版 1920×1080 横屏（历史配置）；`render_shots.py` 不加载 `.env`，仅 API 面板路径生效；ComfyUI `http://127.0.0.1:8188` 端口 000，日志 Connection refused 无害；`llm.model=Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf` 与线上 Qwen4 不同步；`llm.api_key=llamacpp`（占位，非真实 key）。

**社区新证据（他人实测，待本机验证，二手聚合）**：`h3-ncnn-vulkan`（nihui，release 20261201，1167+ stars）任意 Vulkan GPU 可跑、最低 3.5 GiB 显存，832×480/124 帧 3,584 MiB、1280×736/124 帧 6,784 MiB、1920×1088/243 帧 26,496 MiB，来源 <https://comfyui-wiki.com/zh/news/2026-12-01-h3-ncnn-vulkan>；Turbo LoRA v4-step600-EMA 最强、4 步下限、6–8 步更优、>8 步过锐化、`simple` 调度器、强度 1.0；宽银幕 RoPE 安全上限 0.98 MP、1536×640 比 1216×512 有效面积 +58%、RelayVSR 优于逐帧 RealESRGAN；云端 Gapnil 8×RTX5090 平均 3.0 s/条（不可比）。本机仅 sd.cpp Vulkan，ncnn 路线未安装未实测，列 P1 A/B 候选。

## 四、社区结论采纳（逐条标注本机相关性）

| 结论 | 来源 | 本机判定 |
|---|---|---|
| #34202 draft 与 target 共享 compute buffers（MTP 显存优化）、前置 #34398 merged | GitHub PR | MTP 直接相关，未落地，观察 |
| #34352 Vulkan IQ4_NL 专用 mat-vec shader（Arc B580 pp +12.7~77.3%） | GitHub PR | 本机 Q4_K_M 非 IQ4_NL，**不命中** |
| #34153 Vk-evolve：无 coopmat 独显 RDNA 用 Wave32（RX6800XT pp4096 +12.2%） | GitHub PR + 项目页 <https://accursedgalaxy.github.io/vk-evolve/>（HN 12-11） | 本机 APU **有 coopmat**，不命中；项目定位为 profiling notes + `git apply` 补丁集 + 诊断 CLI，**非自动调优框架**；他人实测 pp2048 +6~7.5%、pp8192 +18~19%、decode Q4_K_M +5~6% |
| #34428 Vulkan scalar FA 走 shared mem（1.4–2.5×） | GitHub PR | 仅 Apple/Asahi，不适用 |
| #33886 minimax-m3 indexer Hadamard rotation 修复量化 K cache | GitHub PR | h3 相关，未落地 |
| issue #34433 QSA `compact_kpool` 与 `n_kv` 交互致 deterministic state-save crash | GitHub issue | Qwen4 QSA 需关注（仅 state-save 路径） |
| Loom @gfx1151：decode short 74.1 vs llama.cpp Vulkan 42.4、32k 35.3 vs 15.7；prefill 1k 2160.7 | HF commit 7bbae41e（AMD DevLab） | 同硬件不同引擎，A2 对标方向 |
| llamaperf Qwen4 Q5_K @8060S / 64K：Vulkan 686 prefill / 40.5 decode；`-ub 2048` pp2048 达 1448 | llamaperf 63bf6daa | 佐证本机 `-ub 1024` 或偏保守 |
| KAN-H 16GB：n24 接受率 0.954 / 70.8 t/s；`moe-cache-mib 2000` 反慢（68.1→42.4） | GitHub 指南 | 佐证 `-ub 1024`；`moe-cache-mib` 不加 |
| Unsloth RTX5090：MTP n1 174.9→224.0（1.28×）、n2 接受率约 0.68、n3/4 反慢 | 新闻 qiniu（12-05） | 佐证 n-max=1 |

本机 fork 对 `#34202 / #34352 / #34428 / #33886 / #34398 / #33170 / #33651 / #33937 / #34153` 全部 `git log --grep` **零命中**（HEAD `75147a27e`，10-24）。

## 五、可立即执行的优化清单

1. **禁止拉满 1M 上下文 + MTP**：524K + q8_0 KV + n-max1 为已验证档，1M + draft-mtp 有 `failed to allocate compute buffers` 风险（12-08 二手证据）。无操作即最优。
2. **维持 `--spec-draft-n-max 1`**：累计接受率 84.4%，社区 n2/n3 无稳定收益。A/B 只在面板改 n-max，一次只改一项。
3. **维持 `-ub 1024`、`-fa on`、`-ctk q8_0 -ctv q8_0`**：`-fa off` / `-ub 2048` 在本机曾 `failed to create context`（12-01）。不加 `--moe-cache-mib`（全 offload 下不适用）。
4. **不设 `GGML_VK_FA_QTOK_FOLD` 相关变量**：12-05 已证伪——合入代码实际为 `GGML_VK_FA_QTOK_FOLD_DISABLE`（存在即关闭），本机 fork 全树零命中。
5. **环境清理（零风险）**：备份 Mesa 26.0.8 六个 deb（`apt-get download mesa-vulkan-drivers libgl1-mesa-dri libglx-mesa0 libegl-mesa0 mesa-libgallium libgbm1`）到独立目录；`apt-mark showhold` 确认 6 包钉死；`vulkaninfo --summary` 确认 RADV STRIX_HALO / 26.0.8。
6. **★ P0 长上下文崩塌受控复现（不重启线上服务，独立只读 bench）**：
   ```bash
   $HOME/llama-qwen4exp-rocmfpx/build-vk4/bin/llama-bench \
     -m $HOME/models/qwen4-35b-a3b-abliterated/P1Q5dense-00001-of-00002.gguf \
     -ngl 99 -ctk q8_0 -ctv q8_0 -fa on -p 128,2048,8192,16384 -n 32 -r 3 -b 4096 -ub 1024
   ```
   判定：decode 随 `-p` 增大同步跌至个位数 → 引擎/后端路径问题；平稳 → 单次噪声。后续 A/B（面板停实例后）：临时去掉 `-md ... draft-mtp` 复测 `-p 16384`、`--fit off→on`，一次只改一项。**必须经 MCSManager 面板，禁止裸跑二进制**。
7. **C2 #33170 backport 保留待执行**：独立 worktree cherry-pick → 重建 → A/B；`#33170` 与 `#32528+#33651` 无依赖冲突，但若升级到含 #32528 的整包必须成对带 #33651。

## 六、风险与验证

- **MTP 输出质量人工核对**（llama.cpp issue #27950）：累计接受率 84.4%，接受率上升不等于输出正确——长文本/代码/结构化输出三类任务人工比对开/关 MTP，注意中途 EOS 与 JSON 转义（12-05：JSON escaping 使 ngram-mod 接受率 79%→10.9%，native MTP 不受影响，本机 native draft-mtp 属安全侧）。
- **reasoning 路径**：思考链默认开；直连 8080 传 `reasoning_effort=off` 实测 HTTP 500（12-07），正解 `chat_template_kwargs.enable_thinking=false`（18090 docproxy 已注入）。
- **Mesa 钉死**：26.2.5~kisak 在本机 gfx1151 致 Vulkan 完全初始化失败（10-24 事故），升级前先备份 deb、升级后先 `vulkaninfo` 验证。
- **长上下文 2.90 t/s 为单次实测现象**，未做重复与变量隔离，禁止据此改配置或对外发布结论；二手数据仅作方向参考。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
