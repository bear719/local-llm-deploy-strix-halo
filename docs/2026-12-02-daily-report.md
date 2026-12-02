# 本机大模型运行快照 · 2026-12-02

> 来源：本机每日自动探测（免登录 HTTP API + `ps` / `rocm-smi` / `vulkaninfo` / `apt-mark` / git），探测窗口 05:00–05:03 CST。
> 外部数字标注【事实】或【他人实测，待本机验证】；本篇只保留对部署有复用价值的结论。

---

## 一、当前基线（无变更）

| 项 | 实测 | 来源 |
|---|---|---|
| 进程 | PID 连续运行 3 天 20 h，未重启 | `ps` |
| 模型 | Qwen3.6-35B-A3B-Q5_K_P，26.10 GiB / 34.66B 参数 | `/props` + `/v1/models` |
| 上下文 / 槽位 | 262144 / 262144，`total_slots=1` | `/props` |
| decode 三测 | 65.99 / 69.00 / 68.01 → **中位 68.01 t/s**（`n_predict=64`、temp 0、`ignore_eos`；GPU 60°C / 68%） | `/completion` |
| MTP 接受率 | **86.16%**（83,220 / 96,594，进程累计；与昨 85.63% 非同条件，不 declare 提升） | `/metrics` |
| MTP 三源交叉 | `/props.speculative.types=none`（不可信）；`/slots[0].speculative=true` + `params."speculative.types"="none,draft-mtp"`；`ps` 含 `-md ...MTP-ONLY... --spec-type draft-mtp --spec-draft-n-max 2` | 本机三源 |
| 显存 | VRAM 53.44 / 96 GiB（55.6%），较昨 43.74 GiB 增 9.7 GiB，系运行期 KV/缓存增长，配置未变 | `rocm-smi` |
| 代理链 | 18090 `passthrough` → 8080；`/health` 200 | 本机 curl |
| GPU 栈 | RADV STRIX_HALO / Vulkan 1.4.335 / Mesa 26.0.8（6 包 hold） | `vulkaninfo` + `apt-mark` |

decode 68.01 vs 昨 70.38 落在历史 65–88 t/s 噪声带内，**不判定为回归**。prefill 可比基线仍是 12-01 `llama-bench -p4096 = 1463.91 ± 22.39 t/s`；今日短样本 prompt 仅 5–57 token，三测 72.48/11.27/10.78 t/s **不可比，不引用**。

模型 C（Flash-Next）清单文件仍不存在，在盘为 imatrix-v2（88G）+ MTP-ROCmFP4-FAST（2.3G），**离线**，无新模型需调研。

---

## 二、上游 b12868 → b12904：Vulkan int8 MMQ 优化（未落地）

【事实】上游发布 `b12904`（12-01T20:13Z），本机落后 **2080 build**。核心变更 #32528 已 merged：

> `vulkan: reduce cm1 int8 MMQ performance gap between AMD shader compilers - part 1: accumulate folding`

【他人实测，待本机验证】7900 XTX / 9070 XT 上 pp512/pp2048 提升 **+3.36% ~ +14.69%**（依量化类型）；机制为 fma 折叠 + RDNA3 wave32 magic-bias 转换 + LDS `uvec4` 访问。**限定 int8 MMQ 路径**——本机 Q5_K_M 是否命中该路径未经 A/B，`git log --grep 32528` 确认**未落地本机 fork**。仅列 P1 候选，不直接升级。

其余 PR 逐条判定：

| PR | 状态 | 内容 | 本机相关性 |
|---|---|---|---|
| #33413 | open | 双 Vulkan 设备 tensor split 下长 prompt 后 decode 慢 3×（5.0→15.2 t/s）；allreduce host staging buffer 只增不减 | 作者 780M + RTX 2000 Ada 双卡；本机**单 APU 单设备不适用**，仅记 Vulkan 已知陷阱 |
| #33482 | open | HIP staged uploads for mmapped weights | 本机 Vulkan RADV 不适用 |
| #33248 | open | MoE disk-backed host cache | 维持 A1 判定（全 offload 下不适用），不加参数 |

升级前置（如需 cherry-pick）：v1.1.0 已破坏 `llama_batch` API，且本机 fork 依赖私有 ggml type 101（ROCmFP4），**整包升级会废掉模型 A/C**。先备份 mesa deb（10-24 事故教训），再 `git log --grep='32528' --oneline FETCH_HEAD` 确认 commit。

