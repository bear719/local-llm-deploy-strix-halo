#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""单配置 decode 测速（中位数）。

草稿权重换档必须重启服务，所以不能在同一进程内 A/B 交错。本脚本只做「同一配置内
多次重复取中位」，靠外层手动的 A→B→A→B 顺序抵消热漂移。

判定门槛：中位数差 <2% 视为噪声（本机同配置抖动实测 1~2%）。
"""

import argparse
import json
import statistics
import sys
import time
import urllib.request

KEY_FILE = "/home/<user>/.llama-api-key"
PROMPT = ("解释 Transformer 的 KV cache 为什么能加速自回归解码，"
          "分别从 memory bandwidth、compute reuse、batch scheduling 三个角度说明。")


def key():
    try:
        return open(KEY_FILE).read().strip()
    except OSError:
        return None


def run(port, k, max_tokens, temp):
    body = {"model": "local",
            "messages": [{"role": "user", "content": PROMPT}],
            "max_tokens": max_tokens, "temperature": temp, "top_p": 1.0,
            "stream": False, "cache_prompt": False,
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {k}"} if k else {})},
        method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.loads(r.read())
    tm = d.get("timings", {})
    n_out = d.get("usage", {}).get("completion_tokens", 0)
    return {"tps": tm.get("predicted_per_second", 0.0),
            "dt": time.time() - t0, "n": n_out,
            "pp": tm.get("prompt_per_second", 0.0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--max-tokens", type=int, default=800)
    ap.add_argument("--temp", type=float, default=0.0)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    k = key()
    for _ in range(args.warmup):
        run(args.port, k, 64, args.temp)

    res = []
    for i in range(args.runs):
        r = run(args.port, k, args.max_tokens, args.temp)
        res.append(r)
        print(f"  run{i+1}: {r['tps']:.2f} t/s  ({r['n']} tok, pp {r['pp']:.0f})")

    tps = [r["tps"] for r in res]
    med = statistics.median(tps)
    print(f"[{args.label or 'run'}] 中位 decode = {med:.2f} t/s   "
          f"min {min(tps):.2f}  max {max(tps):.2f}  "
          f"离散 {100*(max(tps)-min(tps))/med:.1f}%")
    with open(f"/home/<user>/WorkBuddy/调试本地模型/reports/bench-{args.label or 'run'}.json", "w") as f:
        json.dump({"label": args.label, "median": med, "runs": res}, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
