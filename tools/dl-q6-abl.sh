#!/bin/bash
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# 下载 Qwen4-35B-A3B abliterated UD-Q6_K_XL 两分片（去审查 Q6 档）
set -u
B="https://hf-mirror.com/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF/resolve/main/UD-Q6_K_XL"
D="/home/<user>/models/magnitude-qwen4-abl-q6kxl"
mkdir -p "$D"
T=/home/<user>/WorkBuddy/调试本地模型/tools/hf-parallel-download.py
for i in 00001 00002; do
  f="Qwen4-35B-A3B-abliterated-UD-Q6_K_XL-$i-of-00002.gguf"
  echo "[$(date +%H:%M:%S)] start $f"
  for try in 1 2 3 4 5; do
    python3 "$T" "$B/$f" "$D/$f" 8 256 && break
    echo "[$(date +%H:%M:%S)] retry$try $f"
  done
done
echo "[$(date +%H:%M:%S)] ALL DONE"
ls -l "$D"
