#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
"""测量采样参数对 MTP 接受率的影响。

固定两类 prompt（高可预测 / 低可预测），各扫 4 组采样配置。
每组 = 同一 prompt 重复 2 次取均值，降低单次抖动。
"""
import json
import urllib.request

URL = "http://127.0.0.1:8080"
KEY = open("/home/<user>/.llama-api-key", encoding="utf-8").read().strip()
AUTH = {"Authorization": "Bearer " + KEY}

PROMPTS = {
    "医学问答": "请分析这位患者的鉴别诊断思路：58岁男性，反复上腹痛3个月，进食后加重，体重下降5kg，胃镜示胃窦部2cm溃疡。",
    "自由创作": "写一段关于秋天的散文，要求语言优美，200字左右。",
}

CONFIGS = [
    ("temp=0.7（基线）", {"temperature": 0.7}),
    ("temp=0.0（greedy）", {"temperature": 0.0}),
    ("temp=0.7 top_p=0.9", {"temperature": 0.7, "top_p": 0.9}),
    ("temp=0.7 top_k=20", {"temperature": 0.7, "top_k": 20}),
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


def run(prompt, cfg):
    b = metrics()
    body = {"messages": [{"role": "user", "content": prompt}],
            "max_tokens": 256, **cfg}
    req = urllib.request.Request(URL + "/v1/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **AUTH})
    d = json.loads(urllib.request.urlopen(req, timeout=300).read())
    a = metrics()
    nd, na = a[0] - b[0], a[1] - b[1]
    return (na / nd * 100 if nd > 0 else 0.0), d["timings"].get("predicted_per_second", 0.0)


for pname, prompt in PROMPTS.items():
    print(f"\n=== {pname} ===")
    print(f"{'配置':<22} {'接受率':>8} {'decode':>8}")
    for cname, cfg in CONFIGS:
        rates, tgs = [], []
        for _ in range(2):
            r, t = run(prompt, cfg)
            rates.append(r); tgs.append(t)
        print(f"{cname:<22} {sum(rates)/2:>7.1f}% {sum(tgs)/2:>8.2f}")
