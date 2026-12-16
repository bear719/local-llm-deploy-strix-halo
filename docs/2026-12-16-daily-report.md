<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-16

> 来源：本机每日自动探测（免登录 HTTP API + `ps` / git / GitHub + HN / WebFetch / WebSearch）；二手数字标注「他人实测，待本机验证」；`[UNVERIFIED]` 不作决策依据。密钥读作 `$HOME/.llama-api-key`，命令中以 `<本机密钥文件>` 占位。

---

## 一、★ 三项增量

1. **★★ A2 长期空基线首次闭合：prefill 4096 = 988.98 t/s（本机现场实测）**：`prompt_n=4101` / `n_predict=1` / temp0 / `cache_prompt=false`，`/completion.timings.prompt_per_second`。此前 12-06 主力切 Qwen4 后 4096/16K/32K prefill 长期标注「A2 仍为 P0、基线缺」，本日首次拿到确定数值。注意与旧模型 Qwen3.6 的 pp4096 1463.91 ± 22.39 t/s **不是同一权重，不可连成趋势**。该值用于判断长上下文崩塌是否回归的对照基准。
2. **★ 上游 release b13269 → b13344（+75 build，12-15 五连 b13340–b13344）**：来源 `https://api.github.com/repos/ggml-org/llama.cpp/releases`。同批 PR（#34837 server/ui agent core 重构、#34836 OpenCL flash attention Adreno A7x、#34401 SYCL CUDA Inkling 2 fusions、#34832 SYCL DPAS decode、#32076 `llama_moe_cache` 去同步、#34824 server 默认采样链 prompt replay 限界、#34267 moe-cache CPU 份额）与 issue（#34833 Adreno 量化失败、#34834 Q2_0 忽略 imatrix、#33646 CI 增 gfx900/906/90c 老 ROCm release）**本机 gfx1151/RDNA3.5 Vulkan 路线零直接命中**。`git log --grep` 对 #33937/#34330/#34202/#33170/#33651/#34398/#34824 全部零命中，fork HEAD 仍 `75147a27e`（10-24），任何上游优化均未落地本机。
3. **★ llama.cpp vs Ollama 同 GPU 一手 head-to-head（排除换引擎路线）**：RX 5700 XT 8GB / gfx1010 RDNA1 / Vulkan RADV 26.1.6（非同硬件 gfx1151），Qwen3.5 9B Q4_K_M decode **51.9 vs 52.0 t/s**（差 <0.4%）、prefill 523.9 vs 504.6（llama.cpp +3.8%）；Qwen2.5 7B decode 64.5 vs 64.3、prefill 554.6 vs 556.3。来源与日期：<https://kextcache.com/llama-cpp-vs-ollama/>（2026-12-15，WebFetch 一手）。**结论：同权重下两引擎 decode 差异 <0.4%，prefill 在构建版本噪声内 → 不支持以换 Ollama 作为本机优化项**。

## 二、配置与性能判据

| 项 | 实测 | 来源 |
|---|---|---|
| model_path / 别名 | `$HOME/models/qwen4-35b-a3b-abliterated/P1Q5dense-00001-of-00002.gguf`（2 分片）/ Qwen4-35B-A3B-abliterated-P1Q5dense | `/props` + `ps` |
| ftype / size / 参数 | Q4_K-Medium / 33.13 GiB / 56.38 B；`n_embd=2048` / `n_vocab=248320` | `/props`、`/v1/models.meta` |
| n_ctx（运行 / 训练） | 524,288 / 1,048,576；`total_slots=1`；vision/video=true、audio=false | `/props` |
| speculative | `/props`=none（不可信）、`/slots[0].params`=none,draft-mtp；`-md mtp-b-em-iq4nl-outq4k.gguf --spec-type draft-mtp --spec-draft-n-max 1` | 三源交叉 + `ps` |
| 采样 | seed=-1 / temp=1.0 / top_k=20 / top_p=0.95 / min_p=0.05 / repeat_penalty=1.0 / dry=0 / mirostat=0 / reasoning_format=none / chat_format=Content-only；链 `penalties→dry→top_n_sigma→top_k→typ_p→top_p→min_p→xtc→temperature` | `/props` |
| 进程 | PID **3623146**，12-15 启动（相对昨 PID 108532 再次重启） | `ps` |
| MTP 累计 | accepted 37,603 / draft 43,838 = **85.78%**（三源交叉以 `/slots`+`ps`+`/metrics` 为准）；历史最长序列 n_tokens_max=168,886 | `/metrics` |
| decode | 62.88 / 62.10 / 63.14 → 中位 **62.88 t/s**（n_predict=64、temp0、ignore_eos、prompt_n=5） | 本机 3 次 |
| prefill 4096 | **988.98 t/s**（A2 首次补齐，prompt_n=4101 / n_predict=1 / cache_prompt=false） | `/completion.timings` |
| 引擎 | fork `llama-qwen4exp-rocmfpx` HEAD `75147a27e`（10-24），二进制 `build-vk4/bin/llama-server`，b10824 | `git rev-parse` + `ps` |
| 端口矩阵 | 8080 带 key=200 / 无 key=401；18090=200（passthrough，upstream=8080，npu8219 enabled）；8081=localrouter；其余 000 | `curl` |

