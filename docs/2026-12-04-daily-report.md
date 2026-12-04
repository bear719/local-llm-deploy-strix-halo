# 本机大模型运行快照 · 2026-12-04

> 来源：本机每日自动探测（HTTP API + `ps` / `ss` / `rocm-smi` / `vulkaninfo` / `apt-mark` / git），探测窗口 05:00–05:12 CST。
> 外部数字分【事实】（一手接口/源码）与【他人实测，待本机验证】；本篇只保留对部署有复用价值的结论。

---

## 一、运行基线：系统级重启，不是服务单独重启

| 项 | 实测 | 来源 |
|---|---|---|
| **重启真因** | `uptime -s` 与 `who -b` 均为 **2026-12-03 06:58:54**（系统重启）；llama 与 localrouter 随后自动恢复。上一快照把进程变更记为服务重启，本日订正 | `uptime -s`、`who -b`、`ps` |
| 模型 / 量化 | Qwen3.6-35B-A3B Q5_K_P（26.10 GiB / 34.66B，MoE） | `/v1/models` + `/props` |
| 上下文 / 槽位 | 262144 / 262144，`total_slots=1`；启动参数与上日完全一致 | `/props` + `ps` |
| decode 三测 | 88.83 / 88.40 / 88.10 → **中位 88.40 t/s**（`n_predict=64`、temp 0、`ignore_eos`），位于历史 65–88 区间上沿 | 本机 HTTP API |
| MTP 四源交叉 | `/props` 为 `none`（不可信）；`/slots.speculative=true` + `types="none,draft-mtp"`；`ps` 含 `--spec-type draft-mtp --spec-draft-n-max 2`；`/metrics` draft 2562 / accept 2239 = **87.39%**（重启后短窗口）。单轮 draft 44–45 / accept 40 与该值相符 | 四源交叉 |
| 显存 | 35.00 / 96 GiB（上日 36.59） | `rocm-smi` |
| **8081 身份订正** | 8081 是 `jev-local/router.py` 的 localrouter，`/health` 返回 200、`/v1/models` id=`auto`；上一快照记为 404 是探针口径错误 | `ss -ltnp` + `/proc/<pid>/cmdline` |
| 8219 判据 | NPU 微服务 `/health` 返回 404 但端口在监听，属正常；`npu_enabled=true` 不与之冲突 | 本机 curl |
| GPU 栈 | RADV STRIX_HALO / Vulkan 1.4.335 / Mesa 26.0.8（6 包 hold） | `vulkaninfo` + `apt-mark` |

88.40 t/s 与上一快照 75.83 t/s 的差异伴随系统重启、KV/缓存清空，配置零变更，**不 declare 提升**；prefill 仍以 12-01 的 pp4096 **1463.91 ± 22.39 t/s** 为唯一可比基线，本日 prompt_n=34/4/4 不可比。

排障纪律：判断重启层级时先看 `uptime -s` / `who -b`，再比对进程 `lstart`；仅看进程 PID 变化会把系统级重启误判为服务重启，进而误读 MTP 计数器。

---

## 二、【事实】上游 b12969：qwen4 进入主线，但不等于本机模型可用

- release **b12969**（2026-12-03T19:27:12Z）核心为 `model: qwen4 (#33626)`，PR 于 12-03 18:18Z merged。来源：<https://github.com/ggml-org/llama.cpp/releases/tag/b12969>、<https://github.com/ggml-org/llama.cpp/pull/33626>。
- 改动 9 个文件（`src/models/qwen4exp.cpp`、`common/parsers/qwen3-coder.cpp`、`conversion/qwen4exp.py`、`gguf-py/gguf/constants.py`、新增 `models/templates/Qwen4-35B-A3B.jinja` 等），**未触及 Vulkan 后端与量化类型**。来源：<https://api.github.com/repos/ggml-org/llama.cpp/pulls/33626/files>。
- 本机 fork HEAD 仍为 `75147a27e`（b10824），`git log --all --grep='33626'` 无命中。fork 早前已有 qwen4exp 路径，但**私有 ggml type 101（ROCmFP4）仍需 fork**；离线 Flash-Next imatrix-v2 变体不会因上游 qwen4 落地而自动可用。
- 版本差：b12930 → b12969（+39 build），累计落后约 **2145 build**。v1.1.0 破坏 `llama_batch` API，维持「只逐 PR cherry-pick、禁整包升级」。

### Vulkan 相关新候选筛查

