#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""Qwen4 nextn 头「有效深度」探针。

背景
----
Qwen4 的 MTP 只有 1 个 nextn 层（n_mtp_layers=1 → chain_heads=false），草稿链走
common/speculative.cpp 的 growing-KV 分支：第 i 步把 nextn 头自己产出的 h 和它预测的
token 一起喂回去，递归产生第 i+1 个草稿。链条深度完全靠自递归，没有任何额外训练。

所以「有效深度」= 递归几步后命中率塌到噪声。靠 16 次验证得出的 (1.000, 0.000…)
没有统计意义（0/16 的 95% 上界还有 17%）。本脚本用长生成把样本量推千步以上。

两个指标
--------
- acc per pos  ：accepted_i / 总验证步数（旧口径，深位置分母被高估）
- cond per pos ：accepted_i / verified_i（条件命中率，真实深度能力）
  verified_i = 第 i 个草稿真正被送进 target 验证的次数

用法
----
    python3 tools/exp-mtp-depth.py                     # 默认 5 任务 × 1500 token
    python3 tools/exp-mtp-depth.py --temp 0            # greedy 对照
    python3 tools/exp-mtp-depth.py --max-tokens 800    # 快速摸底

前置：服务已用 n-max=8 启动（`echo "--spec-draft-n-max 8" > /tmp/q4-spec` 后重启）。
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.request

LOG = "/tmp/qwen4-35b-a3b-server-0.log"
KEY_FILE = "/home/<user>/.llama-api-key"

# 故意覆盖不同熵：重复度越低，深度衰减越明显；重复度高的任务会人为抬高接受率。
TASKS = [
    ("代码-结构化", "用 Python 实现一个带 TTL 过期的 LRU 缓存，要求线程安全，"
                 "写完整代码并逐行解释关键设计取舍。"),
    ("自由叙述",   "详细讲一次你在陌生城市迷路的经历，包括当时的感受、"
                 "遇到的人、最后怎么找到路的。不要分段列点，写成连贯的叙述。"),
    ("数学推理",   "证明：对任意正实数 a,b,c，有 a/(b+c) + b/(c+a) + c/(a+b) >= 3/2。"
                 "给出完整推导过程，说明等号成立条件。"),
    ("技术说明-中英混", "解释 Transformer 的 KV cache 为什么能加速自回归解码，"
                    "分别从 memory bandwidth、compute reuse、batch scheduling 三个角度说明，"
                    "并指出它在长上下文下的两个主要开销。"),
    ("枚举低熵",   "列出 60 个中国地级市及其所属省份，格式为「城市 - 省份」，每行一个。"),
]


def read_key():
    try:
        with open(KEY_FILE) as f:
            return f.read().strip()
    except OSError:
        return None


def log_size():
    try:
        return os.path.getsize(LOG)
    except OSError:
        return 0


