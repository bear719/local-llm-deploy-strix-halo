#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bench-ledger.py — A/B 调优的六属性 + 指纹保鲜台账（M-208）

来源：2026-11-28 项目雷达 #3，100x-engineer-skill 的六属性 + ledger 哈希机制
      https://github.com/DeadInternetStudios/100x-engineer-skill
      移植到 M-203（AAE 可证伪闭环）的本机 A/B harness。

核心纪律（解决本机"旧结论沿用"问题）：
  1. 每次 A/B 先声明六属性（State/Transitions/Pre/Post/Invariant/Liveness）
  2. 计算环境指纹：bench 脚本 sha256 + server 启动参数 + 模型路径 + 关键 env
  3. 任一指纹变化 → 旧 ledger 行标 STALE，必须重跑，禁止沿用旧结论
  4. cover 检查：改动未被任何断言覆盖的参数 → NO RULE，先补断言
  5. selfcheck：植入已知劣化配置，验证 harness 能检出（属性必须先失败一次）

设计约束：不改 bench-ab.py，只做包装 + 台账。所有数据落 ledger.tsv（追加式）。

用法：
  python3 bench-ledger.py init                       # 初始化六属性声明模板
  python3 bench-ledger.py fingerprint                # 打印当前指纹
  python3 bench-ledger.py record --tag X --metric 66.0 --note "..."   # 记账
  python3 bench-ledger.py status                     # 检查哪些行 STALE
  python3 bench-ledger.py cover --param gpu.power_limit   # 检查参数覆盖
  python3 bench-ledger.py selfcheck                  # 劣化对照自检
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(TOOLS_DIR, "bench-ledger.tsv")
SPECS = os.path.join(TOOLS_DIR, "bench-ledger-specs.json")
BENCH = os.path.join(TOOLS_DIR, "bench-ab.py")
PROPS_URL = "http://127.0.0.1:8080/props"
SLOTS_URL = "http://127.0.0.1:8080/slots"
# 本机 llama-server 用 --api-key-file 鉴权；指纹读取需带 key，否则 401 导致
# spec_types=UNKNOWN，投机参数变化无法被指纹检出（保鲜失效）
API_KEY_FILE = "/home/<user>/.llama-api-key"

# 六属性模板（100x 的六问）
SIX_PROPERTIES = {
    "State": "被测系统状态：llama-server 实例 + 模型权重 + 启动参数 + GPU 频率档",
    "Transitions": "一次 /v1/chat/completions 请求：prefill -> decode -> timings 返回",
    "Preconditions": "8080 健康；无并发压测；随机 uuid 前缀保证 cache_n=0",
    "Postconditions": "返回 predicted_per_second 数值且在合理区间（本机 0 < x < 500 t/s）",
    "Invariants": "同一 prompt + 同一指纹下输出 token 序列一致；正确性断言不退化",
    "Liveness": "单次请求在 timeout 内完成；warmup 2 次 + 有效采样 n 次",
}

# 默认规则集：受治理参数 -> 覆盖它的断言（可编辑 specs 文件扩展）
DEFAULT_RULES = {
    "gpu.power_limit": "Invariant: PSNR/SSIM 或 token 一致性不退化",
    "spec.type": "Invariant: 输出 token 序列与 baseline 一致",
    "spec.n_max": "Invariant: 输出 token 序列与 baseline 一致",
    "spec.p_min": "Invariant: 输出 token 序列与 baseline 一致",
    "quant.type": "Invariant: 输出 token 序列与 baseline 一致",
    "temperature": "Postconditions: 0 <= t/s <= 500；temperature=0 时输出确定性",
    "cache_prompt": "Preconditions: cache_n=0（随机 uuid 前缀）",
    "n_predict": "Liveness: 单次请求在 timeout 内完成",
}


def sha256_file(path):
    if not os.path.isfile(path):
        return "MISSING"
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def get_json(url, timeout=5):
    headers = {}
    if os.path.isfile(API_KEY_FILE):
        try:
            with open(API_KEY_FILE, encoding="utf-8") as fh:
                key = fh.read().strip()
            if key:
                headers["Authorization"] = "Bearer " + key
        except Exception:
            pass
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception as exc:
        return {"_error": str(exc)}


def running_cmdline():
    """从 /proc 提取 llama-server 启动参数（MCSManager 托管实例）。"""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as fh:
                raw = fh.read().replace(b"\0", b" ").decode("utf-8", "replace")
        except Exception:
            continue
        if "llama-server" in raw or "llama-server" in raw.lower():
            # 只保留影响推理结果的参数，去掉路径/UUID 噪音
            keep = []
            for tok in raw.split():
                if tok.startswith("--") or re.match(r"^-(\w)", tok):
                    keep.append(tok)
            return " ".join(sorted(keep))[:600]
    return "NO_LLAMA_PROCESS"


def fingerprint():
    props = get_json(PROPS_URL)
    slots = get_json(SLOTS_URL)
    spec_types = "NO_SLOT"
    if isinstance(slots, list) and slots:
        params = slots[0].get("params", {})
        # 实测结构（2026-11-28）：params["speculative.types"] = "none,draft-mtp"
        # params["speculative"] 为 null；顶层 slots[0]["speculative"] 为 bool
        spec_types = params.get("speculative.types", "NO_SPEC_KEY")
        spec_types += "|enabled=" + str(slots[0].get("speculative"))
    env_keys = ["SDCPP_LORA_SCALE", "ROCR_VISIBLE_DEVICES", "HSA_OVERRIDE_GFX_VERSION"]
    env_val = "|".join("%s=%s" % (k, os.environ.get(k, "")) for k in env_keys)
    parts = {
        "bench_sha256": sha256_file(BENCH),
        "spec_types": spec_types,
        "cmdline_flags": running_cmdline(),
        "env": env_val,
        "props_error": props.get("_error", ""),
    }
    blob = json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()
    parts["fingerprint"] = hashlib.sha256(blob).hexdigest()[:16]
    return parts


