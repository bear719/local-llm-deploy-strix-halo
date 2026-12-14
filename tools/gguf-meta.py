#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""读取 GGUF 头部元数据，输出架构/量化类型/层数/上下文/是否含 MTP 头。

用途：判断本地已有 GGUF 能否被 Magnitude 引擎识别（架构 + 量化类型 + drafter）。
"""
import glob
import os
import struct
import sys

# GGUF v3 metadata value type -> size（标量）
SCALAR_SIZE = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def read_meta(path):
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            return None

        def u32():
            return struct.unpack("<I", f.read(4))[0]

        def u64():
            return struct.unpack("<Q", f.read(8))[0]

        def gstr():
            n = u64()
            return f.read(n).decode("utf-8", errors="replace")

        ver = u32()
        n_tensors = u64()
        n_kv = u64()
        meta = {}

        def read_val(t):
            if t == 0:
                return f.read(1)[0]
            if t == 1:
                return struct.unpack("<b", f.read(1))[0]
            if t == 2:
                return struct.unpack("<H", f.read(2))[0]
            if t == 3:
                return struct.unpack("<h", f.read(2))[0]
            if t == 4:
                return u32()
            if t == 5:
                return struct.unpack("<i", f.read(4))[0]
            if t == 6:
                return struct.unpack("<f", f.read(4))[0]
            if t == 7:
                return f.read(1)[0] == 1
            if t == 8:
                return gstr()
            if t in (10,):
                return u64()
            if t == 11:
                return struct.unpack("<q", f.read(8))[0]
            if t == 12:
                return struct.unpack("<d", f.read(8))[0]
            return None

        for _ in range(n_kv):
            key = gstr()
            t = u32()
            if t == 9:  # array
                at = u32()
                n = u64()
                keep = []
                for _ in range(n):
                    keep.append(read_val(at))
                meta[key] = keep if n <= 20 else f"<array t={at} n={n}>"
            else:
                meta[key] = read_val(t)
        return {"ver": ver, "n_tensors": n_tensors, "meta": meta}


def main():
    pats = sys.argv[1:] or ["/home/<user>/models/*.gguf"]
    files = []
    for p in pats:
        files.extend(sorted(glob.glob(p)))

    for p in files:
        try:
            r = read_meta(p)
            if not r:
                print(f"{os.path.basename(p)}: 非 GGUF")
                continue
            m = r["meta"]
            arch = m.get("general.architecture", "?")
            print(f"\n{os.path.basename(p)}  ({os.path.getsize(p)/1e9:.2f} GB)")
            print(f"  arch          {arch}")
            print(f"  name          {m.get('general.name', '?')}")
            print(f"  file_type     {m.get('general.file_type', '?')}")
            print(f"  block_count   {m.get(arch + '.block_count', '?')}")
            print(f"  context_len   {m.get(arch + '.context_length', '?')}")
            print(f"  tensors       {r['n_tensors']}")
            nextn = m.get(arch + ".nextn_predict_layers")
            if nextn:
                print(f"  ★MTP heads    nextn_predict_layers={nextn}")
            else:
                print(f"  MTP heads     无")
        except Exception as e:
            print(f"{os.path.basename(p)}: 解析失败 {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
