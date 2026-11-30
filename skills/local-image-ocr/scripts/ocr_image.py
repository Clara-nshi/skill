#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""本机离线 OCR：截图 -> 带坐标的文本行（按版面排序）。

用法:
    ocr_image.py <image> [--scale N] [--crop x1,y1,x2,y2] [--min-conf F]

坐标说明:
    --crop 使用【原图】坐标。OCR 内部若做了 scale 放大，输出的坐标属于放大图，
    本脚本负责把结果坐标换算回【原图】坐标系（÷scale + crop 偏移），
    这样多次调用的坐标可以互相对齐、也方便你按原图坐标继续裁剪复核。
"""
import argparse
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--scale", type=float, default=1.0, help="放大倍数，小字建议 2")
    ap.add_argument("--crop", default=None, help="原图坐标 x1,y1,x2,y2")
    ap.add_argument("--min-conf", type=float, default=0.0)
    ap.add_argument("--tmpdir", default=None, help="临时图落盘目录，默认系统临时目录")
    args = ap.parse_args()

    from PIL import Image
    from rapidocr_onnxruntime import RapidOCR

    if not os.path.isfile(args.image):
        sys.exit("image not found: %s" % args.image)

    im = Image.open(args.image).convert("RGB")
    ox, oy = 0, 0
    if args.crop:
        parts = [int(v) for v in args.crop.split(",")]
        if len(parts) != 4:
            sys.exit("--crop 需要 4 个整数: x1,y1,x2,y2")
        x1, y1, x2, y2 = parts
        if x2 <= x1 or y2 <= y1:
            sys.exit("--crop 非法（right<=left 或 bottom<=top）: %s" % args.crop)
        im = im.crop((x1, y1, x2, y2))
        ox, oy = x1, y1

    s = args.scale
    if s and s != 1.0:
        im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)

    tmpdir = args.tmpdir or os.environ.get("TEMP") or "/tmp"
    tmp = os.path.join(tmpdir, "_ocr_input_%d.png" % os.getpid())
    im.save(tmp)

    try:
        result, _ = RapidOCR()(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass

    rows = []
    if result:
        for box, text, score in result:
            score = float(score)
            if score < args.min_conf:
                continue
            # box 坐标属于放大图 -> 还原到原图坐标系
            px = [p[0] / s + ox for p in box]
            py = [p[1] / s + oy for p in box]
            rows.append((round(min(py)), round(min(px)), text, round(score, 2)))

    rows.sort()
    if not rows:
        print("(no text detected)")
        return
    width = max(len(r[2]) for r in rows)
    for y, x, t, sc in rows:
        print("y=%-5d x=%-5d | %-*s | %s" % (y, x, width, t, sc))


if __name__ == "__main__":
    main()