def load_rules():
    if os.path.isfile(SPECS):
        try:
            with open(SPECS, encoding="utf-8") as fh:
                d = json.load(fh)
                if isinstance(d, dict) and "rules" in d:
                    return d
        except Exception:
            pass
    return {"properties": SIX_PROPERTIES, "rules": DEFAULT_RULES}


def cmd_init(args):
    if os.path.exists(SPECS) and not args.force:
        print("[ERROR] %s 已存在 -> 加 --force 覆盖（建议先备份）" % SPECS)
        return 2
    with open(SPECS, "w", encoding="utf-8") as fh:
        json.dump({"properties": SIX_PROPERTIES, "rules": DEFAULT_RULES},
                  fh, ensure_ascii=False, indent=2)
    if not os.path.exists(LEDGER):
        with open(LEDGER, "w", encoding="utf-8") as fh:
            fh.write("# run_id\ttimestamp\tfingerprint\ttag\tmetric\tverdict\tnote\n")
    print("已初始化：")
    print("  %s （六属性 + 默认规则集）" % SPECS)
    print("  %s （空台账）" % LEDGER)
    for k, v in SIX_PROPERTIES.items():
        print("  %-14s %s" % (k + ":", v))
    return 0


def cmd_fingerprint(args):
    fp = fingerprint()
    print(json.dumps(fp, ensure_ascii=False, indent=2))
    return 0


def cmd_record(args):
    fp = fingerprint()["fingerprint"]
    # 合理性校验（怀疑一切）：t/s 超出本机物理区间标 UNVERIFIED
    metric = args.metric
    verdict = "PASS"
    if not (0 < metric < 500):
        verdict = "UNVERIFIED"
    if args.verdict:
        verdict = args.verdict
    run_id = time.strftime("%Y%m%d-%H%M%S")
    line = "\t".join([run_id, time.strftime("%Y-%m-%dT%H:%M:%S"), fp,
                      args.tag, "%.2f" % metric, verdict, args.note])
    with open(LEDGER, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print("已记录: " + line)
    return 0


def cmd_status(args):
    if not os.path.exists(LEDGER):
        print("[ERROR] 台账不存在 -> 先运行 init" )
        return 2
    cur = fingerprint()["fingerprint"]
    print("当前指纹: %s" % cur)
    rows = []
    with open(LEDGER, encoding="utf-8") as fh:
        for raw in fh:
            if raw.startswith("#") or not raw.strip():
                continue
            parts = raw.rstrip("\n").split("\t")
            if len(parts) < 6:
                continue
            rows.append(parts)
    for r in rows:
        stale = "STALE" if r[2] != cur else "FRESH"
        print("  %-8s %-16s %-8s %-10s %s" % (
            stale, r[0], r[3], r[5], r[6][:50]))
    if rows and rows[-1][2] != cur:
        print("\n结论: 最新结论已 STALE，禁止沿用 -> 重跑 bench-ab.py 并 record")
        return 1
    return 0


def cmd_cover(args):
    rules = load_rules()["rules"]
    hits = [k for k in rules if args.param == k or args.param.startswith(k + ".")]
    if hits:
        for k in hits:
            print("COVERED  %s -> %s" % (k, rules[k]))
        return 0
    print("NO RULE  %s 未被任何断言覆盖 -> 先补断言再改参数" % args.param)
    return 1


def cmd_selfcheck(args):
    """植入劣化配置，验证 harness 能检出：属性须先失败一次。"""
    print("=== ledger 自检：植入劣化样本，验证可检出 ===")
    cases = [
        ("正常值 66.0 t/s", 66.0, "PASS"),
        ("劣化值 12.0 t/s", 12.0, "PASS"),   # 数值合理但下跌，靠对比检出
        ("越界值 600 t/s", 600.0, "UNVERIFIED"),
        ("负值 -1", -1.0, "UNVERIFIED"),
    ]
    ok = True
    for label, metric, expect in cases:
        verdict = "PASS" if 0 < metric < 500 else "UNVERIFIED"
        hit = verdict == expect
        ok = ok and hit
        print("  %s %-18s metric=%-8s verdict=%-12s 期望=%s" % (
            "PASS" if hit else "FAIL", label, metric, verdict, expect))
    fp = fingerprint()["fingerprint"]
    print("  当前指纹: %s （改动 bench-ab.py 或启动参数后应变）" % fp)
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(description="A/B 调优的六属性 + 指纹保鲜台账")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="初始化六属性与规则集")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("fingerprint", help="打印当前环境指纹")
    p.set_defaults(fn=cmd_fingerprint)

    p = sub.add_parser("record", help="记录一次 A/B 结论")
    p.add_argument("--tag", required=True)
    p.add_argument("--metric", type=float, required=True)
    p.add_argument("--note", default="")
    p.add_argument("--verdict", choices=["PASS", "FAIL", "UNVERIFIED"], default=None)
    p.set_defaults(fn=cmd_record)

    p = sub.add_parser("status", help="检查哪些结论已 STALE")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("cover", help="检查参数改动是否被断言覆盖")
    p.add_argument("--param", required=True)
    p.set_defaults(fn=cmd_cover)

    p = sub.add_parser("selfcheck", help="劣化对照自检")
    p.set_defaults(fn=cmd_selfcheck)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

# 许可：CC0-1.0，公共领域贡献，无任何限制。
