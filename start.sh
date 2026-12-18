#!/usr/bin/env bash
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# Qwen4-35B-A3B-abliterated (SC117, UD-Q4_K_XL) 启动脚本
#
# 对外标识（--alias）：Qwen4-35B-A3B-abliterated-P1Q5dense
#   /v1/models 的 id、WebUI、客户端 model 字段都用这个，不再暴露 gguf 文件路径。
#   A/B 换回原 UD-Q4_K_XL 权重时自动切成 ...-UD-Q4_K_XL（见下方 ALIAS 派生）。
#
# 用法:
#   ./start-qwen4-35b-a3b.sh            # 自动：有终端→后台，无终端(面板)→前台
#   ./start-qwen4-35b-a3b.sh long       # 1M 单槽（默认档，模型原生训练长度）
#   ./start-qwen4-35b-a3b.sh fast       # 1M + 关闭思考链
#   ./start-qwen4-35b-a3b.sh mtp        # 1M + MTP 草稿（需 DRAFT 存在）
#   ./start-qwen4-35b-a3b.sh fg         # 强制前台（MCSManager 用这个）
#   ./start-qwen4-35b-a3b.sh check      # 只做环境自检
#   ./start-qwen4-35b-a3b.sh stop|status
#
# 模型侧关键点（勿删）:
#   1. arch = qwen4exp（2026-12-05 实测 gguf 头）：40 层主干 + 1 层 nextn，
#      40 层中每 4 层一个 full attention（共 10 层），其余 30 层为 SSM 递归。
#      embedding 2048，expert 256 取 8，词表 248320，训练上下文 1048576。
#   2. **PLE n-gram 表是独立 sidecar**（-00002-of-00002.gguf，仅含 1 个张量
#      per_layer_token_embd.weight，IQ4_NL，[128, 160003584] ≈ 10.7 GiB）。
#      必须用 -mp 指定，它会隐含 --ngram-on-disk：表不入显存、不入 mmap，
#      每个 ubatch 只 pread 命中的行。不传 -mp 会因缺少该张量而加载失败。
#   3. abliteration 只改 L8–L33 的 78 个残差写投影（SC117 声明 834/912 张量
#      字节一致），量化用 Unsloth 官方 imatrix（632 entries / 93 chunks）。
#   4. --ngram-cache 默认 0（禁用行缓存）。2026-12-14 四档 A/B 实测：cache 0 /
#      144 / 576 MiB、direct vs buffered 全部落在噪声带（prefill ±1.5%、decode ±5%），
#      随机读被计算完全掩盖，缓存在 1.3% 覆盖率下是纯冗余 → 取 0 省 host RAM。
#      注：该参数只取 2 的幂档（n_slots = 2^floor(log2(cache/72B))，见
#      llama-ple-disk.cpp:96-101），设 256 实际只拿到 144 MiB。
#   5. MTP：主文件内已含 blk.40.nextn.*，但 fork 的 draft-mtp 实现要求独立的
#      ctx_dft（common/speculative.cpp 里 GGML_ASSERT(ctx_dft)），因此 MTP 档
#      必须另给 -md 的 draft GGUF（unsloth 的 mtp-Qwen4-35B-A3B-Q8_0.gguf，
#      1.87 GiB）。abliteration 未触及 L40，原版 MTP 权重与本模型等价。
#   6. mmproj 必须匹配主模型：本档用同仓 mmproj-BF16.gguf。

set -euo pipefail

BIN_DIR=/home/<user>/llama-qwen4exp-rocmfpx/build-vk4/bin
BASE=/home/<user>/models/qwen4-35b-a3b-abliterated
# P1（2026-12-05）：dense 层自量化 Q8_0 → Q5_K，expert 分层精度原样保留。
# 每 token 必读 3163 → 2509 MB（−20.7%）；主干 24.72 → 24.07 GB。
# 回滚：把下面两行换回 Qwen4-35B-A3B-abliterated-UD-Q4_K_XL-0000{1,2}-of-00002.gguf
MODEL=${MODEL:-$BASE/P1Q5dense-00001-of-00002.gguf}
PLE=${PLE:-$BASE/P1Q5dense-00002-of-00002.gguf}
# A/B 开关：/tmp/q4-model 第 1 行 = 主干路径，第 2 行 = PLE 路径。存在则覆盖上面的默认值。
# 与 /tmp/q4-mode 同一套约定，结论固化后必须删除。
if [[ -f /tmp/q4-model ]]; then
    _m=$(sed -n '1p' /tmp/q4-model | tr -d '[:space:]')
    _p=$(sed -n '2p' /tmp/q4-model | tr -d '[:space:]')
    [[ -n $_m ]] && MODEL=$_m
    [[ -n $_p ]] && PLE=$_p
