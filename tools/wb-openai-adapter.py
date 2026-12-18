#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WorkBuddy 官方 CLI 网关 (codebuddy --serve) → OpenAI 兼容适配器

用途：让 Alma 等只认 OpenAI /v1/chat/completions 的客户端，经本适配器调用
WorkBuddy 官方 CLI 的模型（默认限免模型 hy4flash-free），消耗的是当前
WorkBuddy 账号自身的免费/订阅额度。

链路：
  Alma 自定义服务商 (base_url=http://127.0.0.1:18796/v1)
    → 本适配器 (OpenAI Chat Completions)
    → codebuddy --serve (127.0.0.1:18795, 官方 HTTP API: POST /api/v1/jobs)
    → WorkBuddy 官方模型服务 (https://www.workbuddy.cn)

环境变量（均有默认值）：
  WB_GATEWAY_BASE    codebuddy --serve 地址，默认 http://127.0.0.1:18795
  WB_GATEWAY_ENV_FILE 含 CODEBUDDY_GATEWAY_PASSWORD 的 env 文件
  WB_ADAPTER_HOST/PORT 监听地址，默认 127.0.0.1:18796
  WB_JOB_CWD         每个 job 的工作目录，默认 /home/<user>/.wb-gateway
  WB_DEFAULT_MODEL   默认模型，默认 hy4flash-free
  WB_MAX_CONCURRENT  同时进行的 job 数上限，默认 3
  WB_JOB_TIMEOUT     单个 job 超时（秒），默认 3600
  WB_SSE_KEEPALIVE   流式等待期间发送 SSE keepalive 注释的间隔（秒），默认 10

仅监听本机回环；不校验客户端 API Key（Alma 里随便填即可）。
失败一律返回 OpenAI 风格 error JSON。

许可：CC0-1.0，公共领域贡献，无任何限制。
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GATEWAY = os.environ.get("WB_GATEWAY_BASE", "http://127.0.0.1:18795").rstrip("/")
ENV_FILE = os.environ.get("WB_GATEWAY_ENV_FILE", "/home/<user>/.wb-cli-gateway.env")
HOST = os.environ.get("WB_ADAPTER_HOST", "127.0.0.1")
PORT = int(os.environ.get("WB_ADAPTER_PORT", "18796"))
JOB_CWD = os.environ.get("WB_JOB_CWD", "/home/<user>/.wb-gateway")
DEFAULT_MODEL = os.environ.get("WB_DEFAULT_MODEL", "hy4flash-free")
MAX_CONCURRENT = int(os.environ.get("WB_MAX_CONCURRENT", "3"))
JOB_TIMEOUT = float(os.environ.get("WB_JOB_TIMEOUT", "3600"))
SSE_KEEPALIVE = float(os.environ.get("WB_SSE_KEEPALIVE", "10"))

# /v1/models 对外暴露的清单；未列出的模型名也允许透传给 CLI
EXPOSED_MODELS = [
    ("hy4flash-free", "WorkBuddy 官方限免模型（0 积分，限免至 2026-12-31）"),
    ("deepseek-v4.1-flash", "WorkBuddy 官方 DeepSeek-V4.1-Flash（1M 上下文，积分 x0.11，夜间 5 折）"),
]

_SEM = threading.BoundedSemaphore(MAX_CONCURRENT)


def log(msg):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    sys.stderr.flush()


def gateway_password():
    with open(ENV_FILE, encoding="utf-8") as f:
        for line in f:
            if line.startswith("CODEBUDDY_GATEWAY_PASSWORD="):
                return line.split("=", 1)[1].strip()
    raise RuntimeError("CODEBUDDY_GATEWAY_PASSWORD not found in " + ENV_FILE)


class GatewayError(Exception):
    pass


def gw_call(method, path, body=None, timeout=20):
    """调用 codebuddy --serve 的 REST API。返回 (status, dict)。"""
    headers = {
        "X-CodeBuddy-Request": "1",
        "Authorization": "Bearer " + gateway_password(),
    }
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(GATEWAY + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"error": raw[:500]}


def _text_of(content):
    """OpenAI message content 可能是字符串或 [{type:text,text:...}] 列表。"""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for p in content:
            if isinstance(p, dict):
                if p.get("type") == "text" and isinstance(p.get("text"), str):
                    parts.append(p["text"])
                elif isinstance(p.get("content"), str):
                    parts.append(p["content"])
        return "\n".join(parts)
    return str(content)


def build_prompt(messages):
    """把 OpenAI messages 拍平为一段给 CLI Agent 的提示词。"""
    sys_parts, turns = [], []
    for m in messages or []:
        role = (m.get("role") or "user").lower()
        text = _text_of(m.get("content")).strip()
        if not text:
            continue
        if role == "system":
            sys_parts.append(text)
        elif role == "assistant":
            turns.append("【助手】\n" + text)
        elif role == "tool":
            turns.append("【工具结果】\n" + text)
        else:
            turns.append("【用户】\n" + text)
    if not turns and sys_parts:
        # 只有 system 没有对话（极少见）：直接当问题
        return "【用户】\n" + "\n\n".join(sys_parts)
    out = []
    if sys_parts:
        out.append("【系统设定】\n" + "\n\n".join(sys_parts))
    out.append("以下是对话记录：\n" + "\n\n".join(turns))
    out.append(
        "请以助手身份直接回复最后一条【用户】消息。"
        "只输出回复正文，不要添加「【助手】」「回答：」等任何前缀或说明。"
    )
    return "\n\n".join(out)


def run_job(prompt, model):
    """提交一个 CLI job 并等待其完成，返回 assistant 文本。"""
    body = {
        "prompt": prompt,
        "cwd": JOB_CWD,
        "model": model,
        "permissionMode": os.environ.get("WB_JOB_PERMISSION_MODE", "bypassPermissions"),
        "agent": "minimal",
    }
    status, resp = gw_call("POST", "/api/v1/jobs", body)
    if status != 200 or "data" not in resp:
        raise GatewayError("jobs POST failed: HTTP %s %s" % (status, str(resp)[:300]))
    job_id = resp["data"].get("id")
    if not job_id:
        raise GatewayError("jobs POST no id: %s" % str(resp)[:200])

    deadline = time.time() + JOB_TIMEOUT
    try:
        while True:
            time.sleep(0.3)
            status, resp = gw_call("GET", "/api/v1/jobs/" + job_id)
            if status != 200 or "data" not in resp:
                raise GatewayError("jobs GET failed: HTTP %s %s" % (status, str(resp)[:300]))
            job = resp.get("data", {}).get("job", {})
            if job.get("settled"):
                state = job.get("state")
                result = (job.get("output") or {}).get("result")
                if state == "done" and isinstance(result, str):
                    return result
                raise GatewayError("job ended abnormally: state=%s detail=%s" % (state, str(job.get("detail"))[:300]))
            if time.time() > deadline:
                gw_call("POST", "/api/v1/jobs/%s/stop" % job_id)
                raise GatewayError("job timeout after %ss" % JOB_TIMEOUT)
    finally:
        # 删除 job 记录并回收对应 bg worker 进程
        try:
            gw_call("DELETE", "/api/v1/jobs/" + job_id, timeout=10)
        except Exception as e:
            log("delete job %s failed: %s" % (job_id, e))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "wb-openai-adapter/1.0"

    def log_message(self, fmt, *args):
        log("%s %s" % (self.address_string(), fmt % args))

    # ---------- helpers ----------
    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, code, message, etype="api_error"):
        self._send_json(code, {"error": {"message": message, "type": etype}})

    # ---------- routes ----------
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/health":
            return self._send_json(200, {"status": "ok", "gateway": GATEWAY})
        if path == "/v1/models":
            data = [
                {"id": mid, "object": "model", "created": 0, "owned_by": "workbuddy", "description": desc}
                for mid, desc in EXPOSED_MODELS
            ]
            return self._send_json(200, {"object": "list", "data": data})
        return self._error(404, "not found: " + path, "invalid_request_error")

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path != "/v1/chat/completions":
            return self._error(404, "not found: " + path, "invalid_request_error")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length > 0 else b""
            req = json.loads(raw.decode("utf-8"))
        except Exception as e:
            return self._error(400, "invalid JSON body: %s" % e, "invalid_request_error")

        messages = req.get("messages")
        if not isinstance(messages, list) or not messages:
            return self._error(400, "messages is required", "invalid_request_error")
        model = req.get("model") or DEFAULT_MODEL
        if not isinstance(model, str) or not model:
            model = DEFAULT_MODEL
        stream = bool(req.get("stream"))

        prompt = build_prompt(messages)
        cid = "chatcmpl-" + uuid.uuid4().hex[:24]
        created = int(time.time())

        acquired = _SEM.acquire(timeout=60)
        if not acquired:
            return self._error(503, "too many concurrent requests, retry later", "server_error")
        try:
            if not stream:
                try:
                    text = run_job(prompt, model)
                except GatewayError as e:
                    return self._error(502, str(e), "upstream_error")
                finally:
                    _SEM.release()
                resp = {
                    "id": cid,
                    "object": "chat.completion",
                    "created": created,
                    "model": model,
                    "choices": [{
                        "index": 0,
                        "message": {"role": "assistant", "content": text},
                        "finish_reason": "stop",
                    }],
                }
                return self._send_json(200, resp)

            # ---- 流式：先回 role 帧，拿到结果后一次性发正文，再停 ----
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            def emit(chunk_obj):
                self.wfile.write(("data: " + json.dumps(chunk_obj, ensure_ascii=False) + "\n\n").encode("utf-8"))
                self.wfile.flush()

            try:
                emit({
                    "id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}],
                })
                # 后台线程执行 job；等待期间定期发 SSE 注释 keepalive，避免 Alma 判定流静默超时
                result = {}
                def _worker():
                    try:
                        result["text"] = run_job(prompt, model)
                    except BaseException as exc:
                        result["error"] = exc
                th = threading.Thread(target=_worker, daemon=True)
                th.start()
                next_ka = time.time() + SSE_KEEPALIVE
                while th.is_alive():
                    th.join(timeout=0.5)
                    if th.is_alive() and time.time() >= next_ka:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        next_ka = time.time() + SSE_KEEPALIVE
                if "error" in result:
                    raise result["error"]
                text = result.get("text") or ""
                emit({
                    "id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
                    "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}],
                })
                emit({
                    "id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                })
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except GatewayError as e:
                log("stream error: %s" % e)
                try:
                    emit({"error": {"message": str(e), "type": "upstream_error"}})
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except Exception:
                    pass
            finally:
                _SEM.release()
            return
        except Exception as e:
            log("unexpected error: %r" % e)
            if not stream:
                try:
                    self._error(500, "internal error: %s" % e, "server_error")
                except Exception:
                    pass


def main():
    log("wb-openai-adapter listening on http://%s:%s -> gateway %s" % (HOST, PORT, GATEWAY))
    ThreadingHTTPServer.allow_reuse_address = True
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
