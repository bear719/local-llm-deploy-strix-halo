#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""连续请求曲线：观察 MTP 是否从 0/0 渐进启用，以及启用后的净 decode 速度。

固定同一条 prompt/参数 连发 N 次，打印每轮的 draft 与 pps，
用于判断 MTP 是「渐进启用」「随机」还是「稳定启用」，并算启用前后速度差。
"""
import json
import urllib.request

URL = "http://127.0.0.1:10100/inference/v1/chat/completions"
MID = "local:qwen3.6-35b-a3b-uncensored-hauhaucs-aggressive-q5_k_m:018ab30c72c1"
PROMPT = ("请详细写一篇关于常见慢性病长期管理的综述，"
          "涵盖：1) 高血压与糖尿病的发病机制与危险因素；"
          "2) 心脑血管疾病的三级预防策略与随访要点；"
          "3) 慢性呼吸系统疾病的规范治疗与康复管理；"
          "4) 近期研究进展与指南推荐。要求专业、详尽、分点论述，不少于1000字。")
N = 12


def chat(prompt, max_tokens, effort="none"):
    body = {"model": MID, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "stream": False,
            "reasoning": {"effort": effort}}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


rows = []
print(f"{'轮':>3s} {'decode':>7s} {'n':>5s} {'cache_n':>8s} {'draft':>10s} {'接受率':>7s}")
for i in range(N):
    d = chat(PROMPT, 400)
    t = d.get("timings", {})
    dn, da = t.get("draft_n", 0), t.get("draft_n_accepted", 0)
    rate = f"{da / dn * 100:.0f}%" if dn else "—"
    row = {"round": i + 1, "pps": t.get("predicted_per_second", 0),
           "n": t.get("predicted_n", 0), "cache_n": t.get("cache_n", 0),
           "draft": f"{da}/{dn}"}
    rows.append(row)
    print(f"{i+1:3d} {row['pps']:7.2f} {row['n']:5d} {row['cache_n']:8d} "
          f"{row['draft']:>10s} {rate:>7s}", flush=True)

mtp = [r for r in rows if r["draft"] != "0/0"]
nomtp = [r for r in rows if r["draft"] == "0/0"]
print(f"\n有 MTP: {len(mtp)} 轮" + (f"，decode 均值 {sum(r['pps'] for r in mtp) / len(mtp):.2f}" if mtp else ""))
print(f"无 MTP: {len(nomtp)} 轮" + (f"，decode 均值 {sum(r['pps'] for r in nomtp) / len(nomtp):.2f}" if nomtp else ""))
