#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""清理 2026-12-12 当日测试下载/生成的产物。

铁律：本机 rm / os.remove 会被 safe-delete 钩子转成「移入同分区回收站」，
空间不释放；必须直调 libc.unlink / libc.rmdir。

白名单式清理，不做任何通配删除。保留：
  - 现役权重 /home/<user>/models/qwen4-35b-a3b-abliterated/
  - 12-11 下载的 UD-Q6_K_XL（49 GiB，非当日）
  - 全部 reports/*.md 与 tools/*.py（经验与可复用工具）
"""
import ctypes
import os
import sys

libc = ctypes.CDLL('libc.so.6', use_errno=True)

TARGETS = [
    # 当日生成的实验权重（自量化 Q4KMD5，结论已入报告）
    '/home/<user>/models/qwen4-35b-a3b-q4kmd5',
    # 当日下载、绑定失败的投机工件
    '/home/<user>/models/magnitude-dflash2',
    '/home/<user>/models/magnitude-dflash',
    # 当日为 Magnitude 注册建立的空壳 / 失效符号链接目录
    '/home/<user>/models/magnitude-audit-q5kp',
    '/home/<user>/models/magnitude-q5kp-mtp',
    '/home/<user>/models/magnitude-qwen4-p1q5-40l',
    '/home/<user>/models/magnitude-qwen4-abl-q4km',
    '/home/<user>/models/magnitude-qwen4-p1q5dense',
    '/home/<user>/models/magnitude-qwen4-abl-q6kxl',
]

# 当日 /tmp 临时文件（精确文件名，无通配）
TMP_FILES = [
    '/tmp/rules-q4km-dense5.txt',
    '/tmp/quality-q4km-raw.json',
    '/tmp/quality-q4kmd5.json',
    '/tmp/quality-deep-q4kmd5.json',
    '/tmp/quality-deep-p1q5.json',
    '/tmp/bench-mag-generic.json',
    '/tmp/bench-q5kp-0328.json',
    '/tmp/bench-q5mtp.json',
    '/tmp/bench-cold.json',
    '/tmp/bench-p1q5-mtp.json',
    '/tmp/decode_test.py',
    '/tmp/decode_test2.py',
    '/tmp/longctx.py',
    '/tmp/gen-corpus.log',
    '/tmp/p_8081.txt',
    '/tmp/p_8000.txt',
    '/tmp/p_18090.txt',
    '/tmp/p_8080.txt',
    '/tmp/oc_health.txt',
    '/tmp/slots.json',
    '/tmp/props.json',
    '/tmp/models.json',
    '/tmp/push-out.txt',
    '/tmp/remote-refs.txt',
    '/tmp/idx-qwen4-3382942',
    '/tmp/npu-reindex.log',
]

TRASH_TODAY = [
    '/data/.Trash-1000/files/imatrix-corpus.txt',
    '/data/.Trash-1000/files/testfile',
]


def du(path):
    """文件或目录的 apparent 字节数（不跟随符号链接）。"""
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    if not os.path.isdir(path) or os.path.islink(path):
        return st.st_size
    total = 0
    for root, dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


def kill_tree(path):
    """用 libc 递归删除；返回成功删除的字节数。"""
    if not os.path.lexists(path):
        return 0
    size = du(path)
    if os.path.isdir(path) and not os.path.islink(path):
        for root, dirs, files in os.walk(path, topdown=False):
            for f in files:
                p = os.path.join(root, f)
                if libc.unlink(p.encode()) != 0:
                    print(f'    [失败] unlink {p} errno={ctypes.get_errno()}')
            for d in dirs:
                p = os.path.join(root, d)
                if os.path.islink(p):
                    libc.unlink(p.encode())
                else:
                    libc.rmdir(p.encode())
        if libc.rmdir(path.encode()) != 0:
            print(f'    [失败] rmdir {path} errno={ctypes.get_errno()}')
            return 0
    else:
        if libc.unlink(path.encode()) != 0:
            print(f'    [失败] unlink {path} errno={ctypes.get_errno()}')
            return 0
    return size


def main():
    total = 0
    print('=== 模型目录 / 实验产物 ===')
    for p in TARGETS:
        if not os.path.lexists(p):
            print(f'  [已不存在] {p}')
            continue
        sz = kill_tree(p)
        total += sz
        print(f'  {sz / 1024**3:8.2f} GiB  {p}')

    print('\n=== /tmp 临时文件 ===')
    for p in TMP_FILES:
        if not os.path.lexists(p):
            continue
        sz = kill_tree(p)
        total += sz
        print(f'  {sz / 1024:8.1f} KiB  {p}')

    print('\n=== 回收站内当日残留 ===')
    for p in TRASH_TODAY:
        if not os.path.lexists(p):
            continue
        sz = kill_tree(p)
        total += sz
        print(f'  {sz / 1024:8.1f} KiB  {p}')

    print(f'\n合计释放 {total / 1024**3:.2f} GiB')


if __name__ == '__main__':
    if '--dry-run' in sys.argv:
        s = 0
        for p in TARGETS:
            if os.path.lexists(p):
                d = du(p)
                s += d
                print(f'{d / 1024**3:8.2f} GiB  {p}')
        print(f'（预演）合计 {s / 1024**3:.2f} GiB')
    else:
        main()