fi
# 对外标识：/v1/models 的 id、WebUI 标题、客户端 model 字段全取这个值。
# 由权重文件名派生，A/B 换模型时自动跟随；也可 ALIAS=xxx 直接覆盖。
# 不改 GGUF 内部 general.name —— 重写 24 GB 文件收益为零，别名已足够。
if [[ -z ${ALIAS:-} ]]; then
    case "$(basename "$MODEL")" in
        P1Q5dense*)                            ALIAS=Qwen4-35B-A3B-abliterated-P1Q5dense ;;
        Qwen4-35B-A3B-abliterated-UD-Q4_K_M-*) ALIAS=Qwen4-35B-A3B-abliterated-UD-Q4_K_M ;;
        Qwen4-35B-A3B-abliterated-UD-Q4_K_XL-*) ALIAS=Qwen4-35B-A3B-abliterated-UD-Q4_K_XL ;;
        Qwen4-35B-A3B-abliterated-UD-*)        ALIAS=$(basename "$MODEL" .gguf | sed -E 's/-0000[0-9]-of-0000[0-9]$//') ;;
        Qwen4-35B-A3B-Uncensored.Q4*)          ALIAS=Qwen4-35B-A3B-Uncensored-Q4_K_M ;;
        *)                                     ALIAS=$(basename "$MODEL" .gguf | sed -E 's/-0000[0-9]-of-0000[0-9]$//') ;;
    esac
fi
MMPROJ=$BASE/mmproj-BF16.gguf
# 草稿模型：2026-12-13 起默认用 b 变体（1140 MB），在 Q4_K_M 基础上把 token_embd
# 从 Q8_0 降到 IQ4_NL —— 与主模型 P1Q5dense 的 token_embd 同类型，省 254 MB 常驻显存。
# 依据：该张量在 MTP 里只对草稿 token 做行查表（每步 1 行），不参与带宽；五变体实测
# decode 64.93 vs 基线 65.28（−0.5%，噪声内），P1 命中率 0.8407 vs 0.8317（+0.9pp）。
# 回滚：把下面的路径换成 mtp-Qwen4-35B-A3B-Q4_K_M.gguf（1394 MB，token_embd=Q8_0）。
# 其余变体（c/d/e）全部慢于基线，勿用；Q3_K_M 更差（接受率 71.6%），别继续往下压。
DRAFT=${DRAFT:-/home/<user>/models/qwen4-35b-a3b-abliterated/mtp-b-em-iq4nl-outq4k.gguf}
PORT=${PORT:-8080}
SUFFIX=$(id -u)
LOG=/tmp/qwen4-35b-a3b-server-$SUFFIX.log
PIDFILE=/tmp/qwen4-35b-a3b-server-$SUFFIX.pid
MODE=${1:-auto}

# 档位覆盖：面板 startCommand 里档位是写死的，而 daemon 不热加载配置（改文件无效），
# 做 A/B 实验时不想为此重启 daemon（会连带把另外 8 个实例变脱管）。
# 约定与已有的 /tmp/prompt_buf_off 一致：往 /tmp/q4-mode 写一个档位名即可。
[[ -f /tmp/q4-mode ]] && MODE=$(head -n1 /tmp/q4-mode | tr -d '[:space:]')
# 同理，草稿长度实验也走文件开关（/tmp/q4-nmax 写 1 / 2 / 3）。
[[ -f /tmp/q4-nmax ]] && SPEC_N_MAX=$(head -n1 /tmp/q4-nmax | tr -d '[:space:]')

