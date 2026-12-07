# MiniMax-H3（视频 + 立体声联合生成）

用 sd.cpp（Vulkan）在本机生成带音轨的视频。40.85 GB 权重全部落 BIOS carve-out，
**host RAM 占用 0**，与 llama.cpp 显存记账完全独立。

## 四组件（缺一不可）

| 参数 | 文件 | 体积 |
|---|---|---|
| `--diffusion-model` | `minimax_h3_fl2va-Q4_K_M.gguf` | 17.5 GiB |
| `--llm`（文本编码器） | `qwen3vl_32b_minimax_h3-Q4_K_M.gguf`（官方）或 Sakura abliterated Q5_K_M（uncensored） | 17.0 GiB |
| `--vae` | `minimax_h3_video_vae_fp16.safetensors` | 4.85 GiB |
| `--audio-vae` | `minimax_h3_audio_vae_fp32.safetensors` | 0.56 GiB |

## 硬约束

- 宽高向上对齐 **32 的倍数**
- 帧数必须是 **17k+5**（5 / 22 / 39 / 56 / 73 / 90），最小 5
- **固定 24 fps**（传其他值被覆盖）
- **cfg 1.0**（蒸馏引导）
- 建议 `--diffusion-fa`（扩散内 flash attention）与 `--rng cpu`

## 实测（本机）

| 档位 | 耗时 |
|---|---|
| 480×480×5 帧（试参） | 51.3 s |
| 864×480×56 帧 @ 20 步 | **723 s** |
| 864×480×56 帧 @ 8 步 + Turbo LoRA | **356 s（2.03×）** |

- 日志铁证：`total params memory size = 40854.23MB (VRAM 40854.23MB, RAM 0.00MB)` → host RAM 0
- VRAM 峰值 **75.1 GB**（含 llama.cpp 33.5 GB）；GTT 全程 1.7 GB 未动
- **4 步在 sd.cpp 下画质崩坏，勿用**；≤8 步会告警
- fp16 视频 VAE 无偏色（与 Wan2.2 相反）→ 不需要 `--tensor-type-rules "^vae\.=f32"`

## 加速 LoRA（Turbo）

- 源：`larryvrh/MiniMax-H3-Turbo-Lora` 的 **0.73 GiB** safetensors（10 GiB 的 `.bin` 是训练 checkpoint，别下）
- 键名必须转成 kohya 风格 `lora.model.diffusion_model.<tensor>.weight.lora_down/up`
  （源为 diffusers `blocks.N.attn.qkv_proj.lora_A/B.weight`）
- 默认启用；`SD_NO_LORA=1` 关闭走 20 步

## 文本编码器切换

```bash
H3_ENCODER=uncensored ./start.sh "提示词" ...   # 默认，Sakura abliterated Q5_K_M
H3_ENCODER=official   ./start.sh "提示词" ...   # 原官方 Qwen3-VL-32B Q4_K_M
```

> ⚠️ **已知路径偏差**：`start.sh` 默认找 `$MD/uncensored/Sakura-...gguf`，
> 但实际文件当前落在 `$MD/` 根目录。用前二选一：
> `mkdir -p $MD/uncensored && ln -sf ../Sakura-MiniMax-H3-TextEncoder-Uncensored-Q5_K_M-17.00GiB.gguf $MD/uncensored/`
> 或把脚本里 `LLM_FILE` 指到实际路径。

## 输出容器

sd.cpp 写 **AVI/MJPEG（视频）+ pcm_s16le 32 kHz 立体声（同容器）**，脚本自动转 H.264 MP4：

- 必须 `-vf "scale=in_range=full:out_range=full"`（源为全范围 yuvj420p，否则二次偏色）
- 必须 `-nostdin` / `</dev/null`（后台或管道环境下 ffmpeg 会等待 stdin 永久挂起）
- 系统无 ffmpeg 时用 `imageio_ffmpeg` 自带静态二进制

视频模型选型与内存池隔离详见 [`docs/06-video-pipeline.md`](../../docs/06-video-pipeline.md)。

## 备选渲染引擎：h3-ncnn-vulkan（2026-12-04，P1 候选，未本机实测）

`nihui/h3-ncnn-vulkan` release `20261201` README 给出**同 GPU 内直接 A/B**（【他人实测】，RX9060XT / RDNA4 独显，**非本机 gfx1151 APU**）：

| 场景（832×480） | sd.cpp Vulkan 20261127 | h3-ncnn-vulkan 20261201 | 比值 |
|---|---:|---:|---:|
| T2VA 124 帧，第 2 步 s/it | 83.81 | 51.15 | **1.64×** |
| FL2VA 56 帧，step s/it | 46.19 | 25.50（rough 0） | **1.81×** |
| FL2VA rough 3（冻结 K/V 缓存） | — | 19.43 | 2.38×（可能改变运动与声音） |

来源：<https://github.com/nihui/h3-ncnn-vulkan/readme>、<https://github.com/nihui/h3-ncnn-vulkan/releases/tag/20261201>。

- 同为 Vulkan、无需 CUDA/PyTorch/Python，支持 LoRA 与权重流式加载；但 GPU 为 RDNA4 独显，本机为 RDNA3.5 APU，**不可直接外推速度**。
- 权重规模：T2VA 约 128 GB，含 FL2VA + Ref2VA 约 206 GB；下载与落盘前先核对分区余量。
- 本机未安装、未实测，**不进生产链路**。若做 A/B：经面板暂停 llama 后单进程试跑，同分辨率/帧数比 step s/it，记录 rough 模式对运动与声音的影响；**rough 3 不得用于成片**。
- 现有 sd.cpp 配置零漂移：steps 12 / 800×448 横屏 / cfg 1.0 / 并发 1 / `need_gib=64`；B2 与 B8 两项漂移延续。

### 社区实测补录（2026-12-05 ~ 12-07，均【他人实测】）

| 场景 | 结果 | 来源口径 |
|---|---|---|
| RTX 3060 / h3-ncnn-vulkan | 375.59 → 101.46 s/it（**3.7×**） | 同 GPU 内 A/B，独显，非本机 APU |
| RTX 3060 / 1920×1088、243 帧 | 显存 40.625 → 25.875 GiB（−14.75 GiB） | 同上 |
| 魔搭 AMD 48G / 8 步 + Turbo LoRA | 263.3 s，对比 20 步无 LoRA 618.9 s（**−57.5%**） | 跨平台，仅作参数视野 |
| 5 秒 → 10 秒片（帧数翻倍） | 耗时 **4.82×** | 时长比分辨率更敏感 |
| `--rough-mode 3` | 19.43 s/步，但**可能改变运动与声音** | 不得用于成片，须做成片复核 |

推论：出片成本的最大杠杆是**段数与时长**，不是分辨率；LoRA + 少步数是次优杠杆。本机未复测上述数字，不做性能承诺。

---

**许可**：CC0-1.0，公共领域贡献，无任何限制。
