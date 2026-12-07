#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""经 MCSManager 面板重启 llama-server 实例（遵守「必须面板托管」铁律）。

为什么不能自己 kill + 裸跑：
  面板外的 llama-server 会被 gpu_arbiter 判为野进程 SIGKILL，且面板看不见。

为什么不能 stop 后立刻 start（2026-12-05 实测）：
  旧进程还在释放 Vulkan 设备时新进程分配显存会失败，Vulkan 直接段错误。
  必须轮询 pgrep 等进程真正消失（退净约 2 s，大模型可能更久）。

用法:
  ./q4-restart.py                 # 默认实例 start-qwen4-35b-a3b
  ./q4-restart.py --timeout 180   # 等 /health 的上限
  ./q4-restart.py --dry-run       # 只打印将执行的动作

退出码: 0 成功 | 1 失败（含进程未退净 / health 超时）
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
HEALTH = "http://127.0.0.1:8080/health"


def api_key():
    with open(USER_FILE, encoding="utf-8") as f:
        return json.load(f)["apiKey"]


def call(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=HDR, method=method)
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
            return True
        time.sleep(0.5)
    return False


def wait_healthy(limit=180):
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            with urllib.request.urlopen(HEALTH, timeout=3) as r:
                if json.loads(r.read()).get("status") == "ok":
                    return time.time() - t0
        except Exception:
            pass
        time.sleep(2)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uuid", default=DEFAULT_UUID)
    ap.add_argument("--timeout", type=int, default=180, help="等 /health 的上限秒数")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    key = api_key()
    print(f"[1/4] 当前 llama-server 进程数: {n_proc()}")
    if args.dry_run:
        print(f"[DRY-RUN] POST /api/protected_instance/stop?uuid={args.uuid}")
        print(f"[DRY-RUN] 轮询 pgrep 等退净 → POST .../open")
        return 0

    if n_proc() > 0:
        code, body = call("POST", f"/api/protected_instance/stop?uuid={args.uuid}"
                                 f"&remote_uuid={DAEMON_ID}&apikey={key}")
        print(f"[2/4] stop HTTP {code}")
        # 500 = 实例本就不在运行（上一次启动失败留下的状态），可直接继续启动
        if code != 200 and "未处于运行" not in body:
            print(f"[ERROR] stop 失败 -> {body[:200]}")
            return 1

        if not wait_gone(60):
            print("[ERROR] 进程 60 s 未退净 -> 检查面板日志，勿强行 start")
            return 1
        print("[3/4] 已退净，启动中…")
    else:
        print("[2/4] 无运行进程，跳过 stop")

    code, body = call("POST", f"/api/protected_instance/open?uuid={args.uuid}"
                             f"&remote_uuid={DAEMON_ID}&apikey={key}")
    print(f"[3/4] open HTTP {code}")
    if code != 200:
        print(f"[ERROR] open 失败 -> {body[:200]}")
        return 1

    dt = wait_healthy(args.timeout)
    if dt is None:
        print(f"[ERROR] {args.timeout} s 内 /health 未就绪 -> 看 /opt/mcsmanager/daemon/data/InstanceLog/{args.uuid}.log")
        return 1
    print(f"[4/4] /health ok，耗时 {dt:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
