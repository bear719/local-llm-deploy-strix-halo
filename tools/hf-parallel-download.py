#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""多线程分段下载 HF 大文件（GGUF 分片），支持断点续传 + 分片合并。

用法:
  ./hf-parallel-download.py <url> <输出路径> [线程数] [分片大小MB]

原理:
  用 HTTP Range 把文件切成 N 段，每段一个线程 curl 下载到 <输出路径>.partNN，
  全部完成后按顺序拼接成目标文件。已存在的 part 会续传。

例:
  ./hf-parallel-download.py \
    "https://hf-mirror.com/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/UD-Q6_K_XL/Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf" \
    /home/<user>/models/magnitude-qwen4-35b-a3b-UD-Q6_K_XL/Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf \
    8 256
"""
import argparse
import os
import subprocess
import sys
import time


def file_size_url(url):
    """用 HEAD/range 探测远端文件总大小。

    优先解析 hf-mirror 的 `x-linked-size`（302 响应头携带，Xet 存储），
    其次 content-length，最后 content-range。
    """
    out = subprocess.run(
        ["curl", "-sIL", url], capture_output=True, text=True, timeout=60
    )
    for line in out.stdout.splitlines():
        low = line.lower()
        if low.startswith("x-linked-size:"):
            return int(line.split(":")[1].strip())
        if low.startswith("content-length:"):
            v = int(line.split(":")[1].strip())
            if v > 0:
                return v
    # 回退：range 探测
    out = subprocess.run(
        ["curl", "-sIL", "-r", "0-0", url], capture_output=True, text=True, timeout=60
    )
    for line in out.stdout.splitlines():
        if "content-range:" in line.lower():
            # content-range: bytes 0-0/52428800
            return int(line.split("/")[-1].strip())
        if line.lower().startswith("x-linked-size:"):
            return int(line.split(":")[1].strip())
    raise RuntimeError("无法探测文件大小")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("output")
    ap.add_argument("threads", type=int, default=8)
    ap.add_argument("chunk_mb", type=int, default=256)
    ap.add_argument("--keep-parts", action="store_true",
                    help="合并后保留 part 文件（避免触发批量删除安全拦截），由外部统一清理")
    args = ap.parse_args()

    total = file_size_url(args.url)
    print(f"[信息] 远端文件总大小 {total / 1e9:.2f} GB，线程 {args.threads}，分片 {args.chunk_mb} MB")

    chunk = args.chunk_mb * 1024 * 1024
    parts = []
    start = 0
    idx = 0
    while start < total:
        end = min(start + chunk - 1, total - 1)
        parts.append((idx, start, end))
        idx += 1
        start = end + 1
    print(f"[信息] 共 {len(parts)} 个分片")

    part_paths = []
    for pid, s, e in parts:
        part_paths.append(f"{args.output}.part{pid:04d}")

    # 分片下载（每片独立线程，用线程池控制并发）
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def download_one(p):
        pid, s, e = p
        dst = part_paths[pid]
        # 断点续传：已存在的 part 检查大小
        if os.path.exists(dst) and os.path.getsize(dst) == e - s + 1:
            return pid, "跳过(已完成)"
        # 注意：-C - 与 -r 不能同时用（curl 会冲突报 rc=2）。
        # 每个 part 是独立 range，直接用 -r 全量下该段即可；断点由 part 文件粒度保证。
        rng = f"{s}-{e}"
        cmd = ["curl", "-sL", "-r", rng, "-o", dst, args.url]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0:
            return pid, f"失败 rc={r.returncode}"
        # 校验大小
        if os.path.exists(dst) and os.path.getsize(dst) == e - s + 1:
            return pid, "完成"
        return pid, f"大小不符 {os.path.getsize(dst) if os.path.exists(dst) else 0}/{e-s+1}"

    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=args.threads) as ex:
        futs = {ex.submit(download_one, p): p for p in parts}
        for fut in as_completed(futs):
            pid, status = fut.result()
            done += 1
            if status.startswith(("完成", "跳过")):
                print(f"  [{done}/{len(parts)}] part{pid:04d} {status}", flush=True)
            else:
                print(f"  [错误] part{pid:04d} {status}", flush=True)

    # 校验所有分片齐全
    missing = [pp for pp in part_paths
               if not os.path.exists(pp) or os.path.getsize(pp) != (parts[int(pp.split('part')[-1])][2] - parts[int(pp.split('part')[-1])][1] + 1)]
    if missing:
        print(f"[错误] {len(missing)} 个分片不完整，未合并: {missing[:5]}")
        return 1

    # 合并
    print(f"[合并] 拼接 {len(part_paths)} 个分片 -> {args.output}")
    with open(args.output, "wb") as out:
        for pp in part_paths:
            with open(pp, "rb") as f:
                while True:
                    buf = f.read(4 * 1024 * 1024)
                    if not buf:
                        break
                    out.write(buf)
            if not args.keep_parts:
                os.remove(pp)  # 合并后删除 part

    dt = time.time() - t0
    print(f"[完成] {args.output} 共 {os.path.getsize(args.output)/1e9:.2f} GB，耗时 {dt:.0f}s，均速 {total/1e6/dt:.1f} MB/s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
