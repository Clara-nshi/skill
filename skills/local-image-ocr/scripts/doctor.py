#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""local-image-ocr 环境自检：版本、依赖、模型缓存、首次下载网络。

用法:
    python -B scripts/doctor.py

检查项:
    1. Python 版本 >= 3.9
    2. rapidocr-onnxruntime 与 onnxruntime 是否可导入
    3. OCR 模型文件是否就绪（缺失时首次识别需联网下载）
    4. 首次下载所需的网络连通性（模型已就绪时跳过）

退出码:
    0  环境可用，可以继续 OCR
    1  存在必须修复的问题，先修好再 OCR
"""
from __future__ import annotations

import importlib.util
import socket
import sys
from pathlib import Path

MIN_PY = (3, 9)
PROBE_HOSTS = (("pypi.org", 443), ("huggingface.co", 443), ("github.com", 443))

RESULTS = []   # [(level, title, detail)]
NEXT_STEPS = []  # [str]


def add(level, title, detail=""):
    RESULTS.append((level, title, detail))


def check_python():
    version = "%d.%d.%d" % sys.version_info[:3]
    if sys.version_info >= MIN_PY:
        add("OK", "Python 版本", "%s（%s）" % (version, sys.executable))
    else:
        add("FAIL", "Python 版本", "%s 低于 3.9" % version)
        NEXT_STEPS.append(
            "安装 Python 3.9+ 后重建虚拟环境：`python -m venv .venv`，"
            "并用 .venv 的解释器重跑本脚本"
        )


def find_package(name):
    try:
        return importlib.util.find_spec(name)
    except (ImportError, ValueError):
        return None


def check_rapidocr():
    spec = find_package("rapidocr_onnxruntime")
    if spec is None:
        add("FAIL", "rapidocr-onnxruntime", "未安装，OCR 无法运行")
        NEXT_STEPS.append("安装依赖：`python -m pip install rapidocr-onnxruntime`")
        return None

    version = "版本未知"
    try:
        from importlib import metadata

        version = metadata.version("rapidocr-onnxruntime")
    except Exception:
        pass
    add("OK", "rapidocr-onnxruntime", "已安装 %s" % version)

    if find_package("onnxruntime") is None:
        add("FAIL", "onnxruntime", "缺失（rapidocr 的推理后端）")
        NEXT_STEPS.append(
            "重装依赖以补齐推理后端：`python -m pip install --force-reinstall rapidocr-onnxruntime`"
        )
    else:
        add("OK", "onnxruntime", "已安装")
    return spec


def model_dirs(spec):
    dirs = []
    if spec is not None and spec.origin:
        dirs.append(Path(spec.origin).parent / "models")
    home = Path.home()
    dirs.append(home / ".cache" / "rapidocr")
    dirs.append(home / ".rapidocr")
    return dirs


def check_models(spec):
    """返回 True 表示模型已就绪，False 表示需要联网首次下载。"""
    found = []
    for d in model_dirs(spec):
        if d.is_dir():
            onnx_files = list(d.rglob("*.onnx"))
            if onnx_files:
                found.append((d, onnx_files))
    if found:
        d, files = found[0]
        add("OK", "OCR 模型", "已就绪：%s（%d 个 .onnx）" % (d, len(files)))
        return True
    add("WARN", "OCR 模型", "未找到 .onnx 模型文件，首次识别会自动下载")
    return False


def probe_network():
    for host, port in PROBE_HOSTS:
        try:
            with socket.create_connection((host, port), timeout=3):
                return host
        except OSError:
            continue
    return None


def check_network(models_ready):
    if models_ready:
        add("OK", "首次下载网络", "模型已就绪，本次无需联网")
        return
    host = probe_network()
    if host:
        add("WARN", "首次下载网络", "可连接 %s，首次识别会下载模型" % host)
        NEXT_STEPS.append(
            "保持网络畅通后先跑一次 `ocr_image.py` 完成模型下载；"
            "首次运行无输出 30–60 秒属正常"
        )
    else:
        add("FAIL", "首次下载网络", "无法连接 %s 中任一主机" % " / ".join(h for h, _ in PROBE_HOSTS))
        NEXT_STEPS.append(
            "离线环境无法首次下载模型：先在有网机器跑一次完成下载，"
            "再把模型目录拷到目标机，或改用其他文字提取方案"
        )


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    print("local-image-ocr 环境自检")
    print("=" * 46)
    check_python()
    spec = check_rapidocr()
    models_ready = check_models(spec)
    check_network(models_ready)

    for level, title, detail in RESULTS:
        print("  [%-4s] %-22s %s" % (level, title, detail))

    print("=" * 46)
    failed = any(level == "FAIL" for level, _, _ in RESULTS)
    if failed:
        print("结论：存在必须修复的问题，先按下面处理，不要继续 OCR。")
        for i, step in enumerate(NEXT_STEPS, 1):
            print("  %d. %s" % (i, step))
        return 1
    if NEXT_STEPS:
        print("结论：可以继续 OCR，但注意首次运行的下载步骤。")
        for i, step in enumerate(NEXT_STEPS, 1):
            print("  %d. %s" % (i, step))
        return 0
    print("结论：环境就绪，可以直接 OCR。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
