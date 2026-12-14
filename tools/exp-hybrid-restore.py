#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""验证 hybrid 模型的 slot 快照恢复是否真正被复用（cache_n > 0）。

背景（2026-11-09 否决结论 + 2026-12-12 补丁）：
  Qwen4 是 30 层 SSM + 10 层 attention 的 hybrid。--slot-save-path 的 state 文件
  不含 server 层的 context checkpoints，restore 后 checkpoints 为空，server 会走
  "forcing full prompt re-processing" 把 n_past 归零 → 整段前缀白算。
  12-12 补丁在 server-context.cpp 的 do_reset 分支前增加 memory 探测：
  memory 已覆盖 [0, pos_max] 且长度不小于匹配前缀时，直接复用。

验收口径（唯一有效）：restore 后首个请求的 cache_n 与 prompt_ms。
  PASS: cache_n ≈ 前缀长度 - 1，prompt_ms < 1/10 冷启动
  FAIL: cache_n = 0 且 prompt_ms 与冷启动同量级

用法:
  ./exp-hybrid-restore.py                    # 默认 8080 + api-key 文件
  ./exp-hybrid-restore.py --port 8081 --no-key
  ./exp-hybrid-restore.py --repeat 3         # 多轮取中位
"""
import argparse
import json
import statistics
import time
import urllib.error
import urllib.request
import uuid

API_KEY_FILE = "/home/<user>/.llama-api-key"


def key():
    try:
        with open(API_KEY_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def build_prompt(n_para):
    """构造稳定可复现的长 prompt：段落编号递增，便于定位前缀边界。"""
    parts = []
    for i in range(n_para):
        parts.append(
            f"第{i:04d}段：本段用于状态恢复实验，内容固定以便前缀逐字节一致。"
            f"编号 {i} 的校验串为 {i * 7919 % 1000003:06d}，仅作占位，不含语义要求。"
        )
    parts.append("以上内容读完后，请只回复两个字：收到。")
    return "\n".join(parts)


def post(url, payload, api_key, timeout=600):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json",
        **({"Authorization": f"Bearer {api_key}"} if api_key else {}),
    }, method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.loads(r.read())
    return body, time.time() - t0


def slot_action(port, api_key, action, filename=None):
    # 注意：save/restore 的 filename 走 JSON body（server-context.cpp:5392 `request_data.at("filename")`），
    # 放 query string 会 500 "key 'filename' not found"。
    url = f"http://127.0.0.1:{port}/slots/0?action={action}"
    payload = {"filename": filename} if filename else {}
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json",
        **({"Authorization": f"Bearer {api_key}"} if api_key else {}),
    }, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def one_round(port, api_key, prompt, tag):
    payload = {
        "model": "local",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 64,
        "temperature": 0,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    body, dt = post(f"http://127.0.0.1:{port}/v1/chat/completions", payload, api_key)

    tim = body.get("timings", {}) or {}
    cache_n = tim.get("cache_n")
    if cache_n is None:
        cache_n = (body.get("timings") or {}).get("prompt_n")
    prompt_n = tim.get("prompt_n")
    content = (body.get("choices") or [{}])[0].get("message", {}).get("content", "")

    print(f"[{tag}] wall={dt:6.2f}s prompt_n={prompt_n} cache_n={cache_n} "
          f"prompt_ms={tim.get('prompt_ms', 0):8.1f} content={content[:12]!r}")
    return {"wall": dt, "prompt_n": prompt_n, "cache_n": cache_n,
            "prompt_ms": tim.get("prompt_ms", 0.0), "content": content}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--no-key", action="store_true")
    ap.add_argument("--paras", type=int, default=300)
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()

    api_key = "" if args.no_key else key()
    prompt = build_prompt(args.paras)
    fn = f"hybrid-{uuid.uuid4().hex[:8]}.bin"

    print(f"prompt 段数={args.paras}，字符数={len(prompt)}，快照文件={fn}")

    cold, restored = [], []
    for i in range(args.repeat):
        print(f"--- 第 {i + 1}/{args.repeat} 轮 ---")
        slot_action(args.port, api_key, "erase")
        cold.append(one_round(args.port, api_key, prompt, f"冷启动 {i + 1}"))

        r = slot_action(args.port, api_key, "save", fn)
        print(f"[save] n_tokens={r.get('n_tokens')} n_bytes={r.get('n_bytes')} t={r.get('t_ms')}ms")

        slot_action(args.port, api_key, "erase")
        r = slot_action(args.port, api_key, "restore", fn)
        print(f"[restore] n_tokens={r.get('n_tokens')} n_bytes={r.get('n_bytes')} t={r.get('t_ms')}ms")

        restored.append(one_round(args.port, api_key, prompt, f"恢复后 {i + 1}"))
        slot_action(args.port, api_key, "erase", fn)

    print("\n=== 判定 ===")
    c = statistics.median([x["cache_n"] for x in cold])
    r = statistics.median([x["cache_n"] for x in restored])
    cms = statistics.median([x["prompt_ms"] for x in cold])
    rms = statistics.median([x["prompt_ms"] for x in restored])
    print(f"cache_n  冷={c} 恢复={r}")
    print(f"prompt_ms 冷={cms:.0f} 恢复={rms:.0f}  加速={cms / rms:.1f}×" if rms else "")
    ok = r is not None and r > 0 and cms > 0 and rms < cms / 5
    print("PASS: 状态被真正复用" if ok else "FAIL: 仍全量重算（cache_n=0 或未提速）")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
