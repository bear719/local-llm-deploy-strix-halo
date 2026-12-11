#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""Magnitude Q6 档 decode 多轮测速（≥10 样本中位，实时落盘）。"""
import json
import time
import urllib.request
import statistics

URL = "http://127.0.0.1:10100/inference/v1/chat/completions"
MODEL = "local:qwen4-35b-a3b-q6_k:86818f73e301"


def chat(prompt, max_tokens):
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "reasoning": {"effort": "none"},
        "stream": False,
    }
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())


def main():
    # 预热 2 次（丢弃）
    for i in range(2):
        chat("预热", 16)
        print(f"预热 {i+1}/2 完成", flush=True)

    prompt = ("请详细写一篇关于消化科常见疾病诊疗进展的综述，"
              "涵盖：1) 常见疾病的诊断要点与鉴别；"
              "2) 内镜诊疗技术的基本操作原则；"
              "3) 治疗后的随访与管理策略；"
              "4) 近期研究进展与指南推荐。"
              "要求专业、详尽、分点论述，不少于1000字。")

    results = []
    for i in range(10):
        t0 = time.time()
        d = chat(prompt, 400)
        t = d.get("timings", {})
        pps = t.get("predicted_per_second", 0)
        n = t.get("predicted_n", 0)
        row = {
            "round": i + 1,
            "pps": pps,
            "n": n,
            "prompt_pps": t.get("prompt_per_second", 0),
            "draft_acc": f"{t.get('draft_n_accepted', 0)}/{t.get('draft_n', 0)}",
        }
        results.append(row)
        print(f"[{i+1}/10] pps={pps:.2f} n={n} draft_acc={row['draft_acc']}", flush=True)
        with open("/tmp/bench-q6-decode.json", "w") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)

    pps_list = [r["pps"] for r in results if r["pps"] > 0]
    print("\n=== Q6 decode 测速结果 ===")
    print(f"样本数: {len(pps_list)}")
    print(f"中位数: {statistics.median(pps_list):.2f} tok/s")
    print(f"均值:   {statistics.mean(pps_list):.2f} tok/s")
    print(f"最小/最大: {min(pps_list):.2f} / {max(pps_list):.2f}")
    print(f"各轮: {[round(r['pps'], 1) for r in results]}")


if __name__ == "__main__":
    main()
