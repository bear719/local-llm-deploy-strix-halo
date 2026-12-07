#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""GGUF 静态解剖：张量类型分布 + 每 token 必读字节（MoE 按激活专家数折算）。

只读 GGUF 头部（metadata + tensor info），不读权重数据，秒级完成。

每 token 必读口径（decode 阶段，单 token 前向，扣掉 KV）：
  1. token_embd：只读 1 行 → 忽略（<1 MB）
  2. output / output_norm：全读（若 tie_word_embeddings 则不存在 output）
  3. expert 权重（*_exps）：只读激活的 n_expert_used 个 → 字节 × used/total
  4. 其余全部张量（attn / ssm / dense / shexp / gate_inp）：全读
  5. per_layer_token_embd（PLE 大表，sidecar）不计入 —— 它走 --ngram-on-disk，
     每 ubatch 只 pread 命中行，不占常驻带宽预算

用法：
  ./gguf-bpw.py <file.gguf> [--json]
  ./gguf-bpw.py a.gguf b.gguf --diff      # 两两对比，输出差值表
"""
import json
import os
import struct
import sys

# ggml_type -> (block_elems, block_bytes)
TYPE_INFO = {
    0: ("F32", 1, 4), 1: ("F16", 1, 2), 2: ("Q4_0", 32, 18), 3: ("Q4_1", 32, 20),
    6: ("Q5_0", 32, 22), 7: ("Q5_1", 32, 24), 8: ("Q8_0", 32, 34), 9: ("Q8_1", 32, 36),
    10: ("Q2_K", 256, 84), 11: ("Q3_K", 256, 110), 12: ("Q4_K", 256, 144),
    13: ("Q5_K", 256, 176), 14: ("Q6_K", 256, 210), 15: ("Q8_K", 256, 292),
    16: ("IQ2_XXS", 256, 66), 17: ("IQ2_XS", 256, 74), 18: ("IQ3_XXS", 256, 98),
    19: ("IQ1_S", 256, 50), 20: ("IQ4_NL", 32, 18), 21: ("IQ3_S", 256, 110),
    22: ("IQ2_S", 256, 82), 23: ("IQ4_XS", 256, 136), 24: ("I8", 1, 1),
    25: ("I16", 1, 2), 26: ("I32", 1, 4), 27: ("I64", 1, 8), 28: ("F64", 1, 8),
    29: ("IQ1_M", 256, 56), 30: ("BF16", 1, 2), 34: ("TQ1_0", 256, 54),
    35: ("TQ2_0", 256, 66), 39: ("MXFP4", 32, 17), 40: ("Q4_0_4_4", 32, 18),
}

# metadata value type -> struct format / 特殊处理
META_FIXED = {
    0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i",
    6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d",
}


class Reader:
    def __init__(self, f):
        self.f = f

    def u32(self):
        return struct.unpack("<I", self.f.read(4))[0]

    def u64(self):
        return struct.unpack("<Q", self.f.read(8))[0]

    def i32(self):
        return struct.unpack("<i", self.f.read(4))[0]

    def string(self):
        n = self.u64()
        return self.f.read(n).decode("utf-8", "replace")

    def skip_value(self, vtype):
        if vtype == 8:  # string
            n = self.u64()
            self.f.seek(n, 1)
        elif vtype == 9:  # array
            atype = self.u32()
            n = self.u64()
            if atype == 8:
                for _ in range(n):
                    self.skip_value(8)
            elif atype in META_FIXED:
                self.f.seek(struct.calcsize(META_FIXED[atype]) * n, 1)
            else:
                raise ValueError("bad array elem type %d" % atype)
        elif vtype in META_FIXED:
            self.f.seek(struct.calcsize(META_FIXED[vtype]), 1)
        else:
            raise ValueError("bad meta type %d" % vtype)

    def read_value(self, vtype):
        if vtype == 8:
            return self.string()
        if vtype == 9:
            atype = self.u32()
            n = self.u64()
            out = []
            for _ in range(min(n, 8)):
                out.append(self.read_value(atype))
            if n > 8:
                self.skip_value_array_rest(atype, n - 8)
                return out + ["...(%d)" % n]
            return out
        if vtype in META_FIXED:
            return struct.unpack(META_FIXED[vtype], self.f.read(struct.calcsize(META_FIXED[vtype])))[0]
        raise ValueError("bad meta type %d" % vtype)

    def skip_value_array_rest(self, atype, n):
        if atype == 8:
            for _ in range(n):
                self.skip_value(8)
        elif atype in META_FIXED:
            self.f.seek(struct.calcsize(META_FIXED[atype]) * n, 1)
        else:
            raise ValueError("bad array elem type %d" % atype)


def tensor_bytes(dims, ttype):
    if ttype not in TYPE_INFO:
        raise ValueError("unknown ggml type %d" % ttype)
    _, be, bb = TYPE_INFO[ttype]
    n = 1
    for d in dims:
        n *= d
    if n % be:
        return n * bb  # 兜底
    return n // be * bb


def parse(path):
    size = os.path.getsize(path)
    meta = {}
    tensors = []
    with open(path, "rb") as f:
        magic = f.read(4)
        if magic != b"GGUF":
            raise ValueError("not gguf: %s" % path)
        r = Reader(f)
        version = r.u32()
        n_tensors = r.u64()
        n_kv = r.u64()
        for _ in range(n_kv):
            key = r.string()
            vtype = r.u32()
            if key.startswith(("tokenizer.ggml.", "general.license", "general.tags")):
                r.skip_value(vtype)
                meta[key] = "<skipped>"
            else:
                meta[key] = r.read_value(vtype)
        for _ in range(n_tensors):
            name = r.string()
            nd = r.u32()
            dims = [r.u64() for _ in range(nd)]
            ttype = r.u32()
            off = r.u64()
            tensors.append({"name": name, "dims": dims, "type": ttype,
                            "bytes": tensor_bytes(dims, ttype), "offset": off})
    return {"path": path, "size": size, "version": version,
            "meta": meta, "tensors": tensors}


def dissect(g):
    meta = g["meta"]
    n_expert = meta.get("qwen4exp.expert_count") or meta.get("qwen4.expert_count") or 256
    n_used = meta.get("qwen4exp.expert_used_count") or meta.get("qwen4.expert_used_count") or 8
    tie = meta.get("qwen4exp.tie_word_embeddings", meta.get("qwen4.tie_word_embeddings", False))

    by_type = {}
    for t in g["tensors"]:
        nm = TYPE_INFO.get(t["type"], ("T%d" % t["type"], 1, 1))[0]
        e = by_type.setdefault(nm, [0, 0])
        e[0] += 1
        e[1] += t["bytes"]

    per_token = 0
    detail = {"expert_full": 0, "expert_read": 0, "dense": 0, "output": 0, "embd": 0}
    for t in g["tensors"]:
        n = t["name"]
        b = t["bytes"]
        if "per_layer_token_embd" in n:
            detail["embd"] += b          # sidecar / PLE，不计
            continue
        if n.startswith("token_embd"):
            detail["embd"] += b
            continue
        if n.startswith("output"):
            detail["output"] += b
            per_token += b
            continue
        if n.endswith("_exps.weight"):
            detail["expert_full"] += b
            share = b * n_used // n_expert
            detail["expert_read"] += share
            per_token += share
            continue
        detail["dense"] += b
        per_token += b

    return {
        "file": os.path.basename(g["path"]),
        "size_gib": g["size"] / 2**30,
        "n_tensors": len(g["tensors"]),
        "arch": meta.get("general.architecture"),
        "name": meta.get("general.name"),
        "n_expert": n_expert, "n_used": n_used, "tie": tie,
        "by_type": by_type,
        "per_token_mb": per_token / 1e6,
        "detail_mb": {k: v / 1e6 for k, v in detail.items()},
    }


def fmt(d):
    L = []
    L.append("=" * 78)
    L.append("%s" % d["file"])
    L.append("  大小 %.2f GiB ｜ 张量 %d ｜ arch=%s" % (d["size_gib"], d["n_tensors"], d["arch"]))
    L.append("  general.name = %s" % d["name"])
    L.append("  专家 %d 选 %d ｜ tie_word_embeddings=%s" % (d["n_expert"], d["n_used"], d["tie"]))
    L.append("-" * 78)
    L.append("  %-10s %6s %12s %10s" % ("类型", "个数", "体积 GiB", "占比"))
    tot = d["size_gib"]
    for k, (c, b) in sorted(d["by_type"].items(), key=lambda x: -x[1][1]):
        L.append("  %-10s %6d %12.2f %9.1f%%" % (k, c, b / 2**30, b / 2**30 / tot * 100))
    L.append("-" * 78)
    dm = d["detail_mb"]
    L.append("  每 token 必读：%.0f MB" % d["per_token_mb"])
    L.append("    dense/attn/ssm/shexp 全读 : %.0f MB" % dm["dense"])
    L.append("    expert 激活切片(%d/%d)     : %.0f MB  (全量 %.0f MB)"
             % (d["n_used"], d["n_expert"], dm["expert_read"], dm["expert_full"]))
    L.append("    output 全读               : %.0f MB" % dm["output"])
    L.append("    token_embd/PLE 不计       : %.0f MB" % dm["embd"])
    L.append("=" * 78)
    return "\n".join(L)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = [a for a in sys.argv[1:] if a.startswith("--")]
    if not args:
        print(__doc__)
        return 1
    ds = [dissect(parse(p)) for p in args]
    if "--json" in flags:
        print(json.dumps(ds, ensure_ascii=False, indent=1))
        return 0
    for d in ds:
        print(fmt(d))
    if "--diff" in flags and len(ds) == 2:
        a, b = ds
        print("差值（B − A）：")
        print("  体积      %+.2f GiB (%.1f%%)" % (b["size_gib"] - a["size_gib"],
                                             (b["size_gib"] / a["size_gib"] - 1) * 100))
        print("  每 token  %+.0f MB  (%.1f%%)" % (b["per_token_mb"] - a["per_token_mb"],
                                              (b["per_token_mb"] / a["per_token_mb"] - 1) * 100))
        ka, kb = a["by_type"], b["by_type"]
        for k in sorted(set(ka) | set(kb)):
            va = ka.get(k, (0, 0))[1] / 2**30
            vb = kb.get(k, (0, 0))[1] / 2**30
            if abs(vb - va) > 0.01:
                print("    %-8s %7.2f → %7.2f GiB  (%+.2f)" % (k, va, vb, vb - va))
    return 0


if __name__ == "__main__":
    sys.exit(main())
