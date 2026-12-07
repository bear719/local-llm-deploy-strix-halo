#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
"""通过 MCSManager 面板 HTTP API 改写应用实例配置（无需 root、无需重启 daemon）。

为什么用 API 而不是直接改文件：
  /opt/mcsmanager/daemon/data/InstanceConfig/*.json 属 root，lc 用户写不了；
  且 daemon 不热加载配置（源码无 fs.watch），改文件后面板看不到。
  走面板 API 会同时更新 daemon 内存与磁盘文件，即时生效，零副作用。

用法:
  python3 mcsm-api-update-instance.py --user <用户名> --password <密码> \
      --uuid <实例UUID> --nickname <新昵称> --command <新启动命令>
  # 只看不改: 加 --dry-run

关键实现细节（踩过的坑）:
  1. 所有请求必须带 header: X-Requested-With: XMLHttpRequest
     否则返回 {"status":403,"data":"无法找到请求头 x-requested-with: xmlhttprequest"}
  2. 必须带登录后的 session cookie + 把 /api/auth/login 返回的 token 拼在 query 上
  3. 路由前缀是 /api/instance/... 与 /api/service/...（不是 /api/remote_...）
  4. PUT /api/instance/instance_update 有 speedLimit(3)，别频繁重试
  5. body 必须是**完整**实例配置对象（服务端 ctx.request.body 整体当 config 用），
     所以先 GET 拉原 config，只改要改的字段再 PUT 回去
  6. 端点真实路径是 /api/protected_instance/instance_update（不是 /api/instance/...），
     方法 PUT。路径来源：grep /opt/mcsmanager/web/public/assets/*.js
  7. **nickname 在这个接口改不动**：`/api/protected_instance/instance_update` 是
     "低权限用户配置设置接口"，服务端会显式过滤 nickname（源码注释 "in order to
     prevent data injection"）。startCommand/stopCommand 生效，nickname 原样返回
     （2026-10-02 实测）。**改名要用管理员路由**：`PUT /api/instance/?daemonId=<远程
     服务UUID>&uuid=<实例UUID>`，body 为完整 config，转发 daemon `instance/update`，
     不过滤任何字段（web/app.js:197786）。已封装为 `tools/rename-instance.py`
     （2026-12-05 实测，amd 账号 permission=10 即 ADMIN）。
"""

import argparse
import http.cookiejar
import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:23333"
HDR = {"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"}
DAEMON_ID = "5adfdd22de1244d2ac352849d19380e2"  # localhost:24444，来源 web/data/RemoteServiceConfig


def make_opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def call(op, method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    r = urllib.request.Request(BASE + path, data=data, headers=HDR, method=method)
    try:
        resp = op.open(r, timeout=15)
        return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--uuid", required=True)
    ap.add_argument("--nickname", default=None)
    ap.add_argument("--command", default=None)
    ap.add_argument("--stop-command", default=None)
    ap.add_argument("--patch", default=None,
                    help='JSON 补丁，深度合并进 config，例如 '
                         '\'{"eventTask":{"autoStart":false,"autoRestart":false}}\'')
    ap.add_argument("--daemon-id", default=DAEMON_ID)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    op = make_opener()
    code, body = call(op, "POST", "/api/auth/login", {"username": a.user, "password": a.password})
    if code != 200:
        print(f"[ERROR] 登录失败 HTTP {code} -> {body[:200]}")
        return 1
    token = json.loads(body).get("data")
    print(f"[OK] 登录成功（token {str(token)[:8]}…）")

    code, body = call(op, "GET",
                      f"/api/service/remote_service_instances?daemonId={a.daemon_id}"
                      f"&page=1&page_size=100&token={token}")
    if code != 200:
        print(f"[ERROR] 拉取实例列表失败 HTTP {code} -> {body[:200]}")
        return 1
    instances = json.loads(body)["data"]["data"]
    target = next((i for i in instances if i.get("instanceUuid") == a.uuid), None)
    if target is None:
        print(f"[ERROR] 实例 {a.uuid} 不在 daemon {a.daemon_id} 上")
        print("       现有实例:", [i.get("instanceUuid") for i in instances])
        return 1

    cfg = dict(target["config"])
    print(f"[INFO] 找到实例: {cfg.get('nickname')}  status={target.get('status')}")
    print(f"       旧 startCommand: {cfg.get('startCommand','')[:100]}")

    if a.nickname is not None:
        cfg["nickname"] = a.nickname
    if a.command is not None:
        cfg["startCommand"] = a.command
    if a.stop_command is not None:
        cfg["stopCommand"] = a.stop_command

    # 深度合并补丁：用于改 eventTask.autoRestart 这类嵌套字段
    if a.patch:
        patch = json.loads(a.patch)

        def deep_merge(dst, src):
            for k, v in src.items():
                if isinstance(v, dict) and isinstance(dst.get(k), dict):
                    deep_merge(dst[k], v)
                else:
                    dst[k] = v
        deep_merge(cfg, patch)
        print(f"[INFO] 应用补丁: {a.patch}")

    cfg["lastDatetime"] = int(time.time() * 1000)

    print(f"[INFO] 新 startCommand: {cfg['startCommand']}")
    if a.dry_run:
        print("[DRY-RUN] 未提交")
        return 0

    # 真实路径是 /api/protected_instance/instance_update（从前端资源
    # public/assets/mount-*.js 里 grep 出来的，不是 /api/instance/...）
    code, body = call(op, "PUT",
                      f"/api/protected_instance/instance_update?uuid={a.uuid}"
                      f"&daemonId={a.daemon_id}&token={token}", cfg)
    print(f"[PUT] HTTP {code} -> {body[:300]}")
    if code != 200:
        return 1

    # 回读验证
    code, body = call(op, "GET",
                      f"/api/service/remote_service_instances?daemonId={a.daemon_id}"
                      f"&page=1&page_size=100&token={token}")
    instances = json.loads(body)["data"]["data"]
    tgt = next((i for i in instances if i.get("instanceUuid") == a.uuid), None)
    if tgt:
        print(f"[OK] 回读确认 nickname={tgt['config'].get('nickname')}")
        print(f"     startCommand={tgt['config'].get('startCommand')}")
    # 磁盘文件是否同步（只读校验，确认真的落盘了）
    try:
        disk = json.load(open(f"/opt/mcsmanager/daemon/data/InstanceConfig/{a.uuid}.json",
                              encoding="utf-8"))
        print(f"[OK] 磁盘文件已同步: {disk.get('nickname')} | {disk.get('startCommand')}")
    except Exception as e:
        print(f"[WARN] 无法读磁盘文件校验: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
