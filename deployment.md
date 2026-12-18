# Qwen4-35B-A3B-abliterated / P1Q5dense 部署与复现

适用硬件：AMD Ryzen AI MAX+ 395（Strix Halo / gfx1151），BIOS UMA carve-out 96 GiB，host 可见内存约 30.47 GiB。路径统一写作 `$HOME`。

## 一、前置：为什么必须改 fork 代码

现役二进制是 2026-10-07 的 fork（build `b10824`，commit `75147a27e`），只识别 qwen4exp **旧实验版**张量布局。2026-12-03 的正式版改了 5 处，需同步适配：

| 差异 | 旧布局 | 正式版 | 处置 |
|---|---|---|---|
| HC 下投影 | `hc_*_down` + `hc_*_inject` 两张 | `hc_*_down_inject` 合并 `[hc_dim, hc_lr+hc]` | 双路加载 + 图中按 `ne[1]` 判定 |
| QKV | 分离 | `attn_qkv_gate` 合并 | `view_3d` + `ggml_cont` |
| SSM β/α | 分离 | `ssm_beta_alpha` 合并 | `view_4d`/`view_3d` + `ggml_cont` |
| 输出头 | 顶层 `output_hc_*` | 移入 `blk.N.nextn.hc_head_*` | MTP 图改读 `layer.nextn.hc_head_*` |
| tokenizer | 无 qwen4 分支 | `tokenizer.ggml.pre=qwen4` | 新增 `LLAMA_VOCAB_PRE_TYPE_QWEN35` + `ignore_merges` |

改动文件共 5 个：`src/llama-vocab.cpp`、`src/llama-arch.h`、`src/llama-arch.cpp`、`src/llama-model.h`、`src/models/qwen4exp.cpp`。改动前备份工作树补丁；二进制回滚一般不需要（新二进制向下兼容旧模型），但需保留旧 `llama-server` 副本。

**上游不可整包替换**：v1.1.0 破坏 `llama_batch` API，且本机依赖私有 ggml type 101（ROCmFP4）。b12969 的 `model: qwen4 (#33626)` 只改 9 个文件、未触及 Vulkan 后端与量化类型，离线 Flash-Next 变体不会因此可用。来源：<https://github.com/ggml-org/llama.cpp/pull/33626>。

## 二、P1 自量化复现

输入为两分片 `Qwen4-35B-A3B-abliterated-UD-Q4_K_XL-0000{1,2}-of-00002.gguf`。第二分片是 11.52 GB 的 PLE n-gram 表，**不是模型权重的普通尾片**。

```bash
cd "$HOME/models/qwen4-35b-a3b-abliterated"

llama-quantize --allow-requantize --keep-split \
  --output-tensor-type q6_K --token-embedding-type iq4_nl \
  --tensor-type-file tensor_types_p1.clean.txt \
  Qwen4-35B-A3B-abliterated-UD-Q4_K_XL-00001-of-00002.gguf \
  P1Q5dense-00001-of-00002.gguf Q4_K_M
```

三条硬规则（来源：`tasks/lessons.md` L3）：

1. **必须 `--keep-split`**：否则 `llama-quantize` 会自动读入分片 2，输出 35.59 GB 单文件，与 `-mp` 冲突。
2. **`--tensor-type-file` 不支持 `#` 注释**：注释写在生成脚本里，不写进规则文件；本轮规则文件 911 行、零注释。
3. **`COPY` 模式下 `--tensor-type` 完全失效**（`llama-quant.cpp:290` 直接返回原类型）。

产物：`P1Q5dense-00001-of-00002.gguf`（24.07 GB / 22.41 GiB）+ 原样保留的 `P1Q5dense-00002-of-00002.gguf`（11.52 GB / 10.73 GiB）。量化耗时 37 s。

## 三、启动档位

脚本 `start.sh` 的档位：

