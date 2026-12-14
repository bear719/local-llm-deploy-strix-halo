#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""把下载好的 .partNN 按序号拼接成完整 GGUF（不删除 part，避免批量删除拦截）。

用法: ./merge-parts.py <part 前缀> <输出文件>
例:   ./merge-parts.py "/path/xxx-00001-of-00002.gguf" "/path/xxx-00001-of-00002.gguf.out"
"""
import os
import sys

prefix = sys.argv[1]
out = sys.argv[2]

parts = []
i = 0
while True:
    p = f"{prefix}.part{i:04d}"
    if not os.path.exists(p):
        break
    parts.append(p)
    i += 1

if not parts:
    sys.exit("未找到任何 part 文件")

total = sum(os.path.getsize(p) for p in parts)
print(f"分片数 {len(parts)}，合计 {total} 字节（{total/1024**3:.3f} GiB）")
print(f"输出 {out}")

with open(out, "wb") as fo:
    for idx, p in enumerate(parts):
        with open(p, "rb") as fi:
            while True:
                buf = fi.read(64 << 20)
                if not buf:
                    break
                fo.write(buf)
        if (idx + 1) % 20 == 0 or idx + 1 == len(parts):
            print(f"  [{idx+1}/{len(parts)}]", flush=True)

print(f"完成：{os.path.getsize(out)} 字节")
