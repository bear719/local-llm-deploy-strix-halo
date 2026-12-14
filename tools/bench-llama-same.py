#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""对现役 llama-server 用「与 Magnitude 完全相同的 prompt」测 decode（同段对照基线）。

用法: ./bench-llama-same.py [轮数] [端口]
"""
import json
import os
import statistics
import sys
import urllib.request

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10
PORT = sys.argv[2] if len(sys.argv) > 2 else "8080"
URL = f"http://127.0.0.1:{PORT}/v1/chat/completions"

KEY_PATH = os.environ.get("LLAMA_API_KEY_FILE", "/home/<user>/.llama-api-key")
HDR = {"Content-Type": "application/json"}
if os.path.exists(KEY_PATH):
    HDR["Authorization"] = "Bearer " + open(KEY_PATH).read().strip()

PROMPT = ("请详细写一篇关于常见慢性病长期管理的综述，"
          "涵盖：1) 高血压与糖尿病的发病机制与危险因素；"
          "2) 心脑血管疾病的三级预防策略与随访要点；"
          "3) 慢性呼吸系统疾病的规范治疗与康复管理；"
          "4) 近期研究进展与指南推荐。要求专业、详尽、分点论述，不少于1000字。")


def chat(maxtok):
    body = {
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": maxtok,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers=HDR, method="POST")
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


rows = []
for i in range(N):
    d = chat(400)
    t = d.get("timings", {})
    row = {
        "round": i + 1,
        "pps": t.get("predicted_per_second", 0),
        "n": t.get("predicted_n", 0),
        "prompt_pps": t.get("prompt_per_second", 0),
        "draft": f"{t.get('draft_n_accepted', 0)}/{t.get('draft_n', 0)}",
    }
    rows.append(row)
    print(f"[{i+1}/{N}] pps={row['pps']:.2f} n={row['n']} pp={row['prompt_pps']:.1f} draft={row['draft']}", flush=True)

out = "/home/<user>/WorkBuddy/调试本地模型/reports/data-llama-baseline.json"
json.dump(rows, open(out, "w"), ensure_ascii=False, indent=2)

v = [r["pps"] for r in rows if r["pps"] > 0]
print(f"\n样本 {len(v)} 中位 {statistics.median(v):.2f} 均值 {statistics.mean(v):.2f} 范围 {min(v):.2f}~{max(v):.2f}")
