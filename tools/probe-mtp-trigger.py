#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""MTP 触发条件受控实验：分别变化 prompt 长度与 max_tokens，
观察 draft_n / draft_n_accepted 是否非零，定位 MTP 启用条件。
"""
import json
import urllib.request

URL = "http://127.0.0.1:10100/inference/v1/chat/completions"
MID = "local:qwen3.6-35b-a3b-uncensored-hauhaucs-aggressive-q5_k_m:018ab30c72c1"

SHORT = "请简述结肠镜检查的肠道准备要点。"
LONG = ("请详细写一篇关于常见慢性病长期管理的综述，"
        "涵盖：1) 高血压与糖尿病的发病机制与危险因素；"
        "2) 心脑血管疾病的三级预防策略与随访要点；"
        "3) 慢性呼吸系统疾病的规范治疗与康复管理；"
        "4) 近期研究进展与指南推荐。要求专业、详尽、分点论述，不少于1000字。")


def chat(prompt, max_tokens, effort="none", temperature=None):
    body = {"model": MID, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "stream": False}
    if effort:
        body["reasoning"] = {"effort": effort}
    if temperature is not None:
        body["temperature"] = temperature
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


cases = [
    ("短prompt / 300tok", SHORT, 300),
    ("短prompt / 400tok", SHORT, 400),
    ("长prompt / 300tok", LONG, 300),
    ("长prompt / 400tok", LONG, 400),
    ("长prompt / 1000tok", LONG, 1000),
    ("短prompt / effort=high", SHORT, 300),
]

print(f"{'条件':26s} {'decode':>8s} {'n':>5s} {'cache_n':>8s} {'draft':>10s}")
for name, p, mt in cases:
    effort = "high" if "effort=high" in name else "none"
    try:
        d = chat(p, mt, effort)
        t = d.get("timings", {})
        if "error" in d:
            print(f"{name:26s}  ERROR: {d['error']}")
            continue
        print(f"{name:26s} {t.get('predicted_per_second',0):8.2f} "
              f"{t.get('predicted_n',0):5d} {t.get('cache_n',0):8d} "
              f"{t.get('draft_n_accepted',0):4d}/{t.get('draft_n',0):<5d}")
    except Exception as e:
        print(f"{name:26s}  异常: {e}")