---

## 三、出片侧（minimax-h3）：时长是比分辨率更大的成本杠杆

配置 mtime 仍 11-19，B0/B1/B3–B7/B9–B11 全绿，B2（steps 12 / 800×448 横屏）/ B8（8188 无监听）两项漂移延续。

【他人实测，待本机验证】魔搭社区 AMD 云 48G Radeon H3 实测（<https://modelscope.cn/posts/438808>）：

| 配置 | 耗时 | 显存 |
|---|---:|---:|
| 8 步 + Turbo LoRA | **263.3 s** | 20.43 GiB |
| 20 步无 LoRA | 618.9 s | 20.29 GiB |

省 **57.5%** 时间；672×384 下 8 步 80.5 s / 20 步 175.2 s，揭示「**17 s 固定开销 + 每步 7.9 s**」结构。同文：5 秒 124 帧 → 10 秒 243 帧，耗时 **4.82×**——**时长对成本的影响大于分辨率**。本机 4 步 LoRA 实测 5.5× 提速方向一致，但跨平台（ComfyUI + 独显 int8），仅作参数视野，不直接替换本机 sd.cpp 配置。本机合规预算仍 `576×1024 / 90 帧 / 3.75s`；默认 duration 9.4167 s 偏长。

档位切换用现成脚本，不直接改 `config.json`：`render_profile.sh show`；draft 档须带环境变量 `SDCPP_LORA_SCALE=1.0`（config 内 `lora_scale=0.0` 会被 CAPABILITIES 夹回）。

---

## 四、投机深度三源证据：维持 n-max=2

1. 本机显存与 86.16% 接受率支持现状。
2. 【他人实测】3090 上 `n-max 4` 在 4 槽池 `failed to create MTP context`；2 槽 `n-max 2` 为速度与显存平衡点。
3. 【他人实测】ngram 单独开启中文自由问答 **96.1 < 基线 100.1 t/s**；投机端到端盈亏交叉点约 970 输出 token。

结论：不加 `--spec-type ngram-mod`，不改 `p_min`（fork 默认 0.0），维持 `--spec-draft-n-max 2`。ngram-mod 在 JSON 场景接受率 79%→10.9%、native MTP 不受影响的结论不变。

---

## 五、社区与 HN 视野（均为二手或事实记录，无本机性能数字）

- Radeon 780M 跑 35B-A3B（llama.cpp b12464 / Vulkan / `-fa on` / `q8_0 KV` / Q4_K-IQ4_XS + MTP Q4_K_M）：prefill 359、decode 26 t/s；8 GiB VRAM + 27 GiB GTT，量化档位低于本机。
- AMD RDNA 补丁集 `llama-cpp-rdna-boosts`（19 补丁，gfx1151 在列）：预填 700→1300、decode 35→55 t/s（R9 7000 系）——**HIP/ROCm 专用，本机 Vulkan RADV + 私有 fork 不可套用**。
- Flash-Next MTP draft 需 b11564+，`-md` 即可自动识别；Q4_K_M 4K 权重 79.3 GB（估算非实测），本机 imatrix-v2 88G 在其量级内。
- HN 12-01 新帖 `llm-systems-manager`（llama.cpp / vLLM / sd.cpp 仪表盘 + 路由网关 + benchmark + 能耗统计），功能与本机 MCSManager + docproxy + `/metrics` 重合，**无性能数字，不引入**。AMD fork 帖热度 449→450。

---

## 六、风险与验证（复用条目）

1. **接受率 ≠ 输出正确**：86.16% 意味约 13.84% draft token 由主模型纠偏；结构化输出须固定 prompt 逐字对照。#27950 的 fix 已随 fork commit `a515d6093` 落地，**不再视为未解风险**。
2. **性能波动不可解读为回归**：任何变更必须三测取中位，固定 `-p/-n/-r/-fa/-ub/-ctk/-ctv`；先 `pgrep -c sd-cli` 确认无渲染争用。
3. **Mesa 26.2.x 禁升级**：10-24 事故致 `VK_ERROR_INITIALIZATION_FAILED`，旧版 deb 已 404 无法回退；保持 6 包 hold。
4. **渲染串行铁律**：sd-cli 与 llama-server 共用 96 GiB carve-out，渲染必须经 gpu_arbiter（`need_gib=64`）或面板暂停 llama，禁止并发两个 sd-cli。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
