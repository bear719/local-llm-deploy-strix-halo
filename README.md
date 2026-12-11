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

## 近期专题（2026-12-08 ~ 12-11）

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

## 禁止事项

- 不得启用 `GGML_VK_DENSE_WAVE32`：本 fork 缺 coopmat tile 同步修正，`=1`/`=2` 均产生数值错误与虚高速度；此前「+13.5%」结论已作废。
- 不得用短 prompt 的 `prompt_per_second` 判定 prefill；22 token 样本读出 45 t/s 是固定开销伪值。
- 不得仅凭 `timings.predicted_per_second` 验收内核/量化改动；必须同时跑质量探针。
- 模型权重、量化规则全文、面板配置备份不随本仓库分发。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