# root 经 systemd/面板启动时拿不到 PAM 注入的环境，ICD 必须自己兜住，
# 否则 Vulkan 枚举不到设备 → 静默退化成 CPU 推理（不报错，速度掉一半以上）。
if [[ -z ${VK_ICD_FILENAMES:-} && -f /usr/share/vulkan/icd.d/radeon_icd.json ]]; then
    export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/radeon_icd.json
    export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.json
fi

# gfx1151（RDNA3.5）原生 Wave32，但 RADV 默认给 dense tile 下发 Wave64。
# 2026-12-05 实测（-c 8192 / 无 MTP / 单实例，5 样本中位）：
#   关 43.00 → =1 43.73 → =2 44.41 t/s（+3.3%）。=2 额外重 tile 浮点 tile。
# GGML_VK_FORCE_MMVQ 实测 -2.5%（41.91），不要开。
# GGML_VK_MMID_F16B（MoE mul_mat_id 半精度 B）源码默认已开，+6.9% prefill，勿覆盖。
# GGML_VK_DENSE_WAVE32：源码 4930 行，RDNA3 WMMA 原生 wave32，但 retile 只改 WARP/WM/WN，
# 不重算 coopmat tile 配置。2026-12-05 实测 =2 会导致输出退化（重复循环）→ 禁用。
# 默认 0；实验值用 /tmp/q4-wave32 覆盖（单行数字）。
export GGML_VK_DENSE_WAVE32=${GGML_VK_DENSE_WAVE32:-0}
if [[ -f /tmp/q4-wave32 ]]; then
    _w=$(head -n1 /tmp/q4-wave32 | tr -d '[:space:]')
    [[ -n $_w ]] && export GGML_VK_DENSE_WAVE32=$_w
fi

port_busy() { ss -ltn 2>/dev/null | grep -q ":$PORT "; }

do_stop() {
    local pids; pids=$(pgrep -x llama-server 2>/dev/null || true)
    if [[ -n $pids ]]; then
        kill $pids 2>/dev/null && echo "已停止 PID: $pids" || {
            echo "[ERROR] 无权停止 $pids -> sudo kill $pids"; return 1; }
        rm -f "$PIDFILE"; return
    fi
    echo "没有运行中的 llama-server"
}

do_status() {
    local pids; pids=$(pgrep -x llama-server 2>/dev/null || true)
    [[ -n $pids ]] && echo "运行中 PID: $pids" || echo "未运行"
    command -v rocm-smi >/dev/null && rocm-smi --showmeminfo vram < /dev/null 2>/dev/null | grep "Used"
    [[ -f $LOG ]] && tail -n 5 "$LOG"
    return 0
}

case "$MODE" in
    stop)   do_stop; exit 0 ;;
    status) do_status; exit 0 ;;
    check)  : ;;
    fg|long|fast|multi|mtp|nomtp|plevram|mtpvram|auto|bg) : ;;
    *)      echo "[ERROR] 未知模式 '$MODE' -> long|fast|multi|mtp|nomtp|plevram|mtpvram|fg|bg|stop|status|check"; exit 1 ;;
esac

# ---- 环境自检 ----
[[ -x $BIN_DIR/llama-server ]] || { echo "[ERROR] 二进制不存在: $BIN_DIR/llama-server"; exit 1; }
[[ -f $MODEL ]] || { echo "[ERROR] 主模型缺失: $MODEL"; exit 1; }
# PLE=none：per_layer_token_embd 内嵌在主文件里（mradermacher 静态量化的单文件格式），
# 此时不传 -mp，由主文件自己提供该张量。传了反而会因双份同名张量加载失败。
if [[ $PLE != none ]]; then
    [[ -f $PLE ]] || { echo "[ERROR] PLE sidecar 缺失: $PLE"; exit 1; }
fi
[[ -f $MMPROJ ]] || { echo "[WARN] mmproj 缺失: $MMPROJ（视觉不可用，文本不受影响）"; MMPROJ=""; }
if port_busy; then
    echo "[ERROR] 端口 $PORT 已被占用"; ss -ltnp 2>/dev/null | grep ":$PORT " || true; exit 1
fi
echo "[OK] 自检通过：arch=qwen4exp，PLE=${PLE}，端口 $PORT 空闲，ICD=${VK_ICD_FILENAMES:-未设置}"
[[ $MODE == check ]] && exit 0

