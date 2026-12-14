#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""列出 GGUF 的关键 KV 与张量清单（用于判断 MTP 层能否合并进主体）。

用法:
    python3 tools/gguf-tensors.py <file.gguf> [--filter nextn|blk.40|...]
"""
import sys
import struct


def read_str(f):
    n = struct.unpack('<Q', f.read(8))[0]
    return f.read(n).decode('utf-8', errors='replace')


def main():
    path = sys.argv[1]
    filt = None
    if '--filter' in sys.argv:
        filt = sys.argv[sys.argv.index('--filter') + 1]

    with open(path, 'rb') as f:
        magic = f.read(4)
        if magic != b'GGUF':
            print('非 GGUF 文件')
            return
        ver = struct.unpack('<I', f.read(4))[0]
        n_tensors = struct.unpack('<Q', f.read(8))[0]
        n_kv = struct.unpack('<Q', f.read(8))[0]
        print(f'版本={ver}  张量数={n_tensors}  KV数={n_kv}')

        # ---- 读 KV ----
        kv = {}
        T_SIZE = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

        def skip_val(t):
            if t == 8:
                read_str(f)
            elif t == 9:
                at = struct.unpack('<I', f.read(4))[0]
                n = struct.unpack('<Q', f.read(8))[0]
                if at == 8:
                    for _ in range(n):
                        read_str(f)
                elif at == 9:
                    for _ in range(n):
                        at2 = struct.unpack('<I', f.read(4))[0]
                        n2 = struct.unpack('<Q', f.read(8))[0]
                        if at2 == 8:
                            for _ in range(n2):
                                read_str(f)
                        else:
                            f.seek(T_SIZE.get(at2, 4) * n2, 1)
                else:
                    f.seek(T_SIZE.get(at, 4) * n, 1)
            else:
                f.seek(T_SIZE.get(t, 4), 1)

        def read_val(t):
            if t == 8:
                return read_str(f)
            if t == 4:
                return struct.unpack('<I', f.read(4))[0]
            if t == 5:
                return struct.unpack('<i', f.read(4))[0]
            if t == 10:
                return struct.unpack('<Q', f.read(8))[0]
            if t == 11:
                return struct.unpack('<q', f.read(8))[0]
            if t == 6:
                return struct.unpack('<f', f.read(4))[0]
            if t == 7:
                return f.read(1)[0] == 1
            if t == 0:
                return f.read(1)[0]
            if t == 1:
                return struct.unpack('<b', f.read(1))[0]
            if t == 2:
                return struct.unpack('<H', f.read(2))[0]
            if t == 3:
                return struct.unpack('<h', f.read(2))[0]
            if t == 12:
                return struct.unpack('<d', f.read(8))[0]
            skip_val(t)
            return '(跳过的数组/未知)'

        for _ in range(n_kv):
            k = read_str(f)
            t = struct.unpack('<I', f.read(4))[0]
            v = read_val(t)
            kv[k] = v

        print('\n--- 关键 KV ---')
        for k in sorted(kv):
            if any(x in k for x in ['architecture', 'nextn', 'block_count', 'file_type',
                                    'name', 'context_length', 'expert_count',
                                    'embedding_length', 'split']):
                v = kv[k]
                if isinstance(v, str) and len(v) > 80:
                    v = v[:80] + '...'
                print(f'  {k} = {v}')

        # ---- 读张量信息 ----
        tt = {}
        for _ in range(n_tensors):
            name = read_str(f)
            n_dims = struct.unpack('<I', f.read(4))[0]
            dims = [struct.unpack('<Q', f.read(8))[0] for _ in range(n_dims)]
            ttype = struct.unpack('<I', f.read(4))[0]
            offset = struct.unpack('<Q', f.read(8))[0]
            tt[name] = (ttype, dims, offset)

        print(f'\n--- 张量清单（共 {len(tt)} 个，按名称排序）---')
        for name in sorted(tt):
            if filt and filt not in name:
                continue
            ttype, dims, offset = tt[name]
            print(f'  {name:55s} type={ttype:2d} dims={dims} off={offset}')

        # ---- 统计 block 编号范围 ----
        blocks = set()
        import re
        for name in tt:
            m = re.match(r'blk\.(\d+)\.', name)
            if m:
                blocks.add(int(m.group(1)))
        if blocks:
            print(f'\n--- block 编号范围: {min(blocks)} ~ {max(blocks)}（共 {len(blocks)}）---')


if __name__ == '__main__':
    main()
