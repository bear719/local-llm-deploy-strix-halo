#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""用现役 llama-server 批量生成 imatrix 校准语料（中文医学为主 + 技术 + 通用）。

为什么自生成而不是下英文 wiki：
  imatrix 校准的核心是采样目标模型的激活分布。校准语料与目标用途同域时，
  低比特量化的精度损失更小。医学场景 + 本地推理技术栈，故按
  医学:技术:通用 = 5:3:2 配比生成中文语料。

用法:
  ./gen-imatrix-corpus.py [--out 语料.txt] [--n 80]

输出:
  纯文本，每篇以 "=== 篇目 N ===" 分隔。llama-imatrix 可直接 -f 读取。
"""
import argparse
import json
import time
import urllib.request

API = "http://127.0.0.1:8080/v1/chat/completions"
KEY_FILE = "/home/<user>/.llama-api-key"

# 医学主题（通用临床医学，覆盖常见内科场景）
MED_TOPICS = [
    "胃食管反流病的发病机制与阶梯治疗", "慢性胃炎的病因与分层治疗",
    "高血压的分级与危险分层", "2 型糖尿病的血糖控制目标",
    "慢性阻塞性肺疾病的稳定期管理", "急性胰腺炎的液体复苏策略",
    "炎症性肠病的生物制剂选择", "消化道出血的急诊内镜时机",
    "Barrett 食管的监测与内镜治疗", "慢性萎缩性胃炎的随访策略",
    "功能性消化不良的诊断标准", "结直肠息肉的内镜下切除技术",
    "自身免疫性肝病的鉴别诊断", "肝性脑病的诱因与处理",
    "胆管结石的 ERCP 取石技巧", "食管裂孔疝与反流的关系",
    "胃排空延迟的评估方法", "肠易激综合征的罗马IV标准",
    "药物性肝损伤的因果评估", "急性胆管炎的抗生素选择",
    "内镜逆行胰胆管造影的并发症防治", "食管动力障碍的高分辨测压",
    "非酒精性脂肪肝的纤维化评估", "消化道早癌的内镜黏膜下剥离术",
    "冠心病的危险因素控制", "胰腺囊性病变的随访指征",
    "胃酸分泌的生理调节机制", "肠道菌群与消化系统疾病",
    "消化道异物的内镜处理原则", "肝移植术后的免疫抑制管理",
    "慢性肾脏病的分期", "慢性便秘的阶梯治疗",
    "胆道镜在困难胆管结石中的应用", "消化内镜的清洗消毒规范",
    "胃肠道间质瘤的危险度分级", "急性肝衰竭的诊断与支持治疗",
    "小肠出血的胶囊内镜诊断", "慢性心力衰竭的容量管理",
    "胃黏膜肠上皮化生的癌变风险", "胰腺外分泌功能不全的替代治疗",
]

# 技术主题（本地 LLM 推理栈）
TECH_TOPICS = [
    "llama.cpp 的 Vulkan 后端显存管理机制", "MoE 模型的专家路由与激活稀疏性",
    "投机解码的草稿模型选择与接受率", "量化误差在低比特下的累积机制",
    "统一内存架构下 CPU 与 GPU 的带宽竞争", "KV cache 的分页与复用策略",
    "imatrix 校准对量化质量的影响", "混合精度量化的分层 bpw 分配",
    "AMD APU 的 UMA carve-out 与 GTT 双池", "GGUF 格式的元数据与张量布局",
    "上下文长度对显存占用的线性影响", "prefill 与 decode 两个阶段的瓶颈差异",
    "MTP 多头预测的训练与推理", "量化后模型的困惑度评估方法",
    "推理引擎的批处理调度策略", "张量并行的通信开销分析",
    "显存碎片对长上下文推理的影响", "模型权重的页对齐与加载优化",
    "Pareto 前沿在量化档位选择中的应用", "功耗墙对推理吞吐的制约",
]

# 通用主题
GEN_TOPICS = [
    "哈尔滨冬季的气候特点与生活适应", "<医院>的发展沿革与科室设置",
    "医学科研课题的设计与统计方法", "临床路径管理的实施要点",
    "医学论文的写作规范", "继续医学教育的学分管理",
    "门诊病历的书写要求", "医患沟通的技巧与伦理",
    "医院感染控制的基本措施", "多学科会诊的组织流程",
    "临床数据的信息化采集", "循证医学的证据分级",
    "医学生临床思维的培养", "日间手术的管理模式",
    "医疗质量管理的关键指标", "远程医疗在基层的应用",
]


def api_key():
    try:
        with open(KEY_FILE) as f:
            return f.read().strip()
    except OSError:
        return ""


def gen(prompt, max_tokens=1100):
    body = {
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.8,
        "top_p": 0.95,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key()}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read())
    return d["choices"][0]["message"].get("content") or ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/home/<user>/models/magnitude-qwen4-bf16/imatrix-corpus.txt")
    ap.add_argument("--n", type=int, default=80, help="总篇数（按 5:3:2 配比切分）")
    args = ap.parse_args()

    n_med = int(args.n * 0.5)
    n_tech = int(args.n * 0.3)
    n_gen = args.n - n_med - n_tech

    jobs = []
    for t in MED_TOPICS[:n_med]:
        jobs.append(("医学", f"请写一篇专业、详尽的医学综述，主题：{t}。要求分点论述，涵盖病因、诊断、治疗与预后，不少于 800 字。"))
    for t in TECH_TOPICS[:n_tech]:
        jobs.append(("技术", f"请写一篇技术说明文，主题：{t}。要求原理清晰、有具体数据或机制解释，不少于 800 字。"))
    for t in GEN_TOPICS[:n_gen]:
        jobs.append(("通用", f"请写一篇说明文，主题：{t}。要求条理清晰、内容具体，不少于 600 字。"))

    t0 = time.time()
    with open(args.out, "w", encoding="utf-8") as out:
        for i, (cat, prompt) in enumerate(jobs, 1):
            try:
                text = gen(prompt)
                out.write(f"=== 篇目 {i} [{cat}] ===\n{text}\n\n")
                out.flush()
                print(f"[{i}/{len(jobs)}] {cat} ok  {len(text)} 字  "
                      f"累计 {time.time()-t0:.0f}s", flush=True)
            except Exception as e:
                print(f"[{i}/{len(jobs)}] {cat} 失败: {e}", flush=True)

    import os
    size = os.path.getsize(args.out)
    print(f"\n[完成] {args.out}  {size/1024/1024:.2f} MB  耗时 {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
