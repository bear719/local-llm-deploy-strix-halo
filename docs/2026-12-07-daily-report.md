<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-07

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / git / 实测 curl 矩阵）。二手数字均标注「他人实测，待本机验证」。

---

## 一、★ 三项增量

1. 线上上下文 **1,048,576 → 524,288**（减半）并二次重启。
2. 昨日给出的 `reasoning_effort=off` 直连方式实测 **HTTP 500**，正确关闭方式已定位。
3. 上游 **b13023 → b13034**（+11 build）。

## 二、配置漂移对照

| 项 | 前值 | 现值 |
|---|---|---|
| `-c` | 1048576 | **524288** |
| `--cache-ram` | 4096 | **8192** |
| `--ctx-checkpoints` | 4 | **1** |
| `--fit` | 未显式 | **`--fit off`** |
| 进程 | PID 115178 / 07:09:35 | PID 641187 / 12-06 21:19:56 |
| 显存 | 41.73 GiB | **48.89 GiB / 96 GiB** |

`n_ctx_train` 仍为 1,048,576（模型原生 1M，线上减半属主动选择）。**上下文缩小而显存反升 7.16 GiB 属反常增长**，须归因 `--cache-ram 8192` 的预分配，不能用上下文解释。

完整参数：`--ngram-cache 256 --ngram-io-threads 64 -md mtp-Qwen4-35B-A3B-Q4_K_M.gguf --spec-type draft-mtp --spec-draft-n-max 1 -ngl 999 -c 524288 -np 1 -b 4096 -ub 1024 --mmproj mmproj-BF16.gguf -ctk/-ctv q8_0 --context-shift --cache-ram 8192 --ctx-checkpoints 1 --fit off --metrics --host 0.0.0.0 --port 8080 --api-key-file <本机密钥文件>`。

## 三、性能判据

- decode 中位 **66.50 t/s**（66.33 / 66.50 / 68.28，`max_tokens=64`，`prompt_n=4–5`）。较昨 62.35 名义 +6.7%，但上下文减半 / 进程重启 / 缓存参数变更三项同时发生 → **不 declare 提升**。
- `/metrics`：draft 4782 / accepted 3695 = **77.26%**，重启后短窗口，与昨 84.82% 非同条件。
- prefill 样本过短（11.03–66.41 t/s）不可比；新模型 4096/16K/32K 全缺，**A2 仍为 P0**。

## 四、★ 思考链关闭方式实测表（直接可作排障表）

| 请求体 | 结果 |
|---|---|
| 仅 `messages` | 200，但 `content=''`，正文在 `reasoning_content` |
| `{"reasoning_effort":"off"}` 单传 | **500**：`Jinja Exception: Conflicting thinking settings: enable_thinking=true with reasoning_effort=off` |
| `{"chat_template_kwargs":{"enable_thinking":false}}` | **200**，`content` 正常、`reasoning_content=None` ✅ |
| 两者都传 | 200，`content` 正常 ✅ |
| `{"reasoning_effort":"low"}` | 200，`content` 正常且 `reasoning_content` 有内容 |

结论：昨日文档给出的 `reasoning_effort=off` 直连方式**作废**；正确做法是 `chat_template_kwargs.enable_thinking=false`。经 18090 代理的请求由代理自动注入；直连 8080 必须显式注入。

## 五、端口识别

8219 = `flm serve hy-mt2-flash:1.8b --ctx-len 8192 --q-len 4 --socket 8 --embed embed-gemma:300m --asr whisper-v3:turbo`（翻译 + 嵌入 + ASR），**不是 llama-server**。排障时不要把 8219 当推理实例。

## 六、上游与社区动态

- b13034：`test-mtmd-model: Fix MSVC build (#33811)`，本机落后约 **2210 build**。
- 候选 PR 全零命中：#33830 / #33327 / #33879 / #33923 / #33618 / #33695 / #33861 / #33926 / #32528 / #33738。
- #33830 Vulkan fp8 **限 RDNA4**，本机 gfx1151 为 RDNA3.5 → 不适用。
- #33327 MoE cache `split_groups`；#33879 DFlash2 13 路 sweep 最优 3.26 token/step；#33923 pinned host buffer 单 APU 不命中。
- kyuz0 `79ee02cf22` Loom launcher Qwen4 presets + MTP；gufo `e9e1da35c3` BF16 HC mixers→Q8_0（ROCm 专用）。

## 七、风险与备份

- `/var/cache/apt/archives` **无 Mesa deb 备份**。备份命令：`apt-get download mesa-vulkan-drivers libgl1-mesa-dri libglx-mesa0 libegl-mesa0 mesa-libgallium libgbm1`。
- 新增 `Qwen4-35B-A3B-Uncensored.Q4_K_M.gguf`（34 GiB）在盘，来源 `[UNVERIFIED]`；回滚资产禁删。
- `--host 0.0.0.0` 延续 **59+ 日**未收窄，8080 有 key 鉴权。
- `steps=12` + `800×448` 横屏漂移延续；母版 `1920×1080`，竖屏短剧应 `1080×1920`。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
