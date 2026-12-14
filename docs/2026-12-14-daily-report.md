<!-- 许可：CC0-1.0，公共领域贡献，无任何限制。 -->

# 本机大模型运行快照 · 2026-12-14

> 来源：本机每日自动探测（HTTP API + `ps` / `rocm-smi` / git / GitHub + HN / WebSearch）；二手数字标注「他人实测，待本机验证」；`[UNVERIFIED]` 不作决策依据。密钥读作 `$HOME/.llama-api-key`，命令中以 `<本机密钥文件>` 占位。

---

## 一、★ 三项增量

1. **★ issue #34491 一手深挖（同硬件同模型族输出质量风险，P0 人工核对）**：AMD Ryzen AI Max+ 395 / gfx1151 / Radeon 8060S / Vulkan RADV（与本机同款）；Qwen4-35B-A3B `UD-Q6_K_XL` CPU vs Vulkan 平均 KLD **0.0325**，对照 Qwen3.6-35B-A3B 仅 0.0080（**约 4×**）；`CPU(b13004) vs CPU(b13209)` KLD 0.0316 与跨后端几乎相同 → **非 Vulkan 数学 bug，疑 MoE router top-k 边界敏感性**（FP32 累加顺序翻转专家路由，他人推测未定论）。症状：greedy 首段一致后 Vulkan 漂移、语法错误；默认采样下句中混入 CJK/英文字符、杜撰词；12-13 评论补充波兰语 CUDA（RTX5060Ti/UD-IQ4_XS/b12973）复现同类现象。来源：<https://github.com/ggml-org/llama.cpp/issues/34491>（open，12-12，含 4 条评论实测表格），一手 issue + 评论实测为事实，机制为推测。**本机同款 gfx1151 + Qwen4-35B 系列 + MTP n1，必须做中英文人工核对，不可仅凭 t/s 判定 MTP 无问题**。
2. **★ backend_sampling 开关验证闭环（P1 待验证 → 已验证无效，不启用）**：他人 llamaperf bdb660e3 报告「单独开启 backend_sampling +18%」。源码一手判定：本机 fork 中 `backend_sampling` 分两处——`params.sampling.backend_sampling` 在 `server-schema.cpp:187` 注册为 completion 请求字段、`server-context.cpp:1862` 从 `task.params` 读取 → **请求期可变，可单请求 A/B，无需重启/改启动命令**（约束 `n_probs>0` 时自动禁用，`server-context.cpp:1860`）；`params.draft.backend_sampling` 投机 draft 侧（`speculative.cpp:629/1581`）**启动期锁定**，本机启动命令无 `-bs`，恒 false。本机 8080 PID 3726455 未动，交替顺序各 6–8 次取中位、seed 固定：false→true 五组差值 +1.2% / +0.5% / +0.6% / +0.5% / +0.3% / +0.8%（首轮 false 先测 +1.2% 系 GPU 升温先后偏差，反向后收敛 +0.5%）→ **真实差值 +0.3~0.8%，噪声带内**；`temperature=0, seed=42` 下 true/false 输出逐字完全相同（293 vs 293 字符）。他人 +18% 不可复现根因：其场景 RX7800XT 16G + 22 层 CPU MoE 卸载，收益来自 CPU/GPU 边界采样卸载；本机 `-ngl 999` 全层驻留 GPU，无该开销。**结论：保持默认 false，不启用、不改参数、不重启**。
3. **PR #33745 Vulkan 融合 MoE expert kernel（gate+up, down+expert sum）**：他人实测 RTX 5090 上 Qwen3.6-35B-A3B UD-Q3_K_M **+8.1%**、Qwen3.5-35B Q4_K_M +5.5%、8 个 MoE 几何均值 +5.6%；本机 fork `git log --grep "gate+up" / 33745` 零命中 → 未落地；5090 数据不可外推本机 iGPU。来源：<https://github.com/ggml-org/llama.cpp/pull/33745>（open，12-13 更新，7 评论）。

## 二、配置与性能判据

| 项 | 实测 | 来源 |
|---|---|---|
| model_path / 别名 | `$HOME/models/qwen4-35b-a3b-abliterated/P1Q5dense-00001-of-00002.gguf`（-mp 第二分片）/ Qwen4-35B-A3B-abliterated-P1Q5dense | `/props` + `ps` |
| ftype / size / 参数 | Q4_K-Medium / 33.13 GiB / 56.38 B | `/props`、`/v1/models.meta` |
| n_ctx（运行 / 训练） | 524,288 / 1,048,576；`total_slots=1`；vision/video=true | `/props` |
| speculative | `/props`=none（不可信）、`/slots[0].params`=none,draft-mtp；命令行 `-md mtp-b-em-iq4nl-outq4k.gguf --spec-type draft-mtp --spec-draft-n-max 1` | 双源 + `ps` |
| 采样 | seed=-1 / temp=1.0 / top_k=20 / top_p=0.95 / min_p=0.05 / repeat_last_n=64 / mirostat=0 / dry=0 / chat_format=Content-only / reasoning_format=none | `/props` |
| 进程 | PID **3726455**，启动 12-13 02:22:34，已运行 ~26.6h（**未重启**，与昨同 PID） | `ps -eo pid,lstart` |
| MTP 累计 | accepted 24,904 / draft 29,501 = **84.42%** | `/metrics` |
| decode | 67.37 / 68.55 / 68.84 → 中位 **68.55 t/s**（n64、temp0、ignore_eos、短 prompt） | 本机 3 次 |
| GPU | 53 °C / 使用率 2% / VRAM 59% | `rocm-smi` |
| fork HEAD | `75147a27e`（10-24，长期未动） | `git rev-parse` |
| 端口矩阵 | 8080=200、18090=200（passthrough→8080、npu8219 enabled）；8081/8000/8219=404；其余 000 | `curl` |

