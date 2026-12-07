# 许可：CC0-1.0，公共领域贡献，无任何限制。
import json, sys, urllib.request, re, collections
TAG = sys.argv[1] if len(sys.argv) > 1 else "run"
QS = [
 "用两句话说明消化性溃疡的主要病因。",
 "简述急性胰腺炎的诊断标准。",
 "肝硬化腹水患者使用利尿剂的注意事项有哪些？",
]
URL = "http://127.0.0.1:18090/v1/chat/completions"

def rep_score(t):
    """按 8-字符片段统计最大重复次数，>3 视为退化循环"""
    if len(t) < 40: return 0
    c = collections.Counter(t[i:i+8] for i in range(0, len(t)-8, 4))
    return max(c.values()) if c else 0

out = []
for i, q in enumerate(QS):
    b = json.dumps({"messages": [{"role":"user","content":q}],
                    "max_tokens":220, "stream":False, "temperature":0.2}).encode()
    d = json.load(urllib.request.urlopen(urllib.request.Request(URL, data=b,
        headers={"Content-Type":"application/json"}), timeout=300))
    m = d["choices"][0]["message"]; t = (m.get("content") or "").strip()
    r = rep_score(t); tg = d.get("timings",{}).get("predicted_per_second",0)
    verdict = "退化" if (r >= 3 or len(t) < 20) else "正常"
    out.append({"q": q, "a": t, "rep": r, "tg": round(tg,1), "verdict": verdict})
    print(f"[{i+1}] {verdict}  rep={r}  tg={tg:.1f}  len={len(t)}")
    print("    " + t[:150].replace("\n"," "))
json.dump(out, open(f"/tmp/quality-{TAG}.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
