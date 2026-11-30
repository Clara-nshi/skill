#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""超扁横条截图切块器 —— 配合 ocr_image.py 使用。

解决的问题：平台活动流/通知条一类「宽而极扁」的截图（如 1547x83），
文字高度常只有 6-10px，整图 OCR 与整图放大**一律返回空**。
本脚本把内容按横向间隔切成若干块并放大，逐块 OCR 才能出结果。

用法：
    python slice_banner.py <image> [--out DIR] [--scale 6]

输出：<out>/blk000_x11-464.png 等，随后对每个文件跑 ocr_image.py。
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--out", default=None, help="输出目录，默认 <图片目录>/_slices")
    ap.add_argument("--scale", type=int, default=6, help="放大倍数，默认 6")
    ap.add_argument("--thresh", type=int, default=235, help="非白判定阈值，默认 235")
    ap.add_argument("--gap", type=int, default=12, help="块间最小间隔 px，默认 12")
    ap.add_argument("--pad", type=int, default=8, help="块四周留白 px，默认 8")
    args = ap.parse_args()

    src = args.image.replace("/", os.sep) if os.name == "nt" else args.image
    im = Image.open(src)

    # ① RGBA 合成白底
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        rgb = bg.convert("RGB")
    else:
        rgb = im.convert("RGB")

    a = np.array(rgb).astype(int)
    H, W = a.shape[:2]
    mask = a.mean(axis=2) < args.thresh
    total = int(mask.sum())
    print(f"[info] size={W}x{H} 非白像素={total}")
    if total == 0:
        print("[warn] 未检出非白像素，检查 --thresh（深底浅字需先反色）")
        return 1

    # ③ 剔除整行/整列填充的边框
    row_counts = mask.sum(axis=1)
    col_counts = mask.sum(axis=0)
    border_rows = [y for y in range(H) if row_counts[y] > W * 0.8]
    border_cols = [x for x in range(W) if col_counts[x] > H * 0.8]
    if border_rows:
        print(f"[info] 判定为边框行（已剔除）: {border_rows[:8]}{' ...' if len(border_rows) > 8 else ''}")
    if border_cols:
        print(f"[info] 判定为边框列（已剔除）: {border_cols[:8]}{' ...' if len(border_cols) > 8 else ''}")

    inner = mask.copy()
    for y in border_rows:
        inner[y, :] = False
    for x in border_cols:
        inner[:, x] = False

    ys, xs = np.nonzero(inner)
    if len(xs) == 0:
        print("[warn] 剔除边框后无内容像素")
        return 1

    # ④ 按 x 间隔切块
    order = np.sort(np.unique(xs))
    groups, start, prev = [], order[0], order[0]
    for x in order[1:]:
        if x - prev > args.gap:
            groups.append((int(start), int(prev)))
            start = x
        prev = x
    groups.append((int(start), int(prev)))

    print(f"[info] 内容 x={xs.min()}-{xs.max()} y={ys.min()}-{ys.max()} ⇒ {len(groups)} 块")

    outdir = args.out or os.path.join(os.path.dirname(src) or ".", "_slices")
    outdir = outdir.replace("/", os.sep) if os.name == "nt" else outdir
    os.makedirs(outdir, exist_ok=True)

    y0 = max(0, int(ys.min()) - args.pad)
    y1 = min(H, int(ys.max()) + args.pad + 1)
    saved = []
    for i, (s, e) in enumerate(groups):
        x0 = max(0, s - args.pad)
        x1 = min(W, e + args.pad + 1)
        crop = rgb.crop((x0, y0, x1, y1))
        crop = crop.resize((crop.width * args.scale, crop.height * args.scale), Image.LANCZOS)
        fn = os.path.join(outdir, f"blk{i:03d}_x{s}-{e}.png")
        crop.save(fn)
        saved.append(fn)
        print(f"[out ] {fn}")

    print("\n下一步：对每个 blk*.png 跑 ocr_image.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())