**关键观察**：相对 12-15，**配置层面零漂移**（`--ngram-cache 0` 延续非今日新增，draft 头、n-max、ctx、slots、KV 均未变），仅 PID 变化。decode 62.88 较昨 67.16 为 **−6.4%，重启后负载/采样噪声带内，配置未变，不判回归**。KV 量化参数未在 `/props` 单列，标 `[UNVERIFIED]`（以历史 `-ct q8_0` 记录为准，需 `ps` 全量确认）。

## 三、出片工作台（h3）逐条结论

项目 `$HOME/drama-series-agent`，stable-diffusion.cpp 后端；检查时间 2026-12-16 05:02。

- ✅ 绿：config 存在（2717 B）、`sdcpp-git/build-vk4` 存在（build-vk6 不存在）、`$HOME/models/minimax-h3` 在位、无残留 render_shots/sd-cli 进程、`.env` 含 `SDCPP_EXTRA_ARGS="--vae-tiling"`、本地 uncensored 默认与模型目录约定均延续、`ss` 仅 18090/8080（ComfyUI 8188 无监听，符合 C++ sd-cli 架构）。
- ⚠️ 延续漂移（非今日新增）：config mtime 停 2026-11-19 06:59；B2/B4 steps=12、800×448（未回正）、母版横屏；B7 `.env` 仅面板生效（渲染脚本不读）；B12 `llm.model=Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf` 与线上 Qwen4 不一致；B13 api_key 字段空（`llm.base_url` 应走 18090）；Mesa deb 备份仍缺失。
- **h3 本轮零实质漂移**；ncnn-vulkan（1.64–1.81× 候选）本机仍未安装未测。P2 旁证：GMKtec EVO-X3 上 MiniMax H3 经 ComfyUI+ROCm 跑 1344×768 / 24 fps / 8 steps / 99.5 GB 组件——与本机 C++ sd-cli 路线不同，仅作旁证。

## 四、社区结论采纳（逐条标注本机相关性）

| 结论 | 来源 | 本机判定 |
|---|---|---|
| llama.cpp vs Ollama 同 GPU：decode 差 <0.4%、prefill 差 <4%（RX5700XT/RDNA1/非同硬件） | kextcache.com（WebFetch 一手，12-15） | **排除换引擎路线**；Ollama 无 decode 优势 |
| Qwen4-35B Q6_K on Strix Halo 48GB / b13070 Vulkan（12-13）：无 draft 44–45；Q6_K MTP sidecar prose 47 / code 69（单次 code 74.5）；Gufo+DFlash2 drafter prose 73 / code **113–119**；19.8K prompt prefill 756 t/s | llamaperf.com/report/41bcea86 | 他人实测；高级 drafter（DFlash2）是 decode 差距主因之一，本机 fork 无对应权重，不套用 |
| AMD 社区 177B MoE（Qwen3.8-Flash-Next UD-IQ4_XS 87GiB）on Strix Halo PX13 128GB：自定义 HIP fork decode 44–45（MTP draft2 接受 70–77%）vs 无 MTP 26–28；prefill 1010–1055；ROCm10 调优 pp8192 ~1075→~1215 t/s | devcommunity.amd.com | 他人实测；收益主要在 prefill 且为 HIP 路线，本机 Vulkan 不可直接套 |
| gufo 12-15 五连：`ad5b5706` lora steering 融合进 decode/prefill graph、`160ac3e3` GTT 会话状态按内存 cgroup 计费、`90318646` qwen4exp 文本 LoRA 元数据检查 | GitHub Commits API | `160ac3e3` 对应本机历史 GTT 显存分歧议题，升级时关注 |
| 中文二手：Qwen4-35B 部署指南称「b13122 重融 Vulkan qwen4exp 算子链」；KV 指南称 q8_0 每 32 值 34B、q4_0 18B，量化 V 须配 Flash Attention | leedu.ac.cn / quantized.uk（二手聚合） | b13122 已含于上游 b13344、本机 fork 不含；KV 数值仅作参考，不据此改参数 |
| HN 新帖 SphereLUT（zero-multiply，宣称 JSON 3× llama.cpp）、llama.cpp-vs-Ollama 8GB AMD | HN Algolia | 观点/展示帖，无本机可落地参数 |

