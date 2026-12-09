<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-08

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / git / `llama-server --help` / 实测 curl 矩阵）。二手数字均标注「他人实测，待本机验证」；`[UNVERIFIED]` 项不作决策依据。

---

## 一、★ 三项增量

1. **DFlash2 投机 2.43× 一手核验**（最大）：lemonade issue #4293 全文（作者实测，同硬件 gfx1151 / ROCm b12817 hipBLASLt）。本机 fork `--help` 确认支持 `draft-dflash` / `draft-dspark`，但模型目录 `*dflash*` 零命中 → 新增 P1 下载 + 兼容性 A/B 候选。
2. **1M 上下文 + MTP 硬约束**（二手聚合）：1M 下开 MTP 触发 `failed to allocate compute buffers`，须改 q4_0 KV 并关 MTP；本机 512K + q8_0 + MTP 保持不变。
3. **上游 b13034 → b13053**（+19 build），release 核心 `#33267 vulkan: flash attention split_k and MLA optimizations`（12-07 合入，本机后端相关但 Qwen4 GQA 收益未知，未落地）。

## 二、配置与性能判据

线上配置（MCSManager 面板托管，禁止裸跑）：`P1Q5dense` 两分片，33.14 GiB / 56.38B 参数（含 20B PLE + 2B MTP），`-c 524288`，`total_slots=1`，`-ctk/-ctv q8_0`，`--ngram-cache 256 --ngram-io-threads 64`，`--cache-ram 8192 --ctx-checkpoints 1 --fit off`，`--spec-type draft-mtp --spec-draft-n-max 1`，`--metrics --host 0.0.0.0 --api-key-file <本机密钥文件>`。进程 12-06 21:19:56 启动，**未重启**，与昨同。

| 指标 | 数值 | 条件 |
|---|---|---|
| decode 中位 | **62.57 t/s**（62.57 / 63.95 / 60.43） | n=64、temp=0、ignore_eos、prompt_n 4–52 |
| prefill | 156.45 / 10.95 / 10.93 t/s | prompt_n=52 / 4 / 4；短样本不可比，新模型 4096 基线仍缺 |
| MTP 接受率 | **85.25%**（accepted 38,580 / draft 45,254） | `/metrics` 启动累计（进程 1d07h）；昨 77.26% 为重启短窗口，非同条件 |
| VRAM | 44%（≈ 42 / 96 GiB） | GPU 推理时 58°C / 51% |

decode 较昨 66.50 名义 −5.9%，落在历史 60–88 噪声带内，**不判回归**；MTP 与昨非同窗口，不连趋势。

## 三、★ 本机 fork 开关一手核验（`llama-server --help`）

实测存在但**当前均未启用**：`-lm/--load-mode`、`-lzm/--lazy-mode`、`--ngram-on-disk`、`-mp/--model-ple`、`--moe-cache-mib`、`--spec-type ...draft-dflash,draft-dspark...`。本机只用 `--ngram-cache 256`（磁盘行缓存）与 `--ngram-io-threads 64`。社区 `--load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU` 可把 20B PLE 留在内存/SSD，列为 P2 评估，须先确认 P1Q5dense 的 Engram 张量布局。

## 四、★ 投机后端候选：DFlash2（未实测）

lemonade #4293（一手，同硬件 gfx1151 / Windows 11 / ROCm b12817）：`Qwen3.6-35B-A3B-UD-Q4_K_XL` + 544 MB Q8_0 draft，`--spec-type draft-dflash --spec-draft-n-max 7` → B=1 decode **34.79 → 84.61–97.1 t/s**（3/3 真实编码/JSON/死锁测试通过）。

本机判定：fork 支持 `draft-dflash` 但权重零命中；先下载到 `$HOME/models`（用户铁律），**不改动线上实例**。两点未验证：① 该 draft 头为 Qwen3.6-35B-A3B 训练，与 Qwen4 P1Q5dense 词表/架构兼容性 `[UNVERIFIED]`；② 该实测为 ROCm/HIP 路线，本机 Vulkan RADV 倍数不可直接套用。下载后仅做离线 smoke test，禁止直接进生产。

## 五、上游与社区动态

