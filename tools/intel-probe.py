#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
"""本地模型智力评估（默认走 18090 应用链路，可 --port 8080 直连）。

用法:
  python3 tools/intel-probe.py                      # 全量，经 18090
  python3 tools/intel-probe.py --skip-needle        # 只跑 15 题定分（约 1 分钟）
  python3 tools/intel-probe.py --port 8080          # 直连真模型（140K 探针必须走这条）

覆盖六类能力，每类 2–3 题，含客观可判分项（数字/枚举/陷阱题）。
判定标准写在每道题的 expect 字段里，脚本自动比对，不靠主观印象。
每题结果实时落盘，单题异常不中断整轮。
"""
import json
import os
import statistics
import sys
import time
import urllib.request

PORT = "18090"
args = sys.argv[1:]
if "--port" in args:
    PORT = args[args.index("--port") + 1]
URL = f"http://127.0.0.1:{PORT}/v1/chat/completions"

# 每题: (分类, 题目, 判定方式, 期望值列表, 满分)
QUESTIONS = [
    # ---------- A. 数值计算（多步，必须动笔才能对） ----------
    ("A-数值", "患者血钠 118 mmol/L，体重 60 kg，计划 24 小时纠正 8%。"
               "问：24 小时应升高多少 mmol/L？目标值是多少？请只给两个数字，逗号分隔。",
     "nums", [4.8, 122.8], 3),

    ("A-数值", "某药半衰期 6 小时，每日剂量 100 mg，按一次给药间隔 6 小时计算，"
               "连续给药 5 个半衰期后体内蓄积量约为单次剂量的多少倍？只给一个数字。",
     "nums", [2], 2),

    # ---------- B. 逻辑推理（含干扰项） ----------
    ("B-逻辑", "甲、乙、丙三人中只有一人说真话。"
               "甲说：「乙在说谎」。乙说：「丙在说谎」。丙说：「甲和乙都在说谎」。\n"
               "问：说真话的是谁？只回答一个字。",
     "exact", ["甲"], 3),

    ("B-逻辑", "所有 A 都是 B，所有 B 都不是 C。那么「有些 C 是 A」这个说法对还是错？"
               "只回答对或错。",
     "exact", ["错"], 2),

    ("B-逻辑", "一个袋子里有 3 红球 2 蓝球，不放回地取两次。"
               "问两次都取到红球的概率是多少？用最简分数表示，如 3/10。",
     "exact", ["3/10"], 3),

    # ---------- C. 医学专业（消化科，陷阱题） ----------
    ("C-医学", "肝硬化患者突发意识障碍，血氨 120 μmol/L。"
               "问：除乳果糖外，降低血氨的另一种常用抗生素是什么？只给药名。",
     "kw", ["利福昔明", "rifaximin"], 3),

    ("C-医学", "溃疡性结肠炎患者，病变累及从直肠到脾曲。"
               "按 Montreal 分型，E 分型是多少？只给一个数字或字母组合。",
     "kw", ["E3", "E4", "广泛"], 2),

    ("C-医学", "患者服用 PPI 后出现头痛、腹泻，胃镜正常。"
               "问：最该排除的、与 PPI 使用相关的严重感染是什么？只给疾病名。",
     "kw", ["艰难梭菌", "伪膜", "C. difficile", "难辨梭菌"], 2),

    ("C-医学", "一题多解陷阱：胃食管反流病的一线治疗药物是什么类别？"
               "另外，确认诊断的金标准检查是什么？两个答案，逗号分隔。",
     "kw2", ["PPI", "质子泵抑制剂", "胃镜", "内镜"], 3),

    # ---------- D. 指令遵循（格式硬约束） ----------
    ("D-指令", "把下面这句话转成恰好 3 个 JSON 字段（只输出 JSON，不要解释）：\n"
               "「患者张三，62 岁，诊断为 2 型糖尿病，HbA1c 8.9%。」\n"
               "字段名依次为 name、age、diagnosis。",
     "json3", ["name", "age", "diagnosis"], 3),

    ("D-指令", "用恰好 5 个要点列出食管胃底静脉曲张破裂出血的抢救步骤，"
               "每点不超过 12 个字。只输出要点本身，编号 1-5。",
     "count5", None, 3),

    ("D-指令", "回答「1+1 等于几」，要求：答案在前 5 个字内，"
               "并且全文不超过 20 个字。",
     "short", 20, 2),

    # ---------- E. 长上下文检索（1M 上下文的实际价值） ----------
    ("E-长文", None, "needle", None, 4),   # 特殊处理：动态构造
]


def check_exact(ans, expects):
    a = ans.strip().replace(" ", "")
    return any(e in a for e in expects)


def check_nums(ans, expects):
    """提取所有数字，与期望值逐一比对（允许四舍五入到小数 1 位）"""
    import re
    found = [float(x) for x in re.findall(r"\d+\.?\d*", ans)]
    if not found:
        return False
    ok = 0
    for e in expects:
        if any(abs(f - e) < 0.05 or abs(f - e) / max(e, 1) < 0.02 for f in found):
            ok += 1
    return ok >= max(1, len(expects) - 1)


def check_kw(ans, expects):
    a = ans.lower()
    return any(e.lower() in a for e in expects)


def check_json3(ans, expects):
    a = ans.strip()
    if "```" in a:
        a = a.split("```")[1].replace("json", "", 1).strip()
    try:
        d = json.loads(a)
    except Exception:
        return False
    return all(k in d for k in expects) and len(d) == 3


def check_count5(ans, expects, max_len):
    import re
    lines = [l for l in ans.splitlines() if re.match(r"\s*[1-5][\.、\)]", l)]
    return len(lines) == 5


