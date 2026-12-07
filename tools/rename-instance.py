#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
"""改 MCSManager 实例昵称（走 ADMIN 路由，绕过 user 级过滤）。

用户级接口 /api/protected_instance/instance_update 会显式过滤 nickname
（源码注释 "in order to prevent data injection"）。
管理员接口是 PUT /api/instance/?daemonId=..&uuid=..，转发 daemon "instance/update"，
不过滤任何字段（web/app.js:197786）。

用法: python3 rename-instance.py <uuid> <新昵称> [--dry-run]
"""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:23333"
HDR = {"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"}
USER_FILE = "/opt/mcsmanager/web/data/User/e74e1f19b2694191a92513ec6ce11cd6.json"
DAEMON_ID = "5adfdd22de1244d2ac352849d19380e2"  # localhost:24444


def api_key():
    with open(USER_FILE, encoding="utf-8") as f:
        return json.load(f)["apiKey"]


def call(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=HDR, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def main():
    uuid = sys.argv[1]
    new_name = sys.argv[2]
    dry = "--dry-run" in sys.argv
    key = api_key()

    code, body = call("GET", f"/api/service/remote_service_instances"
                             f"?daemonId={DAEMON_ID}&page=1&page_size=100&apikey={key}")
    if code != 200:
        raise SystemExit(f"[ERROR] 拉取实例列表 HTTP {code} -> {body[:200]}")
    items = json.loads(body)["data"]["data"]

    hit = next((it for it in items if it["instanceUuid"] == uuid), None)
    if not hit:
        raise SystemExit(f"[ERROR] 找不到实例 {uuid}")

    cfg = hit["config"]
    daemon_id = hit.get("daemonId") or hit.get("daemon_id") or DAEMON_ID
    old = cfg.get("nickname")
    print(f"当前昵称: {old}")
    print(f"目标昵称: {new_name}")
    print(f"daemonId: {daemon_id}")

    if dry:
        print("[DRY-RUN] 未提交")
        return 0

    cfg["nickname"] = new_name
    code, body = call("PUT", f"/api/instance/?daemonId={daemon_id}&uuid={uuid}&apikey={key}", cfg)
    print(f"[PUT] HTTP {code} -> {body[:300]}")
    if code != 200:
        return 1

    code, body = call("GET", f"/api/service/remote_service_instances"
                             f"?daemonId={DAEMON_ID}&page=1&page_size=100&apikey={key}")
    items = json.loads(body)["data"]["data"]
    hit = next((it for it in items if it["instanceUuid"] == uuid), None)
    now = hit["config"].get("nickname") if hit else None
    print(f"[验证] 面板昵称 = {now}")
    return 0 if now == new_name else 1


if __name__ == "__main__":
    raise SystemExit(main())