| 档位 | 含义 |
|---|---|
| `long`（默认） | **524288 ctx**（12-06 晚定策）、单槽、MTP n=1、PLE on-disk、mmproj、api-key；需 1M 时临时 `echo 1048576 > /tmp/q4-ctx` |
| `fast` | long + `--reasoning off` |
| `multi` | 65536 ctx / `np=2` |
| `nomtp` | 无 MTP 裸对照 |
| `plevram` / `mtpvram` | PLE 整表进显存的对照档（仅用于复测） |
| `fg` / `bg` / `stop` / `status` / `check` | 控制类 |

环境变量（不写面板配置即可做 A/B）：`CTX_LEN`（回退 262144）、`UB`、`SPEC_N_MAX`、`ENABLE_MTP`、`CTX_CACHE_RAM`、`CTX_CHECKPOINTS`、`ALIAS`。临时实验开关 `/tmp/q4-mode`、`/tmp/q4-model`、`/tmp/q4-nmax`、`/tmp/q4-spec` **结论固化后必须删除**，否则污染基线；当前均已不存在。

**必须经 MCSManager 面板启动，禁止裸跑二进制。** 面板 daemon 不热加载实例配置，改档位靠脚本内开关而非改面板 startCommand。现役 startCommand 形如 `env .../start-qwen4-35b-a3b.sh long`。

## 四、上下文档位与缓存预算（12-07 订正）

模型 GGUF 元数据 `context_length=1048576`，1M 不需 YaRN/RoPE 缩放；**现役默认 512K**（12-06 定策：decode 58.9 仅比 262K 慢 1.1%、比 1M 快 3.8%，显存 47%）。缓存预算随档位同步调整：

| 项 | 262K | **512K（现役）** | 1M |
|---|---:|---:|---:|
| `--cache-ram` | 16384 MiB | **8192 MiB** | 4096 MiB |
| `--ctx-checkpoints` | 16 | **1** | 4 |
| `-ub` | 1024 | 1024 | 1024 |
| 实测 VRAM | 35.27 GiB | **48.89 GiB**（12-07） | 68.17 GiB（12-06 差分）/ 49.90 GiB（早期实例） |

**★ KV 尺寸订正（12-06 verbose 实测）**：attention KV `-ctk/-ctv q8_0` @1M = `4080 MiB (1048576 cells, 10 layers), K 1360 MiB + V 2720 MiB`，即 **4080 B/token**（262K 1.02 GiB / 512K 2.04 GiB）。QSA **indexer KV 另占 10880 MiB**，属独立索引表，不是每 token 字节数。旧文「10880 B/token」作废。

单项差分（12-06 同一权重只改一个变量）：ctx 每档 +11~12 GiB（非纯 KV），MTP 整套 7.5 GiB，checkpoint 1.96 GiB，`--fit` 0 GiB。账面 verbose 明细加总仅覆盖 43%，缺口归 RADV descriptor/shader/对齐，**不能用 `mem_info_vram_used` 反推权重驻留**。上下文由 1M 缩到 512K 而 VRAM 41.73→48.89 GiB 反升，主因是 `--cache-ram` 与 `--ctx-checkpoints` 的预分配差异。

## 五、四个必踩坑

1. **面板无限重启 = 旧进程没退净**：现象为面板刷 `实例进程启动失败` + 自动重启，`dmesg` 出现 16–29 ms 的 `segfault ... libggml-base.so`。同样的命令手工跑 19.5 s 正常。真因是面板 2 s 重启间隔撞上仍在加载/占显存的旧进程，Vulkan 分配失败。处置：`stop` 后轮询 `pgrep -x llama-server` 清空再 `start`。
2. **草稿模型缺顶层 `output_hc_*`**：`mtp-Qwen4-35B-A3B-Q8_0.gguf` 只含 `blk.40.*` + `token_embd` + `output`。把 `mtp_only` 判定（`ml.get_weight("blk.0.hc_attn_norm.weight") == nullptr`）提前到 `load_arch_tensors` 开头，顶层 `hc_head_*` 用 `trunk_flags` 创建。
3. **`ggml_view_*` 产物必须 `ggml_cont`**：合并布局下 `z`/`beta`/`alpha`/`qkv_mixed`/hc 的 `lo`、`inj_row` 均非连续，下游 `ggml_reshape_3d/4d`、`ggml_mul`、CPU `ops.cpp` 都断言连续。
4. **PLE on-disk 不是瓶颈**：on-disk 与整表进显存的 prefill 实测 832 vs 827 t/s @10.4K，完全一致；保持 `-mp` 隐含的 `--ngram-on-disk` 省 10.73 GiB 显存。

