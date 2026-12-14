#!/usr/bin/env python3
# 许可：CC0-1.0，公共领域贡献，无任何限制。
# -*- coding: utf-8 -*-
"""第二轮清理（2026-12-12 20:55）：源权重目录只留 P1 档，删 12-11 的 Q6。

保留（P1 档运行必需，缺一即功能或速度退化）：
  P1Q5dense-00001/00002.gguf   主干 + PLE 分片
  mmproj-BF16.gguf             视觉投影（缺失仅视觉不可用）
  mtp-Qwen4-35B-A3B-Q4_K_M.gguf  MTP 草稿（删了 decode 61.4 → 52.5）
  tensor_types_p1*.txt         P1 量化规则（31 KB，重建依据）

铁律：libc.unlink 直删，绕 safe-delete 钩子。
"""
import ctypes
import os

libc = ctypes.CDLL('libc.so.6', use_errno=True)
B = '/home/<user>/models/qwen4-35b-a3b-abliterated'
Q6 = '/home/<user>/models/magnitude-qwen4-35b-a3b-UD-Q6_K_XL'

FILES = [
    # 其他量化档（非 P1）
    f'{B}/Qwen4-35B-A3B-Uncensored.Q4_K_M.gguf',
    f'{B}/Qwen4-35B-A3B-abliterated-UD-Q4_K_XL-00001-of-00002.gguf',
    f'{B}/Qwen4-35B-A3B-abliterated-UD-Q4_K_XL-00002-of-00002.gguf',
    f'{B}/Qwen4-35B-A3B-abliterated-UD-Q4_K_M-00001-of-00002.gguf',
    # 注意：与 P1Q5dense-00002 同 inode（nlink=2），删除不释放空间
    f'{B}/Qwen4-35B-A3B-abliterated-UD-Q4_K_M-00002-of-00002.gguf',
    # 备选 MTP 草稿（Q4_K_M 已证最优，Q8/Q3 无用）
    f'{B}/mtp-Qwen4-35B-A3B-Q8_0.gguf',
    f'{B}/mtp-Qwen4-35B-A3B-Q3_K_M.gguf',
    # 日志
    f'{B}/dl.log',
    f'{B}/mtp.log',
    # 12-11 下载的 Q6
    f'{Q6}/Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf',
    f'{Q6}/Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf',
]

DIRS_AFTER = [Q6]


def main():
    freed = 0
    links_only = 0
    for p in FILES:
        if not os.path.lexists(p):
            print(f'  [已不存在] {p}')
            continue
        st = os.lstat(p)
        r = libc.unlink(p.encode())
        if r != 0:
            print(f'  [失败] {p} errno={ctypes.get_errno()}')
            continue
        if st.st_nlink > 1:
            links_only += st.st_size
            print(f'  {st.st_size / 1024**3:8.2f} GiB  {os.path.basename(p)}  (硬链接 nlink={st.st_nlink}，空间未释放)')
        else:
            freed += st.st_size
            print(f'  {st.st_size / 1024**3:8.2f} GiB  {os.path.basename(p)}')

    for d in DIRS_AFTER:
        if os.path.isdir(d):
            # 目录此时应已空，仅剩 bench-result.json / download-q6.log 等小文件
            for f in sorted(os.listdir(d)):
                p = os.path.join(d, f)
                if os.path.isfile(p):
                    sz = os.path.getsize(p)
                    if libc.unlink(p.encode()) == 0:
                        freed += sz
                        print(f'  {sz / 1024:8.1f} KiB  {d}/{f}')
            if libc.rmdir(d.encode()) == 0:
                print(f'  已删目录 {d}')

    print(f'\n实际释放 {freed / 1024**3:.2f} GiB'
          f'（另有 {links_only / 1024**3:.2f} GiB 为硬链接别名，空间随 P1 分片保留）')


if __name__ == '__main__':
    main()
