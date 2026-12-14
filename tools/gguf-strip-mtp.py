#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""从 Qwen4 GGUF 中剥离内置 nextn（MTP）层，造出 block_count=40 的主体。

用途：Magnitude 的 DFlash2 drafter 只对 block_count=40 的 qwen4exp 配置绑定；
本地 abliterated/UD/P1 权重都是 41 层（MTP 已并入），fingerprint 不匹配。
剥离 blk.40.* + 删 nextn_predict_layers + block_count 改 40 后，fingerprint 才有机会命中。

用法:
    python3 tools/gguf-strip-mtp.py <输入.gguf> <输出.gguf>
"""
import os
import sys

sys.path.insert(0, '/home/<user>/llama-qwen4exp-rocmfpx/gguf-py')
from gguf import GGUFReader, GGUFWriter, GGUFValueType  # noqa: E402

ARCH = 'qwen4exp'
SKIP_KEYS = {
    'GGUF.version', 'GGUF.tensor_count', 'GGUF.kv_count',
    'general.architecture',
    f'{ARCH}.block_count',            # 改写为 40
    f'{ARCH}.nextn_predict_layers',   # 删除
    # llama-gguf-split --merge 会留下分片字段，单文件带上会被判定为损坏/分片不一致
    'split.no', 'split.count', 'split.tensors.count',
}

# 按「层数」索引的数组 KV：block_count 41 -> 40 时必须同步截断最后一项，
# 否则 Magnitude 报 "Has parts Magnitude doesn't recognize"（长度与层数不符）。
TRUNCATE_KEYS = {
    f'{ARCH}.attention.recurrent_layers',
    f'{ARCH}.attention.compress_ratios',
}


def human(n):
    return f'{n / 1e9:.2f} GB'


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    src, out = sys.argv[1], sys.argv[2]

    print(f'[读] {src}')
    r = GGUFReader(src)
    n_blocks = int(r.fields[f'{ARCH}.block_count'].contents())
    keep, drop = [], []
    for t in r.tensors:
        (drop if t.name.startswith('blk.40.') else keep).append(t)
    print(f'     张量 {len(r.tensors)}  KV {len(r.fields)}  block_count {n_blocks}')
    print(f'[计划] 丢弃 {len(drop)} 个 blk.40.* 张量（{human(sum(t.n_bytes for t in drop))}）'
          f' 保留 {len(keep)} 个；block_count -> {n_blocks - 1}；删 nextn_predict_layers')

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    if os.path.exists(out):
        os.remove(out)

    w = GGUFWriter(out, arch=ARCH)
    n_kv = 0
    for name, f in r.fields.items():
        if name in SKIP_KEYS:
            continue
        vt = f.types[0]
        val = f.contents()
        if vt == GGUFValueType.ARRAY:
            if hasattr(val, 'tolist'):
                val = val.tolist()
            if name in TRUNCATE_KEYS and len(val) == n_blocks:
                val = val[:-1]
                print(f'[截断] {name} {n_blocks} -> {len(val)}')
            w.add_key_value(name, val, vt, f.types[-1])
        else:
            if hasattr(val, 'item'):
                val = val.item()
            w.add_key_value(name, val, vt)
        n_kv += 1
    print(f'[KV] 复制 {n_kv} 条')

    w.add_uint32(f'{ARCH}.block_count', n_blocks - 1)

    total = 0
    for i, t in enumerate(keep):
        # 不传 raw_shape：量化张量形状由字节形状反推（见 2026-12-12 合并 MTP 的坑）
        w.add_tensor(t.name, t.data, raw_dtype=t.tensor_type)
        total += t.n_bytes
        if (i + 1) % 200 == 0:
            print(f'     张量 {i + 1}/{len(keep)} ... {human(total)}', flush=True)
    print(f'[张量] {len(keep)} 个 {human(total)}')

    print(f'[写] {out}', flush=True)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()

    sz = os.path.getsize(out)
    print(f'[完成] {sz} 字节 ({human(sz)})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