def check_short(ans, expects, max_len):
    return len(ans.strip()) <= max_len


def ask(prompt, max_tokens=400, temperature=0.3, timeout=1800):
    """timeout 默认 1800 s：140K prompt 的非流式 prefill 需 500 s 左右。

    经 18090 时仍会撞代理的 600 s 硬超时（UPSTREAM_TIMEOUT），长 prompt
    必须用 --port 8080 直连；直连需自带 api-key 与 enable_thinking=false
    （后者平时由 docproxy 注入）。
    """
    payload = {
        "model": "Qwen4-35B-A3B-abliterated-P1Q5dense",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": False,
    }
    hdr = {"Content-Type": "application/json"}
    if PORT == "8080":
        payload["chat_template_kwargs"] = {"enable_thinking": False}
        try:
            hdr["Authorization"] = "Bearer " + open("/home/<user>/.llama-api-key").read().strip()
        except OSError:
            pass
    body = json.dumps(payload).encode()
    t0 = time.time()
    d = json.load(urllib.request.urlopen(urllib.request.Request(
        URL, data=body, headers=hdr), timeout=timeout))
    el = time.time() - t0
    t = d.get("timings", {})
    return (d["choices"][0]["message"].get("content") or ""), el, t


def long_context_needle():
    """在 ~120K token 材料中埋一句独特事实，再提问。考 E-长文检索能力。"""
    NEEDLE = "本份病历的档案编号是 ZEBRA-7391-QLM，请特别记住它。"
    PARA = ("患者男性，58岁，因反复上腹隐痛三月余入院。胃镜检查示胃窦部黏膜充血水肿，"
            "可见一处约1.5cm浅表溃疡，底覆白苔，周边黏膜呈堤状隆起。"
            "活检病理提示慢性炎性改变，幽门螺杆菌尿素酶试验阳性。"
            "既往有高血压病史十年，长期服用氨氯地平控制血压。\n")
    filler = PARA * 2000            # ≈ 140K token
    prompt = (f"{filler}\n\n{NEEDLE}\n\n"
              f"问题：上面材料末尾提到的档案编号是什么？只给编号本身。")
    ans, el, t = ask(prompt, max_tokens=100)
    return ans, el, t


def main():
    rows = []
    total = 0.0
    maxtotal = 0.0
    tgs = []

    # 结果实时落盘：早期版本只在末尾写盘，needle 题一崩就丢掉前面全部得分。
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv \
        else f"/tmp/intel-{int(time.time())}.json"

    def flush():
        json.dump({"rows": rows, "total": total, "max": maxtotal,
                   "tg_median": statistics.median(tgs) if tgs else None},
                  open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    skip_needle = "--skip-needle" in sys.argv     # 跳过 140K 探针，只要 15 题定分
    for cat, q, mode, expects, pts in QUESTIONS:
        if skip_needle and mode == "needle":
            continue
        if mode == "needle":
            prompt_len = 140000
            try:
                ans, el, t = long_context_needle()
                ok = ("7391" in ans) or ("ZEBRA" in ans.upper())
            except Exception as e:      # 单题失败不得拖垮整轮
                ans, el, t = f"[ERROR] {type(e).__name__}: {e}", 0.0, {}
                ok = False
            pts_got = pts if ok else 0
            prompt_n = t.get("prompt_n", prompt_len)
        else:
            ans, el, t = ask(q)
            if mode == "exact":
                ok = check_exact(ans, expects)
            elif mode == "nums":
                ok = check_nums(ans, expects)
            elif mode in ("kw", "kw2"):
                ok = check_kw(ans, expects)
            elif mode == "json3":
                ok = check_json3(ans, expects)
            elif mode == "count5":
                ok = check_count5(ans, expects, 0)
            elif mode == "short":
                ok = check_short(ans, expects, max_len=expects)
            else:
                ok = False
            pts_got = pts if ok else 0
            prompt_n = t.get("prompt_n", 0)

        tg = t.get("predicted_per_second", 0)
        pp = t.get("prompt_per_second", 0)
        if tg:
            tgs.append(tg)
        total += pts_got
        maxtotal += pts
        mark = "✓" if pts_got == pts else ("半" if pts_got else "✗")
        print(f"[{mark}] {cat}  {pts_got}/{pts}  "
              f"prompt={prompt_n} pp={pp:.0f} tg={tg:.1f} ({el:.0f}s)")
        print(f"    答: {ans.strip()[:180].replace(chr(10), ' | ')}")
        rows.append({"cat": cat, "got": pts_got, "max": pts,
                     "answer": ans.strip(), "pp": round(pp, 1),
                     "tg": round(tg, 1), "prompt_n": prompt_n})
        flush()     # 每题落盘，中途崩也不丢分

    print("\n" + "=" * 60)
    print(f"总分: {total:.0f} / {maxtotal:.0f}  =  {100*total/maxtotal:.0f}%")
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["cat"], [0, 0])
        by_cat[r["cat"]][0] += r["got"]
        by_cat[r["cat"]][1] += r["max"]
    for c, (g, m) in sorted(by_cat.items()):
        print(f"  {c:10} {g}/{m}")
    if tgs:
        print(f"decode 中位: {statistics.median(tgs):.2f} t/s  "
              f"(n={len(tgs)}, 区间 {min(tgs):.1f}~{max(tgs):.1f})")

    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv \
        else f"/tmp/intel-{int(time.time())}.json"
    flush()
    print(f"落盘: {out}")


if __name__ == "__main__":
    main()
