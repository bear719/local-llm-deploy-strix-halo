#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""Magnitude Q6 档 decode 测速脚本。

测 OpenAI 兼容端点的 token 生成速度（decode t/s）。
铁律（继承项目 lessons）：
  - 预热 2 次丢弃（冷启动缓存影响）
  - 短 prompt 的 prefill 是伪指标，decode 用足够长的输出
  - 每题实时落盘

用法:
  ./bench-magnitude.py [--url URL] [--model ID] [--n-tokens 512]
"""
import argparse
import json
import time
import urllib.request

DEFAULT_URL = "http://127.0.0.1:10100/inference/v1/chat/completions"
DEFAULT_MODEL = "local:qwen4-35b-a3b-q6_k:86818f73e301"


def chat(url, model, prompt, max_tokens, stream=True):
    """发请求，返回 (总耗时, 生成token数, prefill耗时, decode耗时)。"""
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "stream": stream,
    }
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.time()
    first_token_at = None
    last_token_at = None
    n_tokens = 0
    text_parts = []

    with urllib.request.urlopen(req, timeout=600) as r:
        if stream:
            for line in r:
                line = line.decode().strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    obj = json.loads(payload)
                except Exception:
                    continue
                choices = obj.get("choices", [])
                if not choices:
                    continue
                delta = choices[0].get("delta", {})
                content = delta.get("content")
                if content:
                    if first_token_at is None:
                        first_token_at = time.time()
                    n_tokens += 1
                    last_token_at = time.time()
                    text_parts.append(content)
                # 结束
                if choices[0].get("finish_reason"):
                    break
        else:
            data = json.loads(r.read())
            content = data["choices"][0]["message"]["content"]
            n_tokens = len(content)
            first_token_at = t0
            last_token_at = time.time()
            text_parts.append(content)

    total = time.time() - t0
    prefill = (first_token_at - t0) if first_token_at else total
    decode = (last_token_at - first_token_at) if first_token_at else 0
    return {
        "total_s": total,
        "prefill_s": prefill,
        "decode_s": decode,
        "n_tokens": n_tokens,
        "decode_tps": (n_tokens / decode) if decode > 0 and n_tokens > 1 else 0,
        "text": "".join(text_parts),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--n-tokens", type=int, default=512)
    ap.add_argument("--warmup", type=int, default=2)
    args = ap.parse_args()

    prompt = ("请用中文写一篇关于消化科胃食管反流病（GERD）诊疗的科普短文，"
              "涵盖病因、典型症状、诊断方法、治疗原则和生活方式调整，"
              "条理清晰，分段落，尽量详尽，不少于 800 字。")

    # 预热
    for i in range(args.warmup):
        r = chat(args.url, args.model, "预热请求，请简单回复'ok'两个字。",
                 max_tokens=16, stream=True)
        print(f"[预热 {i+1}/{args.warmup}] {r['n_tokens']} tok, {r['total_s']:.1f}s",
              flush=True)

    # 正式测速
    print(f"\n[正式] 请求 {args.n_tokens} token 输出...", flush=True)
    r = chat(args.url, args.model, prompt, max_tokens=args.n_tokens, stream=True)

    print("\n=== 结果 ===")
    print(f"生成 token 数: {r['n_tokens']}")
    print(f"总耗时:        {r['total_s']:.2f} s")
    print(f"prefill 耗时:  {r['prefill_s']:.2f} s")
    print(f"decode 耗时:   {r['decode_s']:.2f} s")
    print(f"decode 速度:   {r['decode_tps']:.2f} tok/s")
    print(f"\n--- 输出前 300 字 ---")
    print(r['text'][:300])

    # 落盘
    with open("/home/<user>/models/magnitude-qwen4-35b-a3b-UD-Q6_K_XL/bench-result.json",
              "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in r.items() if k != 'text'},
                  f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("\n[已落盘] bench-result.json")


if __name__ == "__main__":
    main()
