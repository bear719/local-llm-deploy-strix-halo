#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""cache_n=0 条件下对比 MTP：每次请求加唯一前缀强制冷 prefill，
分别测「当前模型」的 draft 与 decode，用于验证「MTP 仅在冷请求启用」且净收益为负。

用法:
  python3 tools/bench-cold-mtp.py [--rounds 6]
"""
import argparse
import json
import statistics
import sys
import urllib.request

URL = "http://127.0.0.1:10100/inference/v1/chat/completions"
DEFAULT_MID = "local:qwen3.6-35b-a3b-uncensored-hauhaucs-aggressive-q5_k_m:018ab30c72c1"

BASE = ("请详细写一篇关于常见慢性病长期管理的综述，"
        "涵盖高血压与糖尿病的规范治疗、心脑血管疾病三级预防、慢性呼吸系统疾病康复管理、"
        "近期研究进展，要求专业详尽分点论述，不少于800字。")
TAG = "甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥"


def chat(prompt, mid, max_tokens=400, effort="none"):
    body = {"model": mid, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "stream": False,
            "reasoning": {"effort": effort}}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


ap = argparse.ArgumentParser()
ap.add_argument("--model", default=DEFAULT_MID)
ap.add_argument("--rounds", type=int, default=6)
args = ap.parse_args()

MID = args.model
rows = []
print(f"模型 {MID}")
print(f"{'轮':>3s} {'cache_n':>8s} {'decode':>7s} {'draft':>10s} {'接受率':>7s}")
for i in range(args.rounds):
    # 每轮前缀不同 → 前缀后内容不同 → 必然 cache_n=0
    prompt = f"[会话编号 {TAG[i % len(TAG)]}{i}，独立任务]\n{BASE}"
    d = chat(prompt, MID)
    t = d.get("timings", {})
    dn, da = t.get("draft_n", 0), t.get("draft_n_accepted", 0)
    row = {"round": i + 1, "cache_n": t.get("cache_n", 0),
           "pps": t.get("predicted_per_second", 0), "draft": f"{da}/{dn}"}
    rows.append(row)
    rate = f"{da / dn * 100:.0f}%" if dn else "—"
    print(f"{i+1:3d} {row['cache_n']:8d} {row['pps']:7.2f} {row['draft']:>10s} {rate:>7s}", flush=True)

mtp = [r["pps"] for r in rows if r["draft"] != "0/0"]
plain = [r["pps"] for r in rows if r["draft"] == "0/0"]
print()
if mtp:
    print(f"有 MTP {len(mtp)} 轮: 中位 {statistics.median(mtp):.2f}  "
          f"均值 {statistics.mean(mtp):.2f}")
if plain:
    print(f"无 MTP {len(plain)} 轮: 中位 {statistics.median(plain):.2f}  "
          f"均值 {statistics.mean(plain):.2f}")
json.dump(rows, open('/tmp/bench-cold.json', 'w'), ensure_ascii=False, indent=2)
