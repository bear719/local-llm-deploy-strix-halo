#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""经 MCSManager 面板「只停不启」llama-server 实例（遵守面板托管铁律）。

用途：为 Magnitude Q6 档实测腾出 carve-out 显存，需先停现役实例。
与 q4-restart.py 的区别：本脚本只 stop + 等退净，不 open、不等 /health。

用法:
  ./q4-stop-only.py                # 停默认实例 start-qwen4-35b-a3b
  ./q4-stop-only.py --uuid <uuid>  # 停指定实例

退出码: 0 成功（含原本就没运行）| 1 失败
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:23333"
HDR = {"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"}
USER_FILE = "/opt/mcsmanager/web/data/User/e74e1f19b2694191a92513ec6ce11cd6.json"
DAEMON_ID = "5adfdd22de1244d2ac352849d19380e2"
DEFAULT_UUID = "9770784bb1f940ada5c5890fd003efb3"   # start-qwen4-35b-a3b


def api_key():
    with open(USER_FILE, encoding="utf-8") as f:
        return json.load(f)["apiKey"]


def call(method, path):
    req = urllib.request.Request(BASE + path, headers=HDR, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def n_proc():
    out = subprocess.run(["pgrep", "-x", "llama-server"], capture_output=True, text=True)
    return len(out.stdout.split())


def wait_gone(limit=60):
    t0 = time.time()
    while time.time() - t0 < limit:
        if n_proc() == 0:
            return True, time.time() - t0
        time.sleep(0.5)
    return False, limit


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uuid", default=DEFAULT_UUID)
    args = ap.parse_args()

    key = api_key()
    print(f"[1/2] 当前 llama-server 进程数: {n_proc()}")
    if n_proc() == 0:
        print("[2/2] 无运行进程，跳过 stop")
        return 0

    code, body = call("POST", f"/api/protected_instance/stop?uuid={args.uuid}"
                              f"&remote_uuid={DAEMON_ID}&apikey={key}")
    print(f"[2/2] stop HTTP {code}")
    if code != 200 and "未处于运行" not in body:
        print(f"[ERROR] stop 失败 -> {body[:200]}")
        return 1

    ok, dt = wait_gone(60)
    if not ok:
        print("[ERROR] 进程 60 s 未退净 -> 检查面板日志，勿强行 start")
        return 1
    print(f"[完成] 已退净，耗时 {dt:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
