<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-05

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / 源码 grep / 公开 issue 与 PR）。外部数字分【事实】（一手接口/源码）与【他人实测，待本机验证】；本篇只保留对部署有复用价值的结论。

---

## 一、硬件口径（权威值）

AMD Ryzen AI MAX+ 395（Strix Halo / gfx1151 / Radeon 8060S），16 核 32 线程。`rocm-smi` 实测 `VRAM Total = 103079215104 B = 96.00 GiB`（BIOS UMA carve-out），物理统一内存约 126.5 GiB。早期「107 GiB / 32 GB」口径作废。

## 二、抓取通道方法论

1. 本机接口：`curl 127.0.0.1:8080/{props,v1/models,slots,metrics}`；自 11-23 起 8080 强制鉴权，无 key 返回 401，key 从本机密钥文件读取。
2. `raw.githubusercontent.com` 在本机 HTTP 000 不可达 → 改用 **GitHub Contents API** 取源码，已验证可用。
3. 一手（GitHub API / 本机源码）优先于二手（搜索摘要）；二手一律标注「他人实测，待本机验证」。
4. 停用且不恢复：站内直采、Reddit、`gh` CLI、WebFetch 抓搜索页。

## 三、运行方案快照（无重启，同一进程跨日）

| 项 | 值 |
|---|---|
| 模型 | `Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf`，Q5_K_M，**26.10 GiB**，34.66B 参数（MoE） |
| 上下文 | `n_ctx = n_ctx_train = 262144`，`total_slots = 1` |
| 模态 | text + vision + video，audio=false |
| 二进制 | `b10824-75147a27e`（fork HEAD `#29797`） |
| 显存 | 41.73 GiB / 96 GiB（较昨 +6.73 GiB，运行期增长） |
| 启动关键参数 | `-md ...MTP-ONLY-Q4_K_M --spec-type draft-mtp --spec-draft-n-max 2 -ngl 999 -c 262144 -np 1 -b 4096 -ub 1024 -ctk/-ctv q8_0 --context-shift --cache-ram 16384 --ctx-checkpoints 16` |

**MTP 四源交叉判据（高复用）**：`/props.speculative.types=none` 恒不可信。只用 `ps` 启动参数 + `/slots[0].params`、`/metrics` 计数器、`/v1/models` 交叉验证。本日 draft 46541 / accepted 40937 = **87.94%**（累计自 12-03 06:59，与短窗口不可连成趋势）。

## 四、性能与判定纪律

- decode 中位 **79.20 t/s**（78.52 / 79.20 / 79.24；`temperature=0`、`ignore_eos=true`、`max_tokens=64`）。
- 配置零变更 + 无重启 + GPU 55–59 °C 时，79.20 对昨 88.40（−10.4%）判为**短样本波动，不 declare 回归**。趋势须同 prompt、同缓存状态连续 3 日采样。
- `prompt_n=4` 命中缓存时 prefill 不可比；4K 基线仍为 12-01 的 **1463.91 ± 22.39 t/s**。
- 16K/32K prefill 补测命令：`llama-bench -p 16384→32768 -n 0 -r 3 -ngl 99 -ctk/-ctv q8_0 -fa on`。

## 五、★ 环境变量结论的核验规则（本日最重要纠正）

二手资料称 `GGML_VK_FA_QTOK_FOLD=1` 是 #30190 的开关 —— **证伪**。合入提交 `2f94007cc...` 实际变量名为 **`GGML_VK_FA_QTOK_FOLD_DISABLE`**（功能默认开启，变量存在即关闭；PR #30190 于 2026-11-30 合入）。本机 fork 全树 grep `QTOK_FOLD` **零命中**。

规则：**环境变量的作用必须以合入后的源码为准，不能以二手转述写入启动命令。** 未来 cherry-pick 该 PR 时，默认不设变量即为启用。

## 六、上游动态（他人实测，不可直接套用）

| 编号 | 结论 | 本机判定 |
|---|---|---|
| #33743 | Qwen4 单传 `reasoning_effort=off` 触发 500，须同时给 `enable_thinking=false` | 印证代理注入必要性 |
| #33744 | JSON 输出在开放字符串 27 token 处采样 EOS；prompt 冒号加空格使 29/30 失败→0/15 成功 | 结构化输出须人工校验 |
| #33673 | MTP depth≥2 + parallel 2 时 CUDA 6/6 崩溃 | 本机 Vulkan + np1 不命中，维持 n-max=2 |
| #33738 | `--spec-busy-max N` 在 R9700 4 并发总吞吐 −15% | 本机 np1 无收益，默认 0 |
| #32585 | 限 gfx1151 + coopmat1 + F16 K/V + 128 宽头 + ≥2048 KV 行，32K +4.9% | 本机 Q5_K_M + q8_0 KV 不满足，收益不可外推 |
| #33695 | Qwen4 DFlash2：代码 87% 接受 / 199→428 t/s，散文 17% / 200→196 t/s（反慢） | 只作方向参考 |

上游 b12995，本机落后约 **2171 build**；10 个候选 PR 全未落地。

## 七、运维红线

- 渲染串行：sd-cli 与 llama-server 共用 96 GiB carve-out；出片必须经 `gpu_arbiter`（`need_gib=64`）或面板暂停推理实例，禁止并发两个 sd-cli。
- `render_shots.py --purge` 非事务；试渲染前手动备份 `shots/<id>`。
- 驱动升级前备份 Mesa deb 并用 `vulkaninfo` 验证；Mesa 26.2.x 曾致本机 Vulkan 全崩。
- `--host 0.0.0.0` 延续 **57+ 日**未收窄，8080 已有 key 鉴权。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
