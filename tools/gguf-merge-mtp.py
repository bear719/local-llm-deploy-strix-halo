#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""把外挂的 MTP-ONLY GGUF（blk.40.*，含 nextn 子层）合并进主体 GGUF，
造出一个「内置 nextn」的单文件模型，供 Magnitude 的 built-in drafter 使用。

原理：
  实体 block_count=40（blk.0~39）+ 输出头；
  MTP-ONLY 是完整第 41 层（blk.40.*，其中含 blk.40.nextn.* 的 ek_proj/enorm/hnorm/
  shared_head_norm），外加重复的 output/output_norm/token_embd（丢弃）。
  合并 = 复制主体全部 KV 与张量 + 把 block_count 改为 41 + 追加 nextn_predict_layers=1
        + 追加 20 个 blk.40.* 张量。

用法:
    python3 tools/gguf-merge-mtp.py <主体.gguf> <MTP-ONLY.gguf> <输出.gguf>
"""
import os
import sys

sys.path.insert(0, '/home/<user>/llama-qwen4exp-rocmfpx/gguf-py')
from gguf import GGUFReader, GGUFWriter, GGUFValueType  # noqa: E402

# 这些 KV 不直接复制（内部字段 / 需改写）
SKIP_KEYS = {
    'GGUF.version', 'GGUF.tensor_count', 'GGUF.kv_count',
    'general.architecture',          # GGUFWriter 构造时已按 arch 写入
    'qwen35moe.block_count',         # 改写为 41
    'qwen35moe.nextn_predict_layers',  # 新增为 1
}

# MTP-ONLY 里与主体重复、不能带进输出的张量
DROP_TENSORS = {'output.weight', 'output_norm.weight', 'token_embd.weight'}


def human(n):
    return f'{n / 1e9:.2f} GB'


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 1
    main_path, mtp_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]

    print(f'[读] 主体 {main_path}')
    r_main = GGUFReader(main_path)
    print(f'     张量 {len(r_main.tensors)}  KV {len(r_main.fields)}')
    print(f'[读] MTP {mtp_path}')
    r_mtp = GGUFReader(mtp_path)

    # MTP 侧只取 blk.40.*
    mtp_tensors = [t for t in r_mtp.tensors
                   if t.name.startswith('blk.40.') and t.name not in DROP_TENSORS]
    print(f'     待合并 MTP 张量 {len(mtp_tensors)} 个，合计 '
          f'{human(sum(t.n_bytes for t in mtp_tensors))}')

    n_main_blocks = int(r_main.fields['qwen35moe.block_count'].contents())
    print(f'[计划] block_count {n_main_blocks} -> {n_main_blocks + 1}，'
          f'nextn_predict_layers = 1')

    out_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(out_dir, exist_ok=True)
    if os.path.exists(out_path):
        os.remove(out_path)

    w = GGUFWriter(out_path, arch='qwen35moe')

    # ---- 1. 复制主体 KV ----
    n_kv = 0
    for name, f in r_main.fields.items():
        if name in SKIP_KEYS:
            continue
        vt = f.types[0]
        val = f.contents()
        if vt == GGUFValueType.ARRAY:
            sub = f.types[-1]
            # 数组值转成 Python list，避免 numpy 标量写入异常
            if hasattr(val, 'tolist'):
                val = val.tolist()
            w.add_key_value(name, val, vt, sub)
        else:
            if hasattr(val, 'item'):
                val = val.item()
            w.add_key_value(name, val, vt)
        n_kv += 1
    print(f'[KV] 复制 {n_kv} 条')

    # ---- 2. 改写 / 新增关键 KV ----
    w.add_uint32('qwen35moe.block_count', n_main_blocks + 1)
    w.add_uint32('qwen35moe.nextn_predict_layers', 1)

    # ---- 3. 复制主体全部张量（原始量化字节，不重编码）----
    # 注意：不传 raw_shape。量化张量的 t.data 是字节视图（如 Q6_K: (248320, 1680)），
    # add_tensor_info 会自己用 quant_shape_from_byte_shape 反推真实形状（1680/210=8 → 8*256=2048）。
    # 若显式传 raw_shape 会与字节形状校验冲突而报错。
    total = 0
    for i, t in enumerate(r_main.tensors):
        w.add_tensor(t.name, t.data, raw_dtype=t.tensor_type)
        total += t.n_bytes
        if (i + 1) % 200 == 0:
            print(f'     主体张量 {i + 1}/{len(r_main.tensors)} ... {human(total)}', flush=True)
    print(f'[张量] 主体 {len(r_main.tensors)} 个，{human(total)}')

    # ---- 4. 追加 MTP 的 blk.40.* ----
    add = 0
    for t in mtp_tensors:
        w.add_tensor(t.name, t.data, raw_dtype=t.tensor_type)
        add += t.n_bytes
    print(f'[张量] MTP {len(mtp_tensors)} 个，{human(add)}')

    # ---- 5. 落盘 ----
    print(f'[写] {out_path}  （预计 {human(total + add)}，需数分钟）', flush=True)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()

    sz = os.path.getsize(out_path)
    print(f'[完成] {out_path}  {sz} 字节 ({human(sz)})')
    print(f'[校验] 期望 ≈ {total + add} 字节（含对齐冗余）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
