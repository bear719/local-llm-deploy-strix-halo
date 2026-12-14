#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""探查 GGUFReader 的 fields / tensors 结构，为合并脚本做准备。"""
import sys
sys.path.insert(0, '/home/<user>/llama-qwen4exp-rocmfpx/gguf-py')
from gguf import GGUFReader, GGUFValueType

r = GGUFReader('/home/<user>/models/Qwen3.6-35B-A3B-Uncensored-Q5_K_P.gguf')
print('fields 数量:', len(r.fields))
for name, f in list(r.fields.items())[:14]:
    try:
        c = f.contents()
        cs = repr(c)
        cs = cs[:100] + ('...' if len(cs) > 100 else '')
    except Exception as e:
        cs = f'<contents 失败: {e}>'
    print(f'{name:40s} types={f.types}  contents={cs}')

print('\n=== 张量对象属性 ===')
for t in r.tensors[:2]:
    print(f'name={t.name}  tensor_type={t.tensor_type}({t.tensor_type.name})  shape={t.shape}  n_bytes={t.n_bytes}')
    print(f'  data: dtype={t.data.dtype}  shape={t.data.shape}  nbytes={t.data.nbytes}')