# ---- 参数档 ----
# 上下文长度：模型原生 context_length = 1048576（GGUF 元数据实测），1M 不需 YaRN/RoPE 缩放。
# KV 预算：Qwen4EXP 是「双 KV」QSA 结构（llama-model.cpp needs_mem_idx）——
#   indexer KV（K=V 各 5440 MiB @1M）+ attention KV（K 1360 + V 2720）+ MTP KV 2048。
#   1M 总 KV ≈ 17 GiB；512K ≈ 8.5 GiB；262K ≈ 4.15 GiB。见 lessons L17。
# ★★★ -c 是 KV 池「总量」，llama.cpp 按 -np 均分（src/llama-context.cpp:293
#     `n_ctx_seq = n_ctx / n_seq_max`）。要 2 槽各 512K 必须 -c 1048576。
# 默认档 512K（12-06 定）：decode 59.16 只比 262K 慢 1.1%、比 1M 快 3.8%，
#   显存 46.7 GiB（49%）余量翻倍。需超长上下文时临时 `echo 1048576 > /tmp/q4-ctx` 切 1M。
N_PARALLEL=${N_PARALLEL:-1}
CTX_PER_SLOT=${CTX_PER_SLOT:-524288}
CTX_LEN=${CTX_LEN:-$(( CTX_PER_SLOT * N_PARALLEL ))}
# A/B 开关：/tmp/q4-ctx 写一个数字即覆盖「每槽」上下文（测 512K vs 1M 用）。
# 与 /tmp/q4-mode 同一套约定，结论固化后必须删除。
if [[ -f /tmp/q4-ctx ]]; then
    _c=$(head -n1 /tmp/q4-ctx | tr -d '[:space:]')
    if [[ -n $_c ]]; then
        CTX_LEN=$(( _c * N_PARALLEL ))
    fi
fi
case "$MODE" in
    multi) CTX_ARGS=(-c 65536 -np 2 -b 2048 -ub 1024) ;;
    # ub 1024 维持：2026-12-05 实测 ub2048 prefill 仅 +1.4% 却多占 4.8 GB，已否决。
    *)     CTX_ARGS=(-c "$CTX_LEN" -np "$N_PARALLEL" -b 4096 -ub "${UB:-1024}") ;;
esac

case "$MODE" in
    fast) REASONING=(--reasoning off) ;;
    *)    REASONING=() ;;
esac

# 对照档：PLE 表整个进显存（+11.5 GiB），用来量磁盘随机读对 prefill 的影响
case "$MODE" in
    plevram|mtpvram) PLE_ON_DISK=0 ;;
esac

# PLE 表：-mp 隐含 --ngram-on-disk（表不入显存，每个 ubatch 只 pread 命中的行）
# 2026-12-05 实测 on-disk 与「整表进显存」的 prefill 完全一致（832 vs 827 t/s @10.4K），
# 说明磁盘随机读不是瓶颈，故保持 on-disk 省显存。PLE_ON_DISK=0 的对照档保留仅供复测。
# A/B 开关（2026-12-14）：/tmp/q4-ngram 三行 = cache MiB / io 线程 / direct(1|0)。
# 注意 cache 实际生效值是 2 的幂档：n_slots = 2^floor(log2(cache_MB*MiB/72B))，
# 即 256 只能拿到 144 MiB（源码 llama-ple-disk.cpp:96-101 实测日志印证）。
# 结论固化后必须删除本开关。
NGRAM_CACHE_MB_EFF=${NGRAM_CACHE_MB:-0}
NGRAM_IO_THREADS_EFF=${NGRAM_IO_THREADS:-64}
NGRAM_DIRECT=1
if [[ -f /tmp/q4-ngram ]]; then
    _ng_c=$(sed -n '1p' /tmp/q4-ngram | tr -d '[:space:]')
    _ng_t=$(sed -n '2p' /tmp/q4-ngram | tr -d '[:space:]')
    _ng_d=$(sed -n '3p' /tmp/q4-ngram | tr -d '[:space:]')
    [[ -n $_ng_c ]] && NGRAM_CACHE_MB_EFF=$_ng_c
    [[ -n $_ng_t ]] && NGRAM_IO_THREADS_EFF=$_ng_t
    [[ -n $_ng_d ]] && NGRAM_DIRECT=$_ng_d
