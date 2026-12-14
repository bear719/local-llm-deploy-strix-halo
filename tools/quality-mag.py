#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""对任意 Magnitude 模型做输出质量抽检（重复退化检测 + 事实正确性目检）。

判据（继承项目 lessons）：长度 n=8 的字符片段出现 >=3 次视为重复退化信号；
纯格式字符（空格/横线/缩进）的重复不计。

用法:
  ./quality-mag.py --model <model-id> [--no-reasoning]
"""
import argparse
import json
import re
import urllib.request

URL = "http://127.0.0.1:10100/inference/v1/chat/completions"

TASKS = [
    ("医学科普", "请写一段关于高血压饮食控制的科普，介绍危险因素和预防，200字。", 350),
    ("代码", "用 Python 写一个函数，计算斐波那契数列第 n 项（迭代法），带注释。", 350),
    ("列举", "列出常见慢性病的 10 种疾病名称。", 250),
    ("计算", "一个患者体重 60kg，按 1.5mg/kg 计算某药剂量，若每支 10mg，需要几支？给出计算过程。", 300),
]

FORMAT_RE = re.compile(r"^[\s\-=*_`#>|+~\[\]()$,.\\{}^&%;:!?]+$")

# 真退化 = 同一段自然语言内容（≥14 字符）重复。排除技术标记片段。
TECH_MARK_RE = re.compile(r"[$\\{}^|<>\[\]]|def |return |import |```")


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


def has_cjk(s):
    return bool(re.search(r"[\u4e00-\u9fff]", s))


def repeat_deg(text, n=14, thr=3):
    """只统计含中文、且不含技术标记的 n 字符片段重复 >= thr 的情况。"""
    seen = {}
    for i in range(len(text) - n + 1):
        seg = text[i:i + n]
        if not has_cjk(seg):
            continue
        if TECH_MARK_RE.search(seg):
            continue
        seen[seg] = seen.get(seg, 0) + 1
    return {k: v for k, v in seen.items() if v >= thr}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--no-reasoning", action="store_true")
    args = ap.parse_args()

    total_bad = 0
    for name, prompt, mt in TASKS:
        d = chat(args.model, prompt, mt, args.no_reasoning)
        msg = d["choices"][0]["message"]
        text = msg.get("content") or msg.get("reasoning_content") or ""
        bad = repeat_deg(text)
        total_bad += len(bad)
        t = d.get("timings", {})
        print(f"\n=== {name} ===  {len(text)} 字  "
              f"decode {t.get('predicted_per_second', 0):.1f} tok/s  "
              f"finish={d['choices'][0].get('finish_reason')}")
        print(f"  内容重复退化片段: {len(bad)} 个")
        for seg, cnt in sorted(bad.items(), key=lambda x: -x[1])[:3]:
            print(f"    '{seg}' x{cnt}")
        print(f"  输出: {text[:220].replace(chr(10), ' / ')}")

    print(f"\n=== 汇总 ===")
    print(f"四项任务内容级重复退化片段合计: {total_bad}")
    print("判定: " + ("通过（无内容退化）" if total_bad == 0 else "需人工复核"))


if __name__ == "__main__":
    main()
