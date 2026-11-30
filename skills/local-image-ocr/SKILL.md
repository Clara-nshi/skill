---
name: local-image-ocr
description: 本机离线 OCR：当用户发截图/照片而当前模型不支持读图时，用 rapidocr-onnxruntime 把图里的文字（尤其中文表格、终端输出、命令、报错）提取出来，并按行列还原版式。触发场景：「Read 报 Current model ... does not support reading images」「这是什么命令/这段报错什么意思」「帮我看看这张截图」「图片里的表格转文字」「kubectl get 的输出是什么」。含坐标换算坑（OCR 坐标属于缩放后图像）、窄列表头粘连、低置信度值必须放大复核、OCR 结果不能直接当事实来源等实证经验。
agent_created: true
---

# 本机离线 OCR（截图转文字）

## 适用场景

- **用户发来截图，而读图能力不可用**（客户端返回 `Current model (...) does not support reading images` 或同类报错）
  ⇒ 当前主模型无视觉能力。**不要反复重试读图，也不要回复「我看不到图」** —— 走本技能。
- 要求识别：终端 / kubectl / docker 输出、报错栈、命令、配置片段、表格、聊天记录截图。
- 需要把图里的表格转成 markdown 再分析。

## 🔴 第一原则：OCR 是**有噪声的观测**，不是事实来源

本技能只能提供「候选文本」。**凡结论依赖具体数值、名字、标识符的，必须交叉验证后再讲给用户**：

1. 放大局部重新 OCR（见下「复核」）；
2. 或用 `WebSearch` / 实际执行命令验证（本次用 istio 文档验证了 `vs` 短名与表头列序）；
3. 无法验证的，明确标注「此处识别置信度低，请确认」。

**反面教材（本技能诞生时踩过）**：直接拿整图 OCR 的排序结果当表格交付，是不够的；
`7h41m` / `105m` 一度被怀疑读错，放大 5x 复核后才确认是真值。

## 环境与安装（首次使用跑一次）

- 解释器：任意 **Python 3.9+**；建议在技能目录下建独立 venv：`python3 -m venv .venv`。
- 库：`rapidocr-onnxruntime`（纯 onnx，不需要 torch，中英文都可用）。
- **不要装 tesseract 当兜底**：本技能的脚本只走 rapidocr；tesseract 对中文表格效果更差。

首次安装（约 3–4 分钟；首次识别会自动下载 onnx 模型，需联网）：

```bash
python3 -m venv .venv
# Windows: .venv\Scripts\python.exe；macOS/Linux: .venv/bin/python
python3 -m pip install rapidocr-onnxruntime
```

装完依赖**先跑自检，不要直接识别**：

```bash
# 必须用装依赖的那个解释器（Windows: .venv\Scripts\python.exe；macOS/Linux: .venv/bin/python）
.venv/bin/python -B <本技能目录>/scripts/doctor.py
```

自检依次检查：Python 版本、`rapidocr-onnxruntime` / `onnxruntime` 是否可导入、模型文件是否就绪、首次下载所需网络，并输出明确的下一步命令。**只要 doctor 返回 FAIL，就不要继续 OCR**——先按输出的下一步修好再重跑；否则「依赖缺失 / 模型没下载」会伪装成 OCR 的 `(no text detected)`，让人误判成图片没文字。

## 用法

```bash
# 用安装时创建的 venv 解释器（Windows: .venv\Scripts\python.exe；macOS/Linux: .venv/bin/python）
PY=.venv/bin/python
# 若你的 shell 报 head: command not found，再补 export PATH="/usr/bin:/bin:$PATH"
"$PY" <本技能目录>/scripts/ocr_image.py "D:/path/to/image.jpg"
```

脚本输出每行 `y x | 文本   [置信度]`，已按版面（先 y 后 x）排序，便于还原表格。

### 极扁横条截图：先切块，再 OCR（`slice_banner.py`）

对**宽而极扁**的截图（平台活动流、通知条、单行状态栏等，如 1547×83），整图 OCR **必定返回空**，
连整图 2x/4x/8x 放大、反色、对比度拉伸、二值化**全部无效**（2026-09-30 实测 6 种预处理皆空）。
必须先把内容横向切块再放大：

```bash
PY=python3                                   # 或你的 venv 解释器
SK="<本技能目录>"
# ① 切块（自动合成白底 + 剔除边框行/列 + 按 x 间隔分块 + 6x 放大）
"$PY" "$SK/scripts/slice_banner.py" "D:/path/to/banner.png" --out "D:/tmp/_slices"
# ② 逐块 OCR
for f in D:/tmp/_slices/blk*.png; do "$PY" "$SK/scripts/ocr_image.py" "$f" --min-conf 0.3; done
# ③ 用完清掉
rm -rf D:/tmp/_slices
```

输出每行 `y x | 文本   [置信度]`，已按版面（先 y 后 x）排序，便于还原表格。

### 复核参数

| 需求 | 参数 |
|---|---|
| 整图（**首选**） | （无） |
| 放大 2x（小字首选，**性价比最高**） | `--scale 2` |
| 只裁某区域 | `--crop x1,y1,x2,y2`（**原图坐标**；纵向务必留足整行高度） |
| 只想切出某一列 | `--crop <该列x起>,<表格y起>,<该列x止>,<表格y止>`，**上下各多留 6–10px** |
| 过滤低置信 | `--min-conf 0.7` |