def read_log_from(offset):
    try:
        with open(LOG, "rb") as f:
            f.seek(offset)
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def chat(port, key, prompt, max_tokens, temp, top_p, seed=None):
    body = {
        "model": "local",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": temp,
        "top_p": top_p,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if seed is not None:
        body["seed"] = seed
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {key}"} if key else {})},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.loads(r.read())


RE_ACC  = re.compile(r"acc per pos = \(([^)]*)\)")
RE_COND = re.compile(r"cond per pos = \(([^)]*)\)\s+verified = \(([^)]*)\)")
RE_SUM  = re.compile(r"draft acceptance = ([\d.]+)\s+\(\s*(\d+) accepted / \s*(\d+) generated\),"
                     r" mean len =\s*([\d.]+)")


def parse_block(text):
    """从一段日志里抽出所有 (cond, verified, accepted_total, generated_total, mean_len)。"""
    out = []
    conds = RE_COND.findall(text)
    sums = RE_SUM.findall(text)
    n = min(len(conds), len(sums))
    for i in range(n):
        c_str, v_str = conds[i]
        try:
            cond = [None if t.strip() == "-" else float(t)
                    for t in re.split(r",\s*", c_str.strip())]
            ver = [int(t) for t in re.split(r",\s*", v_str.strip())]
        except ValueError:
            continue
        ratio, acc_tot, gen_tot, mean_len = sums[i]
        out.append({
            "cond": cond,
            "verified": ver,
            "acc_total": int(acc_tot),
            "gen_total": int(gen_tot),
            "mean_len": float(mean_len),
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--max-tokens", type=int, default=1500)
    ap.add_argument("--temp", type=float, default=0.6)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--repeat", type=int, default=1, help="每个任务重复几轮（不同 seed）")
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    key = read_key()
    depth = 8
    acc_by_pos = [0.0] * depth      # 加权后的 accepted（浮点累计）
    ver_by_pos = [0] * depth
    total_acc = 0
    total_gen = 0
    total_steps_acc = 0.0
    per_task = []

    t_all = time.time()
    for rnd in range(args.repeat):
        for name, prompt in TASKS:
            off = log_size()
            t0 = time.time()
            try:
                resp = chat(args.port, key, prompt, args.max_tokens,
                            args.temp, args.top_p,
                            seed=(1000 + rnd * 97 + len(name)) if args.temp > 0 else 0)
            except Exception as e:  # noqa: BLE001
                print(f"[ERROR] {name}: {e}", file=sys.stderr)
                continue
            dt = time.time() - t0
            usage = resp.get("usage", {})
            n_out = usage.get("completion_tokens", 0)
            tim = resp.get("timings", {})
            tps = tim.get("predicted_per_second", 0.0)

            time.sleep(0.5)  # 等日志刷盘
            blocks = parse_block(read_log_from(off))
            if not blocks:
                print(f"[WARN] {name}: 日志里没抓到 cond per pos（n-max 是否为 1？）",
                      file=sys.stderr)
                continue
            b = blocks[-1]

            for i in range(min(depth, len(b["cond"]))):
                v = b["verified"][i] if i < len(b["verified"]) else 0
                ver_by_pos[i] += v
                c = b["cond"][i]
                if c is not None:
                    acc_by_pos[i] += c * v
            total_acc += b["acc_total"]
            total_gen += b["gen_total"]
            total_steps_acc += b["mean_len"] - 1.0

            per_task.append({
                "name": name, "out": n_out, "tps": tps, "dt": dt,
                "cond": b["cond"], "verified": b["verified"], "mean_len": b["mean_len"],
            })
            cond_s = ", ".join(f"{c:.3f}" if c is not None else " - " for c in b["cond"])
            ver_s = ", ".join(str(v) for v in b["verified"])
            print(f"[{name}] {n_out} tok / {dt:.0f}s / {tps:.1f} t/s | "
                  f"mean_len={b['mean_len']:.2f} | cond=({cond_s}) | verified=({ver_s})")

    if not ver_by_pos[0]:
        print("[ERROR] 没有任何验证步，检查服务是否以 --spec-type draft-mtp 启动", file=sys.stderr)
        return 1

    print()
    print(f"== 汇总 {args.label or ''}（temp={args.temp}, n-max={depth}, "
          f"{len(per_task)} 次请求，总耗时 {time.time()-t_all:.0f}s）==")
    print()
    print("| 深度 | 条件命中率 | 累计命中率 | 被验证次数 | 接受次数 |")
    print("|---:|---:|---:|---:|---:|")
    cum = 1.0
    out_rows = []
    for i in range(depth):
        v = ver_by_pos[i]
        if v == 0:
            print(f"| {i+1} | — | — | 0 | 0 |")
            continue
        c = acc_by_pos[i] / v
        cum *= c
        out_rows.append({"depth": i + 1, "cond": c, "cum": cum, "verified": v,
                         "accepted": acc_by_pos[i]})
        print(f"| {i+1} | {c:.4f} | {cum:.4f} | {v} | {acc_by_pos[i]:.0f} |")
    print()
    if total_gen:
        print(f"总草稿接受率 = {total_acc}/{total_gen} = {total_acc/total_gen:.4f}；"
              f"平均接受长度 = {1.0 + total_steps_acc/len(per_task):.3f}")
    print()
    # 机读结果
    res_path = f"/home/<user>/WorkBuddy/调试本地模型/reports/mtp-depth-{args.label or 'run'}.json"
    with open(res_path, "w") as f:
        json.dump({"args": vars(args), "rows": out_rows,
                   "per_task": per_task,
                   "total_acc": total_acc, "total_gen": total_gen}, f,
                  ensure_ascii=False, indent=2)
    print(f"[saved] {res_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
