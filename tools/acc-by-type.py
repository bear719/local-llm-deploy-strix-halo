#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
"""按任务类型测量 MTP 草稿接受率（逐类读 metrics 增量）。

用途：判断「接受率」在多大程度上由任务内容决定，而非由模型/参数决定。
"""
import json
import os
import urllib.request

URL = "http://127.0.0.1:8080"
KEY = open("/home/<user>/.llama-api-key", encoding="utf-8").read().strip()
AUTH = {"Authorization": "Bearer " + KEY}

CASES = [
    ("医学自由问答", "请分析这位患者的鉴别诊断思路：58岁男性，反复上腹痛3个月，进食后加重，体重下降5kg，胃镜示胃窦部2cm溃疡。"),
    ("代码生成", "用 Python 写一个函数，读取 CSV 并统计每列的空值比例，返回 dict。"),
    ("JSON 结构化", '输出 JSON：包含 name、age、symptoms 三个字段，患者张三，45岁，症状为反酸和烧心。只输出 JSON。'),
    ("列举模板", "列出消化科常见急症的英文缩写及中文全称，每行格式为：缩写 - 中文全称。"),
    ("自由创作", "写一段关于秋天的散文，要求语言优美，200字左右。"),
]


def metrics():
    req = urllib.request.Request(URL + "/metrics", headers=AUTH)
    txt = urllib.request.urlopen(req, timeout=10).read().decode()
    out = {}
    for key in ("spec_decode_num_draft_tokens_total",
                "spec_decode_num_accepted_tokens_total"):
        for line in txt.splitlines():
            if line.startswith(f"llamacpp:{key} "):
                out[key] = float(line.split()[-1])
    return (out.get("spec_decode_num_draft_tokens_total", 0.0),
            out.get("spec_decode_num_accepted_tokens_total", 0.0))


print(f"{'类型':<14} {'生成':>5} {'草稿':>5} {'接受':>5} {'接受率':>8} {'decode':>8}")
for name, prompt in CASES:
    b = metrics()
    body = {"messages": [{"role": "user", "content": prompt}],
            "max_tokens": 256, "temperature": 0.7}
    req = urllib.request.Request(URL + "/v1/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **AUTH})
    d = json.loads(urllib.request.urlopen(req, timeout=300).read())
    a = metrics()
    n_gen = d["timings"].get("predicted_n", 0)
    tg = d["timings"].get("predicted_per_second", 0.0)
    nd, na = a[0] - b[0], a[1] - b[1]
    rate = (na / nd * 100) if nd > 0 else float("nan")
    print(f"{name:<14} {n_gen:>5} {int(nd):>5} {int(na):>5} {rate:>7.1f}% {tg:>8.2f}")
