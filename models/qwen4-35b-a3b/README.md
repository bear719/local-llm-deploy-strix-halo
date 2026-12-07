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

## 禁止事项

- 不得启用 `GGML_VK_DENSE_WAVE32`：本 fork 缺 coopmat tile 同步修正，`=1`/`=2` 均产生数值错误与虚高速度；此前「+13.5%」结论已作废。
- 不得用短 prompt 的 `prompt_per_second` 判定 prefill；22 token 样本读出 45 t/s 是固定开销伪值。
- 不得仅凭 `timings.predicted_per_second` 验收内核/量化改动；必须同时跑质量探针。
- 模型权重、量化规则全文、面板配置备份不随本仓库分发。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