**标准复核循环**：整图 2x → 找 `conf < 0.7` 或语义可疑的行 → **优先加放大倍数**，
仍不对再按【列】裁（留足行高）复核 → 对齐两次数值。

## 坑

1. 🔴 **坐标换算**：OCR 返回的坐标属于**缩放后的图**。要按原图坐标裁剪，必须 `÷ scale`。
   犯错的典型表现：`PIL.Image.crop()` 抛 `ValueError: Coordinate 'right' is less than 'left'`
   （把放大图坐标当原图坐标，右边界算超了）。本脚本已自动做 `÷scale + crop偏移` 换算，直接用即可。
2. 🔴 **窄列会粘连，但「裁剪」不是万灵药 —— 裁错方向会更糟（实测反例，勿凭直觉）**：
   整图 OCR 时表头 `NAME GATEWAYS HOSTS AGE` 会被读成 `NAMEGATEWAYSHOSTSAGE`。
   直觉会想「切开重读」，但**按行裁成扁条反而更差**：对同一张图，裁出表头那 28px 高的一条
   再 6x 放大，结果**仍然粘连**（`NAMEGATEWAYSHOSTSAGE`，置信度反而升到 0.87）；
   而**整图 2x 放大却成功分成 `NAME` / `GATEWAYS` / `HOSTS` / `AGE` 四段**（0.77–0.81）。
   - ⇒ 规律：**裁「列」= 横向收窄 + 纵向必须留足整行高度**；纵向切得太紧会让多列并成一行。
   - 优先级：**① 整图 2x** → ② 按【列】裁（保留完整行高，上下各留 6–10px）→ ③ 才考虑其他。
   - ⚠️ 另一个反例：把命令行长条按 y 裁得过紧，`k get vs -n sit` 会**丢掉 `-`**（读成 `k get vs n sit`）。
     裁剪边界压住字符伸缩部就会这样 —— **宁可多留，不可切紧**。
3. **低置信度必须复核**，但**低置信 ≠ 一定错**：`7h41m`(0.83)、`105m`(0.74) 复核后均为真值；
   反过来 `NAME`(0.79) 那种粘连才是真错。判据是「语义是否自洽」，不是分数高低。
4. 🔴 **超扁「横条」截图（如平台活动流/通知条）整图 OCR 必定返回空 ⇒ 必须先做像素级切块，而不是整图放大**（2026-09-30 实测）
   - 样本：1547×83 的活动流水条（浅底 #FCFCFC + 深字），文字高度仅约 **8px**。
     整图 OCR、整图 2x/3x、整图反色/对比度拉伸/Otsu 二值化 —— **6 种预处理全部 `(no text detected)`**。
     `--scale 4/8` 的**行带**（整条 x 全宽）同样失败。
   - **成功路径（按序做，脚本见下方）**：
     ```python
     # ① RGBA 合成白底（否则 alpha 干扰）
     bg = Image.new("RGBA", im.size, (255,255,255,255)); bg.alpha_composite(im); rgb = bg.convert("RGB")
     # ② 非白掩码定位文字区
     mask = np.array(rgb).astype(int).mean(axis=2) < 235
     # ③ 剔除「整行/整列填充」的边框像素（关键！否则边框会把内容并成一块）
     row_counts = mask.sum(axis=1); border_rows = [y for y in range(H) if row_counts[y] > W*0.8]
     col_counts = mask.sum(axis=0); border_cols = [x for x in range(W) if col_counts[x] > H*0.8]
     # ④ 按 x 间隔 > 12px 把内容切成若干块
     # ⑤ 逐块 6x LANCZOS 放大后 OCR  ← 这一步才出结果
     ```
   - ⇒ **规律：「整图放大」对横条无效，必须先把内容横向切成块、再逐块放大**。
     这与第 2 条（按【列】裁要留足行高）不冲突：这里切的是**行内的块**，块内仍保留完整行高。
   - ⚠️ 别在"整图放大"上反复试参数（本次白试 6 轮）；**连续 2 次整图失败就立刻转像素定位**。
5. **读图调用对图片会直接失败**（当前模型无视觉）⇒ 别在图片上浪费读图调用；本技能就是替代路径。
6. **Windows 侧程序（python.exe / curl.exe / node.exe）路径建议写 `D:/…`**，部分 shell 会把 `/d/…` 解析成 `c:\d\…` 而报找不到文件。
7. **若 `head`/`tail`/`ls` 报 command not found**（部分 Windows + Git Bash 环境），先 `export PATH="/usr/bin:/bin:$PATH"`。
8. **临时文件不要用 MSYS `/tmp`**（≠ Windows `D:/tmp`）：跨工具传文件请落到 workspace 的 Windows 原生路径。
9. **用完清理**：中间产物（放大图、裁剪图）不要留在用户 workspace，`rm -f` 掉。
10. 含**反引号 / 复杂正则**的 Python 代码**不要内联 `python -c`**（bash 会吃掉内容），一律先 Write 成 `.py` 文件再执行 —— 本技能的 `scripts/ocr_image.py` 就是为此存在。

## 与视觉能力的区分

- 本技能只做 **文字提取**，不做图像内容理解（颜色、布局美感、人脸、风景）。
- 若任务本质是「看懂画面」而非「读出文字」，直接说明模型限制，不要用 OCR 结果硬凑。

## 相关

- 把「当前模型读不了图片 ⇒ 用 OCR 兜底」这条经验记到你自己的项目记忆文件里，
  下次遇到同类报错可直接触发本技能（无需重新推理）。