| 候选 | 内容 | 本机判定 |
|---|---|---|
| PR #33221（merged） | Vulkan subgroup shader for pool1d，Intel ANV 上 Mellum 2.1 的 pool1d 4.48 → 0.28 ms | 本机 35B-A3B 无同类宽 pool1d，无收益 |
| issue #33326（open） | RDNA3 / RADV 上 `MUL_MAT_ID` 不支持 NVFP4，Inkling-2-Mini 11.4 GB 专家权重滞留 CPU，即使 `-ngl 999` | 当前 Q5_K 模型不受影响；离线 FP4 变体列观察项 |
| PR #33450 / #31156 | KV cache 跟随 `-ot`；按拓扑缓存计算图 | 本机未用 `--override-tensor`，Vulkan 不直接受益 |
| issue #33631 | memory breakdown 单列输入层权重 | 诊断改进，非性能项 |

上述候选经 `git log --oneline --all --grep` 核验**全部未落地本机**。

---

## 三、【一手证据】MiniMax-H3 备选引擎 h3-ncnn-vulkan：同 Vulkan、跨 GPU 的 A/B

`nihui/h3-ncnn-vulkan` release `20261201`（2026-12-01T15:23:57Z，Linux CLI ZIP 13.2 MB）README 给出同 GPU 内直接 A/B（【他人实测】，RX9060XT / RDNA4，**非本机 gfx1151**）：

| 场景（832×480） | stable-diffusion.cpp Vulkan 20261127 | h3-ncnn-vulkan 20261201 | 比值 |
|---|---:|---:|---:|
| T2VA 124 帧，第 2 步 s/it | 83.81 | 51.15 | **1.64×** |
| FL2VA 56 帧，step s/it | 46.19 | 25.50（rough 0） | **1.81×** |
| FL2VA rough 3（冻结 K/V 缓存） | — | 19.43 | 2.38×（可能改变运动与声音） |

来源：<https://github.com/nihui/h3-ncnn-vulkan/readme>、<https://github.com/nihui/h3-ncnn-vulkan/releases/tag/20261201>。

适用边界：同为 Vulkan、无需 CUDA/PyTorch/Python，支持 LoRA 与权重流式加载；但 GPU 为 RDNA4 独显，本机为 RDNA3.5 APU；权重 T2VA 约 128 GB、含 FL2VA+Ref2VA 约 206 GB。**本机未安装、未实测，不进生产链路**，仅列 P1 A/B 候选：须暂停 llama 后单进程试跑，同分辨率/帧数比 s/it；rough 3 不得用于成片。

本日出片配置零漂移：sd.cpp Vulkan `build-vk4`、steps 12 / 800×448 横屏 / cfg 1.0、并发 1、`need_gib=64`；B2 / B8 延续。

---

## 四、同硬件仓库与社区视野（无本机数字）

- `gufo-org/gufo` 12-03 五连提交：Loom SDK 0.3.0、qwen38-flash-next 贪心复制续写、CPU 采样核心迁 Rust、线程共享 state page pool 竞态修复、失败 forward 后清理 executor state。与 Flash-Next 同族但属 gufo 引擎，非本机 llama.cpp fork。来源：GitHub commits API。
- kyuz0 工具箱最新仍为 12-01 Loom；Nathanw1014 / drluoto 无新提交；kingjones777/MTP-Heads-GGUF 连续第 10 日 404。
- 【他人实测，二手】Turbo LoRA 检查点：`step600_ema` 适合 6–8 步、小运动；4 步 + 快速运动可能拖影，回退 `4step_ema_ckpt850`。另有 Sulphur-3（H3 微调版）主张 ≥20 步且**不要叠加 Turbo LoRA**。两者模型与立场不同，仅作对照，不改本机配置。
- BasinKV 上日结论不变：需 CUDA graph / PCIe UVA，本机 Vulkan APU 不可套用。

---

## 五、风险与验证

1. **接受率跨重启不可比**：87.39% 与上一快照 68.89% 分属两个系统启动周期，不判趋势；结构化输出仍须固定 prompt 逐字核对。
2. **跨硬件数字禁入生产参数**：h3-ncnn-vulkan 1.64–1.81× 来自 RDNA4 独显；上日 `GGML_VK_FA_QTOK_FOLD` 经源码核验不存在；BasinKV 依赖 CUDA。三者均不得直接改本机配置。
3. **上游 qwen4 ≠ 模型 C 可用**：#33626 不含 Vulkan kernel 与私有 FP4 类型，离线 imatrix-v2 不得据此上线。
4. **Mesa 26.2.x 禁升级**：保持 6 包 hold；升级前须备 deb 并用 `vulkaninfo --summary` 验证。
5. **渲染串行铁律**：sd-cli 与 llama-server 共用 96 GiB carve-out；h3-ncnn 试跑同样须先经面板暂停 llama，或由 gpu_arbiter（`need_gib=64`）接管。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
