#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
"""并发压测：验证 -np N 下多路并行的实际吞吐与单条延迟。

用法: python3 bench-concurrent.py [并发数] [每轮请求数] [端口]

与 bench-server.py 的区别：那个串行跑，只能测单条延迟；本工具同时发起
K 个请求，测「K 路并发时每条的实际速度」与「总吞吐」。
判据：
  - 单条 tg 下降幅度 = 并发代价
  - 总吞吐 (K × 单条 tg) 提升幅度 = 并发的真实收益
  - -np 1 时 K>1 会串行排队，wall 时间约为单条的 K 倍
"""
import json
import os
import statistics
import sys
import threading
import time
import urllib.request

K = int(sys.argv[1]) if len(sys.argv) > 1 else 2
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 2
PORT = sys.argv[3] if len(sys.argv) > 3 else "8080"
URL = f"http://127.0.0.1:{PORT}"

PROMPTS = [
    "写一段关于胃镜检查前肠道准备的说明，200字左右。",
    "解释什么是肝硬化门脉高压，并说明其常见并发症。",
    "列出消化科常见的五种急症及其处理原则。",
    "说明幽门螺杆菌根除治疗的四联方案及各药作用。",
    "描述急性胰腺炎的诊断标准与严重程度分级。",
]


def load_key():
    p = os.environ.get("LLAMA_API_KEY_FILE", "/home/<user>/.llama-api-key")
    try:
        return open(p, encoding="utf-8").read().strip()
    except OSError:
        return ""


AUTH = {"Authorization": "Bearer " + load_key()} if load_key() else {}


def one(i, out, err):
    payload = {
        "model": "Qwen4-35B-A3B-abliterated-P1Q5dense",
        "messages": [{"role": "user", "content": PROMPTS[i % len(PROMPTS)]}],
        "max_tokens": 256,
        "temperature": 0.3,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        URL + "/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **AUTH},
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=1800) as r:
            d = json.loads(r.read())
        t = d.get("timings", {})
        out[i] = {
            "wall": time.time() - t0,
            "pp": t.get("prompt_per_second", 0),
            "tg": t.get("predicted_per_second", 0),
            "gen": t.get("predicted_n", 0),
        }
    except Exception as e:
        err[i] = f"{type(e).__name__}: {e}"


def main():
    print(f"端口 {PORT}｜并发 {K} 路 × {ROUNDS} 轮｜每请求 max_tokens=256\n")
    all_tg, all_wall, all_tot = [], [], []
    for r in range(ROUNDS):
        out, err = {}, {}
        ths = [threading.Thread(target=one, args=(i, out, err)) for i in range(K)]
        t0 = time.time()
        for th in ths:
            th.start()
        for th in ths:
            th.join()
        wall = time.time() - t0
        if err:
            print(f"  轮{r+1} 失败: {err}")
            continue
        tgs = [out[i]["tg"] for i in range(K)]
        gens = sum(out[i]["gen"] for i in range(K))
        tot = gens / wall
        all_tg += tgs
        all_wall.append(wall)
        all_tot.append(tot)
        detail = "  ".join(f"#{i+1} tg={out[i]['tg']:.1f}" for i in range(K))
        print(f"  轮{r+1}: {detail}  总吞吐={tot:.1f} t/s  wall={wall:.1f}s")

    if all_tg:
        print(f"\n--- {K} 路并发中位数 ---")
        print(f"  单条 decode : {statistics.median(all_tg):.2f} t/s")
        print(f"  总吞吐      : {statistics.median(all_tot):.2f} t/s")
        print(f"  wall        : {statistics.median(all_wall):.1f} s")


if __name__ == "__main__":
    main()
