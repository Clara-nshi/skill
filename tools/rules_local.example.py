"""替换规则模板。

`sanitize.py` 从这个模块读取「哪些技能不入库」和「哪些字符串要替换」。
真实的规则含你自己的项目名、内网域名、IP、人名，不适合入库，所以：

    cp tools/rules_local.example.py tools/rules_local.py   # 然后按自己的环境改

`sanitize.py` 只会加载 `rules_local.py`；本文件仅作格式参考，不会被读取。
下面所有值都是编造的示例，不要直接使用。

历史里的旧内容用 `git filter-repo` 处理，规则格式见 `tools/rewrite-rules.example.txt`；
两个文件覆盖同一批类别，但作用域不同：本文件处理工作树，rewrite 规则处理 Git 历史。

模块必须导出 6 个名字：
    EXCLUDE             set[str]             不收录的技能目录名
    RENAME              dict[str, str]       目录名/name 字段的改名映射
    REPLACEMENTS        list[tuple[str,str]] 字面量替换，顺序敏感
    PATH_REGEX          list[tuple[str,str]] 本机绝对路径的正则，必须先于字面量执行
    REGEX_REPLACEMENTS  list[tuple[str,str]] 兜底正则，处理大小写/下划线等变体
    LEAK_PATTERNS       list[tuple[str,str]] 残留扫描，(正则, 类别名)

示例里的 IP 一律用 RFC 5737 文档网段，域名用保留 TLD `.example`，
这样模板本身不会触发 `--check` 的内置扫描。
"""
from __future__ import annotations

# 只服务某个具体公司/项目的流程类技能：脱敏后仍是内部流程，不入库
EXCLUDE: set[str] = {
    "acme-release-train",
    "acme-oncall-runbook",
}

# 入库时想去掉品牌前缀就写在这里（目录名与 frontmatter 的 name 一起改）
RENAME: dict[str, str] = {
    "acme-code-review": "code-review",
}

# 顺序敏感：先具体后笼统。
# 路径与账号名必须排在组件名之前——一旦产品名先被替换，路径前缀就匹配不上了。
REPLACEMENTS: list[tuple[str, str]] = [
    # 1. 本机绝对路径
    (r"D:\work\ws-b", "${WORKSPACE_B}"),
    (r"D:\work\ws-a", "${WORKSPACE}"),
    (r"C:\Users\yourname", "${HOME}"),
    # 2. 邮箱与手机号
    ("alice@acme.example.com", "dev@example.com"),
    ("user@mail.example", "dev@example.com"),
    # 3. 人名 / 账号（右侧留角色位，避免换成另一个真实姓名）
    ("李四", "同事A"),
    ("lisi", "colleague_a"),
    ("your-account-id", "your-name"),
    # 4. 内网域名
    ("git.acme.example.com", "git.example.com"),
    ("registry.acme.example.com", "registry.example.com"),
    # 5. 内网 IP（统一落到文档网段）
    ("198.51.100.20", "203.0.113.10"),
    # 6. 改名映射也当作字面量替换（旧名出现在正文/触发词里时一并改掉）
    *[(old, new) for old, new in RENAME.items()],
    # 7. 组件 / 仓库名（长名在前，避免前缀被短名先吃掉）
    ("acme-server", "sample-server"),
    ("acme-agent", "sample-agent"),
    # 8. 品牌名各种写法
    ("acme", "sample"),
    # 9. 公司 / 内部系统
    ("某某科技", "公司"),
]

# 路径必须先处理：品牌名一旦被替换，${WORKSPACE} 会变成 D:\<workspace>，原路径就再也匹配不上
PATH_REGEX: list[tuple[str, str]] = [
    (r"(?i)(?:[a-zA-Z]:[\\/]|/[a-zA-Z]/)acme-workspace", "${WORKSPACE_B}"),
    (r"(?i)(?:[a-zA-Z]:[\\/]|/[a-zA-Z]/)acme[\w.-]*", "${WORKSPACE}"),
    (r"(?i)[cC]:[\\/]Users[\\/]yourname", "${HOME}"),
]

REGEX_REPLACEMENTS: list[tuple[str, str]] = [
    # 账号
    (r"(?i)your-account-id", "your-name"),
    # 品牌的大小写/下划线变体
    (r"ACME_", "SAMPLE_"),
    (r"(?i)acme", "sample"),
    # 内网域名与网段（目标统一用 .example / RFC 5737，便于模板自身通过扫描）
    (r"([a-z0-9-]+)\.acme\.example", r"\1.example.com"),
    (r"\b192\.168\.\d{1,3}\.\d{1,3}\b", "203.0.113.1"),
    (r"\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b", "198.51.100.1"),
    (r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "192.0.2.1"),
]

# 残留扫描：产物里命中任意一条即视为脱敏失败，非 0 就停下
#
# 除了上面的人名/域名/品牌，还要把「只有你们产品才这么叫」的业务概念加进来。
# 按类别自查，不要只填词：
#   - 架构/集成术语：产品自造的层名、组件名、集成方式
#   - 凭据与授权体系：各类凭据、代理授权、短期凭据
#   - 发布与变更流程：影响评估、变更记录、代码索引
#   - 运行时组件：执行器、控制器、调度器
#   - 通知与文档体系：出站回调、知识库引用
#   - 组织与项目的授权模型：内部角色名、授权层级
# 对应地在 REPLACEMENTS / REGEX_REPLACEMENTS 里给出中性替换，别只拦不改。
LEAK_PATTERNS: list[tuple[str, str]] = [
    (r"(?i)acme", "品牌名"),
    (r"李四|lisi", "人名/账号"),
    (r"某某科技", "公司名"),
    (r"acme\.example", "内网域名"),
    (
        r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
        r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
        r"|192\.168\.\d{1,3}\.\d{1,3})\b",
        "内网 IP",
    ),
    (r"[Cc]:[\\/]Users[\\/]yourname|D:[\\/]acme", "本机路径"),
    (r"(?i)your-project|internal-term", "业务名词"),  # 按你所在组织补充真实的业务名词
]