- 上游 b13053（2026-12-07T20:52:38Z），本机 fork 仍 b10824-75147a27e（2026-10-24），**落后约 2229 build**。
- `git log --all --grep` 判定 `#33267 / #33626 / #32224 / #32528 / #33738 / #33248 / #33999` 全部未落地本机 fork。
- **1M + MTP 硬约束**（二手聚合，微信公众号 2026-12）：512K + q8_0 KV + draft-2 ≈ 120 t/s；1M + MTP 触发 `failed to allocate compute buffers`，须 q4_0 KV 且关 MTP。本机档位与甜点一致，**禁止把 `-c` 直接拉 1M 并保持 MTP**。
- 同硬件 Strix Halo Qwen4 ROCm 基准（AkitaOnRails 12-04，二手聚合）：UD-IQ4_NL + draft-mtp n2 → decode 44.9→65.2 t/s（MTP +40.5%）、32K prefill 974 t/s、32K 冷 TTFT 43.5 s、最低剩余 VRAM 37.6 GiB；llama.cpp 比 Strata v0.2.26 HIP 快 1.5–2.9×。本机 62.57 与之量级接近（量化与后端均不同，不作同条件比较）。
- 24GB 卡量化档位（阿里云 12-05，二手聚合）：RTX 3060 12G + UD-IQ2_XXS + `-cmoe --moe-cache-mib 2800` → 37→71 t/s；UD-Q4_K_M 占满显存不推荐。本机 APU 96 GiB 池，不适用该显存压力下结论。
- 关键仓库 12-07 提交：`kyuz0` 五连（Qwen4 Loom1M memory budget / 原生 Qwen HTTP launch + fixed-output），`gufo` 五连（DFlash2 GGUF 安装 / Q8_1 block size 修正）——均 ROCm/Loom 路线，本机 Vulkan 不适用，列认知项。
- PR/issue（12-07）：open `#30641`（Vulkan q8/q4 KV FA，Intel Xe 限定）、`#33058`、`#33578`、`#33754`、`#29672`、`#33248`；merged `#33999`（Metal F8，本机不适用）；issue `#27560`（Windows/Vulkan 崩溃）、`#32160`（三值权重）。

## 六、出片侧（h3 配置零漂移）

`$HOME/drama-series-agent/config.json` mtime = 2026-11-19 06:59（未变）。B0/B1/B3/B5/B6/B9/B10/B11 正常；延续漂移：**B2** `steps=12` + `800×448` 横屏（既定档 576×1024 / 20 步）、**B4** 母版 `1920×1080` 横屏（竖屏短剧应 1080×1920）、**B7** `.env` 的 `SDCPP_EXTRA_ARGS` 仅 API 面板路径生效，`render_shots.py` 不加载 `.env`、**B8** `comfyui_url=8188` 残留（8188 无监听，噪音项）、**B12** 业务模型名仍指旧 Qwen3.6，与线上 alias 不同步（不影响请求，仅污染排障）。无今日新增 h3 问题。

## 七、风险与备份

1. **驱动栈红线**：Mesa 六包 `26.0.8-1ubuntu0.3` 且 `apt-mark hold`，Vulkan 1.4.335 RADV；26.2.5 曾致 Vulkan 完全不可用（已实证）。`/var/cache/apt/archives` 无 Mesa deb 备份，升级前须 `apt-get download mesa-vulkan-drivers libgl1-mesa-dri libglx-mesa0 libegl-mesa0 mesa-libgallium libgbm1` 预置。
2. **思考链双口径**：直连 8080 与 `/slots` 的解析口径不同；关闭正文思考必须 `chat_template_kwargs.enable_thinking=false`，单传 `reasoning_effort:"off"` 实测 HTTP 500。经 18090 由 docproxy 自动注入。
3. **上下文变更未归因**：1M→512K 与 VRAM 41.73→48.89→44 GiB 波动无单调趋势，须在下一轮重启前后记录 VRAM 与 cache 状态。
4. **P1Q5dense 来源 `[UNVERIFIED]`**：无公开命中，不据此调整量化档位结论。
5. **结构化输出**：`response_format=json_object` / 强 schema 业务须校验可解析性并人工抽查（#33744 与思考链字段差异叠加）。
6. **回滚资产保留**：`UD-Q4_K_XL` / `UD-Q4_K_M` / `Uncensored.Q4_K_M`、三个 MTP 头、`mmproj-BF16.gguf`、旧 Qwen3.6-35B Q5_K_P、imatrix-v2 88G，全部在盘禁删。

## License

**许可：CC0-1.0，公共领域贡献，无任何限制。**
