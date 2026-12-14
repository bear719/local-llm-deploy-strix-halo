#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""量化档质量对照：事实准确性 + 剂量计算 + 指令遵循 + 长文完整性。

比 quality-probe.py 更严，专用于「降量化是否降智」的判定。
结果按题目落盘，便于两次运行（不同权重）逐题比对。

用法: ./quality-deep.py <标签> [端口]
输出: /tmp/quality-deep-<标签>.json
"""
import collections
import json
import os
import re
import sys
import urllib.request

TAG = sys.argv[1] if len(sys.argv) > 1 else "run"
PORT = sys.argv[2] if len(sys.argv) > 2 else "8080"
URL = f"http://127.0.0.1:{PORT}/v1/chat/completions"
KEY_PATH = "/home/<user>/.llama-api-key"
HDR = {"Content-Type": "application/json"}
if os.path.exists(KEY_PATH):
    HDR["Authorization"] = "Bearer " + open(KEY_PATH).read().strip()

# 每题: (id, prompt, 必须命中的关键词组[每组任一即可], max_tokens)
CASES = [
    ("dose", "某药说明书推荐按 1.5 mg/kg 单次给药，每支 10 mg/10 mL。"
             "患者体重 60 kg。"
             "请计算单次给药剂量（mg）与需要准备的支数，写出计算过程，最后一行只给"
             "「结论：X mg，Y 支」。",
     [["90", "九十"], ["9", "九支"]], 500),
    ("fact_ev", "简述高血压与糖尿病在长期随访管理上的三项主要差异，"
                "各列 3 条，并说明为什么血压控制更强调家庭自测。",
     [["血压"], ["血糖"], ["随访"]], 900),
    ("instr_json", "把下面三项检验结果整理成 JSON 数组，字段固定为 name、value、unit、flag，"
                   "flag 取 high/low/normal：ALT 86 U/L（参考 9-50）、"
                   "总胆红素 41 umol/L（参考 3.4-20.5）、白蛋白 32 g/L（参考 40-55）。"
                   "只输出 JSON，不要解释。",
     [["ALT"], ["flag"], ["high"]], 400),
    ("longform", "写一篇 800 字以上的「常见慢性病长期随访管理」综述，"
                 "必须包含四个小节：一、定义与分级；二、随访时机；三、再次评估指征；"
                 "四、药物与生活方式的协同。每节不少于 150 字。",
     [["定义", "分级"], ["随访"], ["指征"], ["药物", "生活方式"]], 1600),
]


def strip_format(t):
    """剔除纯符号行（Markdown 分隔线 / 表格边框 / 列表符），它们会制造假重复。"""
    keep = []
    for line in t.splitlines():
        s = line.strip()
        if s and re.fullmatch(r'[\s|:\-*#>`_=]+', s):
            continue
        keep.append(line)
    return "\n".join(keep)


def rep_score(t):
    """8 字符片段最大重复次数；>=3 视为退化循环。先剥离格式符号。"""
    t = strip_format(t)
    if len(t) < 40:
        return 0
    c = collections.Counter(t[i:i + 8] for i in range(0, len(t) - 8, 4))
    return max(c.values()) if c else 0


def ask(prompt, maxtok):
    # Qwen4 模板默认会先写思考链（reasoning_content），长回答会把 max_tokens 吃光
    # → content 为空、finish_reason=length。必须显式关思考，才测得到真实回答。
    body = json.dumps({"messages": [{"role": "user", "content": prompt}],
                       "max_tokens": maxtok, "stream": False,
                       "temperature": 0.2,
                       "chat_template_kwargs": {"enable_thinking": False}}).encode()
    req = urllib.request.Request(URL, data=body, headers=HDR)
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.load(r)


def main():
    out = []
    for cid, prompt, must, maxtok in CASES:
        try:
            d = ask(prompt, maxtok)
        except Exception as e:
            print(f"[{cid}] [ERROR] {e}")
            out.append({"id": cid, "error": str(e)})
            continue
        m = d["choices"][0]["message"]
        t = (m.get("content") or "").strip()
        rep = rep_score(t)
        fin = d["choices"][0].get("finish_reason", "?")
        tg = d.get("timings", {}).get("predicted_per_second", 0)
        # 关键词命中：每组至少命中一个
        hits = [any(k.lower() in t.lower() for k in grp) for grp in must]
        hit_n = sum(hits)
        verdict = "退化" if (rep >= 3 or len(t) < 20 or fin == "length" and len(t) < 100) else "正常"
        flag = "通过" if (verdict == "正常" and hit_n == len(must)) else "待查"
        out.append({"id": cid, "verdict": verdict, "flag": flag, "rep": rep,
                    "hits": hit_n, "must": len(must), "chars": len(t),
                    "finish": fin, "tg": round(tg, 1), "answer": t})
        print(f"[{cid}] {verdict}/{flag} rep={rep} 关键词 {hit_n}/{len(must)} "
              f"字数 {len(t)} finish={fin} {tg:.1f}t/s")
        print("    " + t[:180].replace("\n", " "))
    path = f"/tmp/quality-deep-{TAG}.json"
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\n已落盘 {path}")
    bad = [o for o in out if o.get("verdict") != "正常" or o.get("flag") != "通过"]
    print(f"未通过 {len(bad)}/{len(out)} 题")
    return 0


if __name__ == "__main__":
    sys.exit(main())