**关键观察**：`/v1/models.meta.created`=1797195649 是**响应生成时刻的动态值，不是启动时间**，禁止据此判断重启；以 `ps lstart` 为准。线上模型与昨日完全一致，draft 头仍 `mtp-b-em-iq4nl-outq4k`（12-13 00:24），c/d/e 三候选今日无变动、未 bench。decode 68.55 较昨 71.14 回落 3.6%，短样本噪声带内、配置零变更，**不判回归**。

## 三、出片工作台（h3）逐条结论

项目 `$HOME/drama-series-agent`，stable-diffusion.cpp 后端；实测 05:01。config mtime = 2026-11-19 06:59:06（零漂移）。

- ✅ 绿：`render.backend=sdcpp`、`sd-cli` 在 `$HOME/sdcpp-git/build-vk4/bin/`（存在）、`$HOME/models/minimax-h3` 在位、vk6 无、无渲染进程；`concurrency=1`；采样器 res_multistep+simple；`need_gib=64`；仲裁未真正停 llama（已知，温度降频才是瓶颈）；`out_range=tv` 已改；draft 档 LoRA 须 `SDCPP_LORA_SCALE=1.0`（config 被 normalize 夹回 0）；每段独立 sd-cli 进程重载 ~40 GiB、2.5 min 固定开销。
- ⚠️ 延续：steps=**12**、canvas=**800×448** 横屏（生效档 20 步 / 576×1024）；母版 1920×1080；`SDCPP_EXTRA_ARGS="--vae-tiling"` 仅 API 面板路径生效、`render_shots.py` 不加载 `.env`；ComfyUI 8188 无监听、`comfyui_url=http://127.0.0.1:8188` 非空、日志 refused 无害；`llm.model=Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf` 不同步；顶层 `api_key="llamacpp"` 占位；`/var/cache/apt/archives` 无 Mesa/gbm deb 备份。

**结论**：h3 专题今日**零实质变化**，六项漂移 + Mesa deb 缺失延续。ncnn-vulkan（1.64–1.81×，一手 release 20261201）仍列 P1 候选，本机未安装未测，**禁止直接进生产**。

## 四、社区结论采纳（逐条标注本机相关性）

| 结论 | 来源 | 本机判定 |
|---|---|---|
| llamaperf bdb660e3（RX 7800XT 16GB，Qwen4-35B）：q4_0 KV @102400 + MTP d3 + backend sampling → 61.9 decode；**MTP 门控接受率 97–99% / 非门控 67–77%**；backend sampling 单独 52.3→61.9；ubatch 512→1024 prefill 294→492 | llamaperf bdb660e3 | 门控/非门控接受率差异佐证质量核对必要性；backend sampling 本机已验证不可复现（见第一节） |
| llamaperf 56a3d4a5（同款 395/8060S，UD-Q8_K_XL，b12973）：4096 ctx 30.0 decode / 651 prefill；**MTP 64K 内无益、128K +4%、192K +10%、256K +12%** | llamaperf 56a3d4a5 | 长 ctx 下投机收益与后端路径强相关，本机 fork 机制不可直接套 |
| Level1Techs（同 gfx1151 但 PRO 495/192GB）：Qwen4 UD-Q8_K_XL、Vulkan + Q8_0 MTP head depth2、1M f16 KV → ~40 t/s；BIOS UMA 1GB，靠 `ttm.pages_limit` 把 GTT 限 176 GiB；build 13082 | forum.level1techs.com | 他人实测，路线不同（BIOS 分法），本机 96 GiB carve-out 固定 |
| PRO495/192GB ~40 t/s @Q8+MTP；395/128GB 125B UD-Q4_KXL 21.6 t/s；RDNA2 Strata + IQ4_XS + MTP ~85% 接受 → 25→94 t/s | llamaperf 多篇 | 均他人实测待验证；短 prompt 倍数不外推 |
| HF `SC117/Qwen4-35B-A3B-abliterated-UD-GGUF` README.zh-CN（12-07）：官方 MTP 权重同步 `e45bb952` | HuggingFace | 数值截断未采信，仅记权重来源 |
| Qwen3.8-Flash-Next 125B UD-Q4_KXL @395/128GB：21.6 decode / 435 prefill、iGPU 77.8 GB、28.8 GB lookup 表须 mmap | llamaperf edc1cd14 | 对应「模型 C / imatrix 变体」方向，私有量化不同 |