## 五、可立即执行的优化清单

1. **【P1·A4】n-max 2 A/B + 人工核对**：面板改 `--spec-draft-n-max 2`，重启后 3× n64/temp0/ignore_eos，判据 decode 中位低于 62.88 或 `/metrics` 接受率 <80% → 回退 n-max1；输出质量按第六节核对后再决定常驻。
2. **【P2·n-gram 归因】** `--ngram-cache 0` 延续一日、动机仍无记录 `[UNVERIFIED]`；核对操作者意图后决定，无收益则经面板改回 256。
3. **【P0·可靠性】长上下文 decode 崩塌受控复现**（12-12 14,223 prompt→2.90 t/s，12-13/15/16 未复现）：用独立 `llama-bench -p 1024,4096,16384 -n 64 -pg 1024,4096,16384 -r 3` 分级复现，禁在生产 slot 直接跑超长 prompt；出现断崖即记录并保留 P0。本机 fork 缺 #33836 等 QSA 合入，gfx1151 有 fp16 走 f16 路径，不直接归因 #33937。
4. **【观察】** 确认 KV 量化与 Flash-Attention 实际值：`ps aux | grep llama-server` 查是否含 `-ct q8_0` / `--flash-attn`；当前 `/props` 未单列，标 `[UNVERIFIED]`。
5. **【P1·C2】升级 fork 正确姿势（本轮不执行）**：上游 b13344 多 2,500+ build 但近 24h 优化多为 SYCL/Adreno/CUDA（本机不命中）；前置：①Mesa deb 备份（当前 `/var/cache/apt/archives/*mesa*` 为空）；②#32528 + #33651 **成对**合入；③git worktree + cherry-pick 后 `cmake --build build-vk4 --target llama-server`；④A/B 后经面板切换。禁整包、禁裸跑。
6. **【P2·h3】** config 停 11-19、steps=12/800×448、llm.model 旧名；改前 `cp -a $HOME/drama-series-agent/config.json /tmp/config.bak`。

## 六、风险与验证

- **MTP 输出质量（P0 人工核对）**：llama.cpp **#27950 经 GitHub API 核实 Not Found**（延续 12-14/15，无法溯源、不作依据）；替代证据 **#34491**（同硬件 gfx1151 + Qwen4-35B，跨构建 KLD ≈ Qwen3.6 的 4×：0.0325 vs 0.0080，疑 MoE router top-k 边界敏感）。**高接受率 ≠ 输出正确**，n-max≥2 的 A/B 必须人工核对固定 prompt 逐字输出。
- **性能口径**：本机数字为本轮现场实测；社区数字均「他人实测，待本机验证」，量化档/上下文/构建不同，禁止直接横比下结论。A2 4096 基线 988.98 仅对本 draft 头与 512K ctx 有效。
- **配置漂移**：`--ngram-cache 0` 与 KV 量化参数均标 `[UNVERIFIED]`。
- **Mesa 升级红线**：社区「Mesa 25→26.1 修 GTT」案例方向相反，本机 26.2.x 曾致 gfx1151 性能退化/全崩，**禁据此外推升级**。
- **回滚方案**：面板参数改动前记录原值；本轮已记录 n-max=1、ngram-cache=0、ctx=524288、slots=1、draft=mtp-b-em-iq4nl-outq4k.gguf，可逐项回退。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