## 六、验收清单（内核 / 量化改动必跑）

1. 速度：≥10 样本取中位数，固定 `-p/-n/-r/-fa/-ub/-ctk/-ctv`；`pgrep -c sd-cli` 必须为 0。
2. 正确性：3 条固定 prompt，8 字符片段重复计数 `rep >= 3` 或输出 <20 字符判退化；结果落盘 JSON。
3. 交叉判据：接受率 >85% 视为退化信号；必须读 `choices[0].message.content`，不能只看 `timings.predicted_per_second`。
4. 状态核对：`--spec-type draft-mtp` 以 `ps` + `/metrics` 非零计数为准；`/props.speculative.types` 恒 `none`，不可信。

**禁用 `GGML_VK_DENSE_WAVE32`**（保持 0）：本 fork 的 `retile()` 未同步 coopmat tile 配置，`=1`/`=2` 均产生数值错误与虚高速度。正确实现见 clowdertech `891cfff9ae`；上游 `674831a` 实测仅 MoE prefill 有收益，故默认关。要 Wave32 收益须走 Gufo 原生 HIP 路线。

**同时禁用伪开关 `GGML_VK_FA_QTOK_FOLD`（12-05 核验）**：二手资料称它是 #30190 的开关；合入提交中的真实变量名是 `GGML_VK_FA_QTOK_FOLD_DISABLE`（默认开启，变量存在即关闭），本机 fork 全树零命中。禁止写入启动命令。

## 六之二、思考链关闭方式（12-07 实测矩阵）

| 请求体 | 结果 |
|---|---|
| 仅 `messages` | 200，但 `content=''`，正文在 `reasoning_content` |
| `{"reasoning_effort":"off"}` 单传 | **500**：`Conflicting thinking settings: enable_thinking=true with reasoning_effort=off` |
| `{"chat_template_kwargs":{"enable_thinking":false}}` | **200**，`content` 正常、`reasoning_content=None` ✅ |
| 两者都传 | 200，`content` 正常 ✅ |

经 18090 代理的请求由代理注入 `enable_thinking=false` 并同步弹出 `reasoning_effort`；直连 8080 必须显式注入。启动参数 `--reasoning off` 亦可。**禁止把 `reasoning_effort=off` 单传写进客户端配置。**

## 七、回滚

```bash
# 1. 面板 startCommand 改回旧模型配置（实例 UUID 按现场填写，不入库）
#    备份文件：面板配置备份 + backup/start-qwen36-35b-a3b.sh.20261205

# 2. 权重回到原 UD-Q4_K_XL（脚本自动切换 alias）
export MODEL="$HOME/models/qwen4-35b-a3b-abliterated/Qwen4-35B-A3B-abliterated-UD-Q4_K_XL-00001-of-00002.gguf"
export PLE="$HOME/models/qwen4-35b-a3b-abliterated/Qwen4-35B-A3B-abliterated-UD-Q4_K_XL-00002-of-00002.gguf"

# 3. 二进制回滚（一般不需要）
cp "$HOME/llama-qwen4exp-rocmfpx/build-vk4/bin/llama-server.bak-20261205-pre-qwen4" \
   "$HOME/llama-qwen4exp-rocmfpx/build-vk4/bin/llama-server"
```

回滚后从 `ps` 与 `/v1/models` 回读 alias 与模型路径，确认改动真的进了进程。遗留项：面板 nickname 仍显示旧名（低权限接口会过滤 nickname，需面板 UI 改）；`--context-shift` 被模型自身禁用，对单槽满上下文无实际影响。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
