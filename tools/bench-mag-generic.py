#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""Magnitude 任意模型 decode 多轮测速（≥10 样本中位，实时落盘）。

与 bench-q6-decode.py 的区别：模型 ID 与是否关 reasoning 均可传参，
便于对「自量化/第三方 GGUF」做审核。

用法:
  ./bench-mag-generic.py --model <model-id> [--no-reasoning] [--rounds 10]
"""
import argparse
import json
import statistics
import time
import urllib.request

URL = "http://127.0.0.1:10100/inference/v1/chat/completions"


def chat(model, prompt, max_tokens, no_reasoning):
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "stream": False,
    }
    if no_reasoning:
        body["reasoning"] = {"effort": "none"}
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--no-reasoning", action="store_true")
    ap.add_argument("--out", default="/tmp/bench-mag-generic.json")
    args = ap.parse_args()

    for i in range(2):
        chat(args.model, "预热", 16, args.no_reasoning)
        print(f"预热 {i+1}/2", flush=True)

    prompt = ("请详细写一篇关于常见慢性病长期管理的综述，"
              "涵盖：1) 高血压与糖尿病的发病机制与危险因素；"
              "2) 心脑血管疾病的三级预防策略与随访要点；"
              "3) 慢性呼吸系统疾病的规范治疗与康复管理；"
              "4) 近期研究进展与指南推荐。要求专业、详尽、分点论述，不少于1000字。")

    rows = []
    for i in range(args.rounds):
        d = chat(args.model, prompt, 400, args.no_reasoning)
        t = d.get("timings", {})
        row = {
            "round": i + 1,
            "pps": t.get("predicted_per_second", 0),
            "n": t.get("predicted_n", 0),
            "prompt_pps": t.get("prompt_per_second", 0),
            "draft": f"{t.get('draft_n_accepted', 0)}/{t.get('draft_n', 0)}",
        }
        rows.append(row)
        print(f"[{i+1}/{args.rounds}] pps={row['pps']:.2f} n={row['n']} "
              f"draft={row['draft']}", flush=True)
        with open(args.out, "w") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)

    vals = [r["pps"] for r in rows if r["pps"] > 0]
    print("\n=== 结果 ===")
    print(f"样本 {len(vals)}  中位 {statistics.median(vals):.2f}  "
          f"均值 {statistics.mean(vals):.2f}  "
          f"范围 {min(vals):.2f}~{max(vals):.2f} tok/s")
    print(f"各轮 {[round(v, 1) for v in vals]}")


if __name__ == "__main__":
    main()
