#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
"""长上下文（>64K token）智力与速度测试。

与 bench-longctx.py 互补：那个只测速度，本工具测「长材料下还能不能答对」。
用法: python3 tools/intel-longctx.py [填充token]

三档材料长度 × 三类任务（检索 / 汇总 / 计数），每档独立计时。
"""
import json
import statistics
import sys
import time
import urllib.request

PORT = "8080"          # 默认直连，绕开 docproxy 的 600 s 硬超时（见 --port）
URL = f"http://127.0.0.1:{PORT}/v1/chat/completions"
APIKEY = "/home/<user>/.llama-api-key"

BASE = ("患者男性，58岁，因反复上腹隐痛三月余入院。胃镜检查示胃窦部黏膜充血水肿，"
        "可见一处约1.5cm浅表溃疡，底覆白苔，周边黏膜呈堤状隆起。"
        "活检病理提示慢性炎性改变，幽门螺杆菌尿素酶试验阳性。"
        "既往有高血压病史十年，长期服用氨氯地平控制血压。\n")


def ask(prompt, max_tokens=300):
    body = json.dumps({
        "model": "Qwen4-35B-A3B-abliterated-P1Q5dense",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens, "temperature": 0.2, "stream": False,
    }).encode()
    hdr = {"Content-Type": "application/json"}
    # 8080 需要 api-key；18090 代理免鉴权
    if "8080" in URL:
        try:
            hdr["Authorization"] = "Bearer " + open(APIKEY).read().strip()
        except OSError:
            pass
    t0 = time.time()
    d = json.load(urllib.request.urlopen(urllib.request.Request(
        URL, data=body, headers=hdr), timeout=1800))
    el = time.time() - t0
    t = d.get("timings", {})
    return (d["choices"][0]["message"].get("content") or ""), el, t


def build(fill_tokens):
    """返回 (材料, 各档任务列表)"""
    reps = max(1, fill_tokens // 70)
    doc = BASE * reps
    # 埋点：三份不同档案编号，分布在材料首/中/尾
    n = len(doc)
    tags = [("ALPHA-1147-QRS", 0), ("BRAVO-5820-WXT", n // 2), ("CHARLIE-9034-ZVB", n - 400)]
    parts, prev = [], 0
    for tag, pos in tags:
        parts.append(doc[prev:pos])
        parts.append(f"\n[档案编号 {tag}]\n")
        prev = pos
    parts.append(doc[prev:])
    material = "".join(parts)

    tasks = [
        ("检索-尾部", "材料最后一条档案编号是什么？只给编号。", "CHARLIE-9034-ZVB"),
        ("检索-中部", "材料正中间那条档案编号是什么？只给编号。", "BRAVO-5820-WXT"),
        ("计数", "这份材料里一共出现了几条不同的档案编号（形如 XXXX-####-YYY）？只给一个数字。", "3"),
    ]
    return material, tasks


def main():
    global PORT, URL
    # --port 18090 走代理（600 s 非流式超时，140K 会撞墙）；默认 8080 直连
    if "--port" in sys.argv:
        PORT = sys.argv[sys.argv.index("--port") + 1]
        URL = f"http://127.0.0.1:{PORT}/v1/chat/completions"
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    target = int(args[0]) if args else 140000
    material, tasks = build(target)
    print(f"端口 {PORT}｜材料字符数 {len(material)}（目标填充 {target} token）\n")
    rows = []
    for name, prompt, expect in tasks:
        full = prompt + "\n\n--- 材料开始 ---\n" + material + "\n--- 材料结束 ---\n\n" + prompt
        try:
            ans, el, t = ask(full)
        except Exception as e:      # 单题失败不拖垮整轮
            print(f"[✗] {name:8} {type(e).__name__}: {str(e)[:80]}")
            rows.append({"task": name, "ok": False, "error": f"{type(e).__name__}: {e}"})
            continue
        ok = expect.lower() in ans.lower()
        pp = t.get("prompt_per_second", 0)
        tg = t.get("predicted_per_second", 0)
        mark = "✓" if ok else "✗"
        print(f"[{mark}] {name:8} prompt_n={t.get('prompt_n')} "
              f"pp={pp:.1f} tg={tg:.1f} ({el:.0f}s)")
        print(f"    期望 {expect}  实答 {ans.strip()[:120]}")
        rows.append({"task": name, "ok": ok, "prompt_n": t.get("prompt_n"),
                     "pp": round(pp, 1), "tg": round(tg, 1),
                     "answer": ans.strip()[:200]})
        json.dump(rows, open(f"/tmp/intel-longctx-{int(time.time())}.json", "w",
                             encoding="utf-8"), ensure_ascii=False, indent=1)
    good = [r for r in rows if r["ok"]]
    print(f"\n正确 {len(good)}/{len(rows)}")
    out = f"/tmp/intel-longctx-{int(time.time())}.json"
    json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"落盘 {out}")


if __name__ == "__main__":
    main()