**上游 release 无新增**：最新仍 b13171（12-11T06:49Z）。12-13 上游 PR 集中在 OpenCL/HIP/CUDA/Apple/Hexagon（#34622 / #29534 / #34619 / #30400 / #34082 / #34615），本机 Vulkan iGPU 不命中；本机相关仅 #34104/#34121（Vulkan IQ3 packed16/mmvq，本机 Q4_K 不命中）、#34011（command buffer 复用，无数字）、#33816（fit 计入 MTP hidden-state buffer，与 `--fit off` 相关，无性能数字）。同硬件仓库：kyuz0 12-11 三连（FAST MTP 服务化仍迭代）、gufo 12-13 五连（qwen4exp 共享引擎持续更新）、Nathanw1014 停留 10-25、drluoto 停留 08-28、kingjones777 长期 404。

## 五、可立即执行的优化清单

1. **backend_sampling 保持默认 false**（已验证无效，不启用、不重启）。
2. **补全 prefill 4096 基线（A2，P0）**——独立 bench，不改生产参数：
   ```bash
   KEY=$(cat <本机密钥文件>)
   curl -s -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
     http://127.0.0.1:8080/v1/completions \
     -d '{"prompt":"'"$(python3 -c 'print("The history of science is "*512)')"'","max_tokens":1,"temperature":0,"ignore_eos":true}'
   # 读 timings.prompt_ms / prompt_per_second；3 次取中位
   ```
3. **draft 头 c/d/e A/B**（保持 n-max 1，只换 `-md` 路径，逐项重启测接受率与 decode）：接受率↑ 且 decode↑ 才上生产；接受率↑ 但 decode 降 = draft 单轮成本过高（DSpark 已证此坑）。
4. **MTP 输出质量人工核对（P0，针对 #34491；勿改参数）**：
   ```bash
   KEY=$(cat <本机密钥文件>)
   curl -s -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
     http://127.0.0.1:8080/v1/chat/completions \
     -d '{"model":"Qwen4-35B-A3B-abliterated-P1Q5dense","messages":[{"role":"user","content":"用中文写一段关于法国首都的自我介绍，150字。"}],"temperature":0,"max_tokens":200}'
   # 人工检查句中是否混入 CJK/西里尔字符、英文词、杜撰词、语法错误
   # 同一 prompt 走 18090（docproxy）与 8080 各一次，对比是否一致
   ```
5. **补 Mesa deb 备份**（防 26.2.x 回归无法回退，当前缺失）：`apt-get download "mesa-vulkan-drivers=26.0.8-1ubuntu0.3"` 等 6 包到独立目录。
6. **收窄 host 绑定（A0，已 65+ 日未解）**：`--host 0.0.0.0` → `--host 127.0.0.1`（确认无外部客户端依赖后经面板改）。
7. **#33170 Vulkan topk_moe backport**（Radeon iGPU 160 experts −19.1%，本机第一条直接命中路径）：独立 worktree cherry-pick → 重建 → `--port 8083` 独立实例 A/B，不动生产 8080；禁整包升级。
8. **C2 升级 fork**：禁止整包升级；前置全满足才动——Mesa deb 已备份、`#32528`+`#33651` 成对、升级后先 `vulkaninfo` 验证。
9. **长上下文崩塌受控复现（P0）**：12-12 实测 14,223 prompt → 2.90 t/s，12-13 未复现（换头+重启+prompt 分布三变量同变）。在 8083 独立实例固定除 prompt 长度外全部参数分级复现。

## 六、风险与验证

- **MTP 输出质量（最高优先，P0 人工核对）**：用户指定风险引用 llama.cpp #27950 经 GitHub API 核实当前 **Not Found**（issue 与 PR 命名空间均无此编号可访问记录）——**该引用无法溯源，不作依据**。替代一手证据为 issue #34491（见第一节）。社区佐证：门控接受率 97–99% vs 非门控 67–77%；接受率↑ 不等于吞吐↑（draft 单轮成本）。
- **投机参数锁定**：本 fork 忽略单次请求 `speculative` 覆盖，任何 n-max/draft A/B 必须改启动参数并经 MCSManager 重启；`p_min` 默认 0.0 已最优。
- **Mesa 版本**：26.2.x 在本机致 Vulkan 完全不可用；6 包已 hold，deb 备份仍缺失，禁止照搬他人 26.2.x。
- **二手数据**：全为搜索引擎收录（二手聚合），性能数字不可外推本机；llamaperf/HN/HF 为主观自测，未经独立复现。
- **可回滚**：启动参数变更先在 MCSManager 导出当前命令快照；fork 重建走 git worktree；渲染 A/B 前 `cp -a shots/<id> /tmp/...`（`--purge` 非事务）。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
