#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""按「只降 dense」策略，为 llama-quantize 生成 --tensor-type-file 规则。

背景（2026-12-12）：
  Qwen4-35B-A3B 去审查 UD-Q4_K_M 的每 token 读取量 3248 MB，比现役 P1Q5dense
  （2509 MB）高 29%。差异全在 dense 结构：Q4_K_M 的 413 个 Q8_0 张量
  （hc_*_inject / hc_*_up / ffn_*_shexp / attn_* / ssm_*）合计 2.24 GiB，
  而 P1 已把它们降到 q5_K。expert 部分 Q4_K_M 反而更轻（IQ4_XS + Q5_K 混合）。

策略：Q8_0 → q5_K，output → q6_K，其余张量保持原类型（同族重打包，损失可忽略）。

用法:
  ./gen-quant-rules.py <源.gguf> <输出规则.txt> [--dense q5_K] [--output q6_K]
                       [--down-exps 原样|q4_K]
"""
import argparse
import sys

sys.path.insert(0, '/home/<user>/llama-qwen4exp-rocmfpx/gguf-py')
from gguf import GGUFReader

# ggml_type -> llama-quantize 认的类型名（ggml_type_name 返回值）
KEEP = {
    'F32': 'f32', 'F16': 'f16', 'BF16': 'bf16',
    'Q4_K': 'q4_K', 'Q5_K': 'q5_K', 'Q6_K': 'q6_K', 'Q8_0': 'q8_0',
    'IQ4_NL': 'iq4_nl', 'IQ4_XS': 'iq4_xs',
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('out')
    ap.add_argument('--dense', default='q5_K', help='Q8_0 dense 张量的目标类型')
    ap.add_argument('--output-type', default='q6_K', help='output.weight 的目标类型')
    ap.add_argument('--down-exps', default='keep',
                    help='ffn_down_exps 的目标类型；keep=保持原类型')
    ap.add_argument('--extra', action='append', default=[],
                    help='额外规则 name=type，用于其他分片里的张量'
                         '（如 PLE sidecar: per_layer_token_embd.weight=iq4_nl）')
    args = ap.parse_args()

    r = GGUFReader(args.src)
    lines = []
    stat = {}
    for t in r.tensors:
        name = t.name
        ty = t.tensor_type.name
        if name == 'output.weight':
            target = args.output_type
        elif args.down_exps != 'keep' and name.endswith('ffn_down_exps.weight'):
            target = args.down_exps
        elif ty == 'Q8_0':
            target = args.dense
        else:
            target = KEEP.get(ty)
            if target is None:
                print(f'[ERROR] 未知类型 {ty} -> {name}', file=sys.stderr)
                return 1
        # 必须锚定：llama-quantize 用 regex_search + 首个命中生效，
        # 非锚定的 `token_embd\.weight` 会误伤 `per_layer_token_embd.weight`
        # （PLE sidecar，10.7 GiB，2026-12-12 实测被降成 q5_1 多出 3.5 GiB）
        esc = name.replace('.', r'\.')
        lines.append(f'^{esc}$={target}')
        stat[(ty, target)] = stat.get((ty, target), 0) + 1

    # 其他分片的张量（PLE sidecar 在 -00002 里，GGUFReader 读 -00001 看不到）
    for spec in args.extra:
        name, _, ty = spec.partition('=')
        if not name or not ty:
            print(f'[ERROR] --extra 格式应为 name=type: {spec}', file=sys.stderr)
            return 1
        esc = name.replace('.', r'\.')
        lines.append(f'^{esc}$={ty}')
        print(f'[extra] {name} -> {ty}')

    with open(args.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')

    print(f'已写 {len(lines)} 条规则 -> {args.out}')
    print(f"{'源类型':>8} {'目标':>8} {'张量数':>6}")
    for (a, b), n in sorted(stat.items(), key=lambda x: -x[1]):
        print(f'{a:>8} {b:>8} {n:>6}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