fi
PLE_ARGS=()
if [[ ${PLE_ON_DISK:-1} == 1 && $PLE != none ]]; then
    PLE_ARGS=(-mp "$PLE" --ngram-cache "$NGRAM_CACHE_MB_EFF" --ngram-io-threads "$NGRAM_IO_THREADS_EFF")
    [[ $NGRAM_DIRECT == 0 ]] && PLE_ARGS+=(--no-ngram-direct-io)
fi

# MTP 默认开（2026-12-05 实测 n=1 最优：43.76 -> 55.15 t/s，+26%）；
# 需要裸对照时用 nomtp 档。面板 startCommand 写的是 long，所以默认必须带 MTP，
# 否则每次都得改面板配置（daemon 不热加载）。
ENABLE_MTP=${ENABLE_MTP:-1}
case "$MODE" in
    nomtp|nomtpvram) ENABLE_MTP=0 ;;
esac

DRAFT_ARGS=()
if [[ $ENABLE_MTP == 1 ]]; then
    [[ -f $DRAFT ]] || { echo "[ERROR] MTP 档需要 draft 文件: $DRAFT"; exit 1; }
    DRAFT_ARGS+=(-md "$DRAFT" --spec-type draft-mtp --spec-draft-n-max "${SPEC_N_MAX:-1}")
    # 实验开关：/tmp/q4-spec 每行一个额外参数，原样追加到草稿参数后。
    # 调参期用，跑正式结论前必须清掉（否则残留会影响基线）。
    if [[ -f /tmp/q4-spec ]]; then
        while IFS= read -r _line; do
            [[ -n ${_line// /} ]] && DRAFT_ARGS+=($_line)
        done < /tmp/q4-spec
    fi
    echo "[INFO] MTP 已启用：draft=$(basename "$DRAFT")，n-max=${SPEC_N_MAX:-1}，额外=${DRAFT_ARGS[*]:4}"
fi

# GPU 频率：auto 档只跑约 1 GHz；high 档 decode +3~5%。
# rocm-smi 在本机可能触发 sudo 密码提示，非交互环境会卡住 →
# 加 < /dev/null 让它拿不到 tty 直接失败（而非阻塞），失败静默跳过。
if command -v rocm-smi >/dev/null 2>&1; then
    rocm-smi --setperflevel high < /dev/null >/dev/null 2>&1 || true
fi

# prompt/checkpoint 落 carve-out 开关（沿用 11-09 改造）：存在标记文件时强制回 CPU 堆。
if [[ -f /tmp/prompt_buf_off ]]; then
    export PROMPT_BUF_ON_GPU=0
fi

# prompt cache 与 checkpoint（KV 尺寸已按 L17 纠正为 4080 B/token 主 attention +
#   10880 的 indexer 是 QSA 索引不算 cache 复用口径）：
#   512K 单槽全量 KV ≈ 8.5 GiB（含双 KV），host available 约 9 GiB。
#   --cache-ram 8192：可缓存约 1 条全量，长 prompt 命中时不重复 prefill；
#   超限则跳过缓存，不挤爆 GTT（全局 OOM 阈值 avail 494 MiB）。
#   --ctx-checkpoints：checkpoint 用 ggml_prompt_bytes 走 Vulkan_HostDL，
#   **物理落 carve-out，直接计入 VRAM**（server-context.cpp:1386 fork 私有改造）。
#   单个 checkpoint 体积 ≈ tokens × 4080 B + 固定 SSM 126 MB（L17 纠正，旧 10880 已作废）。
#   512K 满载 46.7 + 2.0 ≈ 48.7 GB，余量 47 GB，ckpt=1 安全。
CTX_CACHE_RAM=${CTX_CACHE_RAM:-$(( N_PARALLEL > 1 ? 0 : 8192 ))}
# ★★★ 2 槽以上必须同时关掉 cache-ram 与 ctx-checkpoints（2026-12-06 实测崩溃）
#   两条路径都走 llama_context::state_seq_get_data → ggml_backend_tensor_get → ggml_abort：
#     create_checkpoint (server-context.cpp:2386) 与 slot::prompt_save (:328, 由 :1695/:2473 触发)
#   2 槽下这些 buffer 按单槽尺寸注册，拷贝越界直接 abort（进程整个退出，非单请求失败）。
#   关闭后 MTP 仍正常（实测 draft_n=63 / accepted=56 / 62.37 t/s）。
#   代价：失去跨任务 prompt cache 复用；同对话续轮不受影响（槽内 KV 仍保留）。
CTX_CHECKPOINTS=${CTX_CHECKPOINTS:-$(( N_PARALLEL > 1 ? 0 : 1 ))}
# A/B 开关：/tmp/q4-slotpath 第 1 行写目录 → 启用 --slot-save-path（KV/SSM 状态快照落盘）。
# 2026-12-12 起配合 server-context.cpp 的 hybrid 复用补丁使用：restore 后不再强制
# full re-processing（checkpoints 为空但 memory 已完整还原时直接复用 pos）。
SLOT_ARGS=()
if [[ -f /tmp/q4-slotpath ]]; then
    _sp=$(head -n1 /tmp/q4-slotpath | tr -d '[:space:]')
    if [[ -n $_sp ]]; then
        mkdir -p "$_sp"
        SLOT_ARGS=(--slot-save-path "$_sp")
    fi
fi
if (( N_PARALLEL > 1 )); then
    TUNING=(
        -ctk q8_0 -ctv q8_0
        --context-shift
        --cache-ram 0
        --ctx-checkpoints 0
    )
else
    TUNING=(
        -ctk q8_0 -ctv q8_0
        --context-shift
        --cache-idle-slots -cms 8192
        --cache-ram "$CTX_CACHE_RAM"
        --ctx-checkpoints "$CTX_CHECKPOINTS"
    )
fi

CMD=(
    "$BIN_DIR/llama-server"
    -m "$MODEL" "${PLE_ARGS[@]}" "${DRAFT_ARGS[@]}"
    -ngl 999 "${CTX_ARGS[@]}" --alias "$ALIAS"
)
[[ -n $MMPROJ ]] && CMD+=(--mmproj "$MMPROJ")

UI_PATH=${UI_PATH-/home/<user>/llama-ui-zh}
[[ -n $UI_PATH && -d $UI_PATH ]] && CMD+=(--path "$UI_PATH")

CMD+=( "${TUNING[@]}" "${SLOT_ARGS[@]}" "${REASONING[@]}" --fit off --metrics --host 0.0.0.0 --port "$PORT" )

API_KEY_FILE=${API_KEY_FILE-/home/<user>/.llama-api-key}
if [[ -f $API_KEY_FILE ]]; then
    CMD+=(--api-key-file "$API_KEY_FILE")
else
    echo "[WARN] 未找到密钥文件 $API_KEY_FILE → 无鉴权启动（公网暴露风险）"
fi

# ---- 前台还是后台 ----
# 面板 / 守护进程下没有 tty：此时必须 exec 前台，否则脚本 setsid 后台后立即退出，
# 面板会判定"进程已退出"并无限重启（2026-12-05 实测踩到，日志刷满 autoRestart）。
FOREGROUND=0
case "$MODE" in
    fg) FOREGROUND=1 ;;
    bg) FOREGROUND=0 ;;
    *)  if [[ -n ${FORCE_BG:-} ]]; then FOREGROUND=0; else [[ -t 0 ]] || FOREGROUND=1; fi ;;
esac

if (( FOREGROUND )); then
    # 面板下 stdout 是管道：一旦面板侧读端关闭，llama-server 写日志会吃 SIGPIPE 静默退出。
    # 这里直接重定向到独立日志文件（行缓冲），面板只看退出码，排查看文件。
    exec >>"$LOG" 2>&1
    echo "[INFO] 前台模式，加载约 15~30 秒（含 PLE 表按需读取）；日志 $LOG"
    exec stdbuf -oL -eL "${CMD[@]}"
else
    cd "$BIN_DIR"
    setsid nohup "${CMD[@]}" > "$LOG" 2>&1 &
    echo $! > "$PIDFILE"
    disown
    echo "已启动 PID $(cat "$PIDFILE")，模式=$MODE，日志 $LOG"
fi
