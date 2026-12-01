# 工程实践手册：模型调用、结构化输出与日志

这份文档面向要接入大模型、并且需要长期维护的服务。它讲的是**具体怎么做**：
关键参数取多少、出错时先看什么、代码写成什么样、哪些坑已经踩过以及怎么处置。

参数是起点，不是标准。换模型、换厂商、换流量规模时，要重新测一遍再定值。
判断原则只保留一页速查（见第 5 节），正文以可操作做法为主。

---

## 1. AI API 调用

### 1.1 所有模型调用收口到一个入口

**问题**：每个模块各自创建模型、各自设超时和重试，配置改一处漏三处；
SDK 自带重试和业务层重试叠加，一次失败实际发出九次请求。

**做法**：用工厂统一创建，按「模型 + 温度 + 是否流式」缓存实例，并关掉 SDK 层重试。

```python
class LLMFactory:
    _instances = {}

    @classmethod
    def get_llm(cls, agent_type, temperature=0.0, streaming=False):
        model = ROUTING[agent_type]                     # 业务类型 -> 模型名
        key = f"{model}_{temperature}_{streaming}"      # 流式与非流式分开缓存
        if key not in cls._instances:
            cls._instances[key] = init_chat_model(
                model=model,
                model_provider="openai",
                api_key=settings.api_key,
                base_url=settings.base_url,
                temperature=temperature,
                streaming=streaming,
                max_retries=0,                          # 重试只在一处做
                http_async_client=HTTP_CLIENT,
            )
        return cls._instances[key]
```

要点：

- 缓存键必须包含 `streaming`。流式和非流式共用实例，会出现「该流式的没流、该完整的被切块」。
- 模型层 `max_retries=0`，把重试权收到业务层，否则重试次数相乘。
- 温度按用途定：评分、抽取、路由用 `0`；出题、对话可用 `0.3~0.7`。
- 未知 `agent_type` 直接抛错，不要静默用默认模型。

### 1.2 超时要分层，不要只设一个总超时

**问题**：只设一个 120 秒总超时，连接阶段卡住时用户要等两分钟；
只设连接超时，模型生成到一半挂起，请求永远不返回。

**做法**：连接超时、请求总超时、单次业务尝试超时分开设。

```python
HTTP_CLIENT = httpx.AsyncClient(
    trust_env=False,                                   # 忽略系统代理
    timeout=httpx.Timeout(120.0, connect=15.0),        # 总超时 120s，连接 15s
)
```

| 层级 | 建议值 | 作用 |
|---|---|---|
| 建立连接 | 15s | 代理、DNS、TLS 问题快速暴露 |
| 单次 HTTP 请求 | 120s | 给长生成留余量 |
| 单次业务尝试 | 30s | 包一层 `asyncio.wait_for`，到点即失败进入重试 |

**真实坑：系统代理导致 TLS 握手失败。**
现象是本地能访问网页，程序却报代理连接失败或 TLS 错误。
处置：HTTP 客户端设 `trust_env=False`，绕过系统代理和环境变量；同时保留 15 秒连接超时，
避免「绕过代理后连不上」变成无限等待。

### 1.3 重试只对可重试错误生效

**问题**：所有异常都重试，参数错误、鉴权失败也重试三次；
真正该快速失败的问题被拖慢，日志里同一错误刷屏。

**做法**：先分类，再决定重试。

| 现象 | 是否重试 | 处置 |
|---|---|---|
| 连接超时、读超时、连接重置 | 是 | 退避后重试 |
| 429 限流 | 是 | 优先按 `Retry-After` 等待；没有该头再用固定退避 |
| 5xx | 是 | 退避后重试 |
| 400 参数错误、422 校验失败 | 否 | 立即失败，修请求 |
| 401 / 403 | 否 | 立即失败，检查凭据与授权 |
| 404 模型或接口不存在 | 否 | 立即失败，检查配置 |
| JSON 解析失败、schema 不符 | 有限次 | 见第 2 节，最多修复一次 |
| 业务输入非法 | 否 | 立即失败，提示用户 |

```python
RETRYABLE = (TimeoutError, ConnectionError, LLMAPIError)
NON_RETRYABLE = (InvalidInputError, AuthenticationError)
MAX_RETRIES = 2
RETRY_DELAYS = [1.0, 3.0]
TIMEOUT_PER_ATTEMPT = 30.0

async def call_with_retry(func, *args, **kwargs):
    last_error = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            return await asyncio.wait_for(
                func(*args, **kwargs), timeout=TIMEOUT_PER_ATTEMPT
            )
        except NON_RETRYABLE:
            raise
        except Exception as e:
            last_error = e
            if attempt == MAX_RETRIES:
                break
            await asyncio.sleep(RETRY_DELAYS[attempt])
    raise last_error
```

参数解释：

- 最多 2 次重试，加首次共 3 次；单次 30 秒，最坏约 94 秒（含 1s、3s 等待）。
- 固定退避适合「短暂抖动」；流量大、限流频繁时改成指数退避并加抖动。
- 重试日志必须带 `attempt`、`max_retries`、`delay`、`error`，否则事后无法判断重试是否生效。

### 1.4 重试之上要有降级，降级结果必须可识别

**问题**：重试三次仍失败就直接抛错，用户看到 500；
或者降级悄悄返回一个「看起来正常」的结果，质量下降没人知道。

**做法**：三层处理，每层职责单一。

| 层级 | 触发条件 | 输出 |
|---|---|---|
| 第一层：重试 | 可重试异常 | 正常结果 |
| 第二层：业务降级 | 重试耗尽 | 简化结果 + `fallback_used=True` |
| 第三层：系统兜底 | 降级也失败 | 友好提示 + `system_fallback=True` |

```python
async def handle_with_fallback(func, fallback, *args, **kwargs):
    try:
        return await call_with_retry(func, *args, **kwargs)
    except Exception:
        try:
            return {**await fallback(), "fallback_used": True}
        except Exception:
            return {
                "fallback_used": True,
                "system_fallback": True,
                "content": "服务暂时不可用，请稍后再试。",
            }
```

降级不是随便返回一句话，要满足三个条件：

- 结构与非降级结果一致，后续节点不用改代码。
- 带可查询标记，例如 `fallback_used`、`needs_review`、`confidence=0`。
- 日志记录降级原因与层级，便于统计「有多少请求在带病运行」。

真实例子：检索不可用时跳过检索直接回答并标注；自动评分失败时给 0 分、置信度 0、
标记人工复核；系统兜底永远返回一句可展示的话，保证调用方一定拿到合法结构。

### 1.5 并发要分组，失败要隔离

**问题**：几十条数据一次性 `gather`，触发限流后整批失败；
串行又太慢，批量任务跑不完。

**做法**：组内并发、组间顺序，并给每条结果独立处理失败。

```python
GROUP_SIZE = 3

async def run_in_groups(items, worker):
    results = []
    for i in range(0, len(items), GROUP_SIZE):
        group = items[i:i + GROUP_SIZE]
        group_results = await asyncio.gather(
            *[worker(item) for item in group],
            return_exceptions=True,          # 单条失败不炸整组
        )
        for item, result in zip(group, group_results):
            if isinstance(result, Exception):
                results.append({
                    "item": item,
                    "score": 0,
                    "confidence": 0.0,
                    "needs_review": True,    # 失败项交给人工
                    "error": str(result),
                })
            else:
                results.append(result)
    return results
```

参数与边界：

- 组大小 3~5 是常见起点；有限流时按厂商配额下调。
- 组内并发数固定，组间串行，总量可控，失败范围可控。
- 大批量离线任务可用信号量限流，例如 `asyncio.Semaphore(5)`；
  进入 `async with sem` 再发请求，数字按「每秒允许请求数 × 平均耗时」估算。
- 聚合阶段明确「部分成功」怎么算：是整体成功、部分成功，还是必须人工介入。

### 1.6 流式与非流式要按场景选

| 场景 | 模式 | 原因 |
|---|---|---|
| 对话、问答、需要打字机效果 | 流式 | 首字延迟低，用户感知快 |
| 评分、抽取、路由、结构化输出 | 非流式 | 需要完整结果才能解析 |
| 批量后台任务 | 非流式 | 无需实时展示，便于统一重试 |

注意：

- 流式接口不要把增量片段直接 `json.loads`，JSON 只有收完才完整。
- 流式链路要有「首包超时」和「空闲超时」，不能只靠总超时。
- 流式和非流式必须是两个实例或至少两个缓存键，否则配置互相污染。

### 1.7 成本与 token 控制

按收益从高到低做：

1. **规则前置**：打招呼、致谢、固定问答等确定性场景直接模板回复，不调模型。
   这类请求占比往往不低，省下的是纯利润。
2. **输入截断**：长文档只传相关片段；全文参考限制在 8000 字以内；
   简历、工单等单条输入限制在 3000 字左右；用户单轮回答截到 800 字。
3. **历史压缩**：只带最近 5 轮对话；超过阈值时生成摘要，后续注入摘要而不是全文。
4. **输出上限**：设置 `max_tokens`，防止模型长篇发挥；评分、分类类任务给紧上限。
5. **调试开关**：提供「跳过模型调用」的开关，调试流程时不消耗配额。
6. **日志计量**：每次调用记录输入字符数、输出字符数、耗时、模型名；
   没有计量就无法定位成本异常。

字符截断只是粗控。能拿到 token 计数时，以 token 为准，并把「截断发生」记进日志。

---

## 2. 结构化输出（JSON）失败处置

### 2.1 优先让模型按 schema 输出

**问题**：让模型「返回 JSON」，它可能加解释、加代码围栏、少字段、字段类型不对。

**做法**：能用结构化输出接口就不要手写 JSON 提示词。

```python
async def extract_structured(llm, messages):
    structured_llm = llm.with_structured_output(
        OutputSchema,
        method="function_calling",   # 兼容性更好
        strict=True,                 # 要求严格按 schema
    )
    return await structured_llm.ainvoke(messages)
```

要点：

- 有些厂商不支持 `json_schema` 模式，`function_calling` 是更稳的兼容路径。
- schema 的字段 `description` 就是给模型的指令，写清含义、格式、取值范围。
- 顶层尽量是对象而不是裸列表；列表包一层 `{"items": [...]}`，兼容性更好。
- 温度设 `0`，减少字段漂移。
- 仍然要按 2.2、2.3 做防御，不能假设「绑定了 schema 就一定成功」。

### 2.2 拿到文本时，先剥壳再解析

**真实坑：模型把 JSON 包在代码围栏里。**
返回内容形如「三个反引号 + json + JSON + 三个反引号」，直接 `json.loads` 必失败。

```python
FENCE = "`" * 3

def extract_json_text(text: str) -> str:
    text = (text or "").strip()
    if FENCE in text:
        parts = text.split(FENCE)
        for part in parts:
            part = part.strip()
            if part.lower().startswith("json"):
                part = part[4:].strip()
            if part.startswith("{") or part.startswith("["):
                text = part
                break
    start = min(
        [i for i in (text.find("{"), text.find("[")) if i >= 0],
        default=-1,
    )
    if start > 0:
        text = text[start:]
    return text.strip()
```

边界：

- 先找 `{` 或 `[` 的起点，再截到最后一个 `}` 或 `]`，可以去掉前后的解释文字。
- 不要用正则贪婪匹配整个字符串；嵌套对象会被截坏。
- 剥壳只解决「格式外壳」，字段问题仍要靠 2.3 的校验。

### 2.3 解析之后必须校验

**问题**：`json.loads` 成功不代表数据可用；字段缺失、类型错误、枚举越界、
分数超出满分，都会在后续节点炸掉。

```python
VALID_LABELS = {"qa", "exam", "resume", "interview", "multi_agent", "clarify"}

try:
    data = json.loads(extract_json_text(raw))
except (json.JSONDecodeError, TypeError):
    data = {}

label = str(data.get("label", "qa")).strip().lower()
if label not in VALID_LABELS:
    label = "qa"                                  # 枚举越界 -> 安全默认值

score = int(data.get("score", 0))
score = max(0, min(score, full_score))            # 数值夹紧到合法区间

items = [x for x in data.get("items", []) if isinstance(x, dict) and x.get("content")]
```

校验清单：

- 必填字段缺失：给安全默认值，同时记 `missing_fields`。
- 类型不符：先尝试转换，失败按缺失处理。
- 枚举值越界：落到默认分支，并记录原始值。
- 数值越界：夹紧到区间，不要信任模型给的分数。
- 列表元素非法：跳过该元素，保留其余可用结果。
- 顶层不是对象：直接判定解析失败，进入降级。

### 2.4 校验失败后的三条路

| 情况 | 处置 | 结果标记 |
|---|---|---|
| 格式可修（围栏、前后缀、字段小错） | 剥壳、补默认值、夹紧 | 正常返回 |
| 修复后仍不合 schema | 把错误回灌模型，最多再试一次 | `repair_attempt=1` |
| 仍失败或调用异常 | 返回保守默认值 | `fallback_used`、`needs_review` |

把校验错误回灌的重试写法：

```python
async def parse_with_repair(llm, messages, schema, max_repair=1):
    raw = (await llm.ainvoke(messages)).text
    for attempt in range(max_repair + 1):
        try:
            return schema.model_validate_json(extract_json_text(raw))
        except Exception as e:
            if attempt == max_repair:
                break
            raw = (await llm.ainvoke(messages + [
                HumanMessage(content=(
                    f"上次输出不符合要求：{e}\n"
                    "请只输出合法 JSON，不要解释，不要代码围栏。"
                ))
            ])).text
    return None
```

注意：这是「推荐闭环」，不是无限重试。最多补一次，再失败就走降级，
否则会把一次格式问题放大成多次计费。

### 2.5 输出被截断要单独识别

**现象**：JSON 在字符串中间结束、括号不配对，或解析报 `Unterminated string`。
根因通常不是模型「不会写 JSON」，而是输出达到长度上限。

处置顺序：

1. 看响应里的结束原因是否为 `length` / `max_tokens`。
2. 提高输出上限，或把任务拆小（分批抽取、分段总结）。
3. 要求模型「只输出必要字段」；字段太多时先出提纲，再逐段补全。
4. 不要对截断内容做「自动补括号」后继续用，补出来的数据不可信。

### 2.6 降级必须带标记

| 失败点 | 降级结果 | 标记 |
|---|---|---|
| 题目列表解析失败 | 空列表，改用数据库题库 | `source=db` |
| 评分 JSON 解析失败 | 0 分、置信度 0 | `needs_review=True` |
| 报告结构返回空 | 保守默认结构 | `fallback_used=True` |
| 路由 JSON 非法 | 默认走通用问答 | `fallback="qa"` |

日志至少记录：`event=parse.failed`、`error`、`raw_length`、`raw_head`（前 200 字）。
不要把整段原始输出默认打进日志，可能含用户隐私。

---

## 3. 日志设计

### 3.1 一条日志 = 一个事件名 + 键值对

**问题**：日志是拼接字符串，排障时只能靠关键词猜；
同一事件不同模块写法不同，无法聚合统计。

**做法**：统一写成 `事件名 | key=value`，事件名用「领域.动作.结果」。

```python
logger.info("llm.call_finished", model="chat", attempt=1, duration_ms=840, parse_ok=True)
logger.warning("llm.call_failed", model="chat", attempt=2, error_type="TimeoutError")
logger.info("fallback.used", reason="retrieval_unavailable", level="agent")
```

输出示例：

```text
2026-01-01 10:00:00 [INFO] app.qa: llm.call_finished | model='chat' attempt=1 duration_ms=840 parse_ok=True
```

事件名建议：

- `llm.call_started` / `llm.call_finished` / `llm.call_failed`
- `retry.attempt_failed` / `retry.succeeded` / `retry.exhausted`
- `fallback.used` / `fallback.failed` / `fallback.system`
- `parse.failed` / `schema.invalid`

### 3.2 级别要能指导动作

| 级别 | 用在哪 | 例子 |
|---|---|---|
| DEBUG | 只在本地或排障时开 | 完整提示词、原始响应、逐条中间结果 |
| INFO | 正常关键节点 | 请求开始结束、模型初始化、降级成功 |
| WARNING | 可恢复异常 | 单次调用失败、重试、单条数据失败 |
| ERROR | 请求级失败 | 重试耗尽、解析失败、降级也失败 |
| CRITICAL | 进程级故障 | 配置缺失、依赖不可用、启动失败 |

落地方式：

- 控制台 `INFO`，文件 `DEBUG`；文件保留更细的信息供事后追。
- 全局只配置一次；重复调用配置函数时用 `force=True` 覆盖。
- 第三方库噪音压到 `WARNING`：数据库引擎、HTTP 客户端、底层连接库。
- 生产默认 `INFO`，排障时临时开 `DEBUG`，不要长期全量 `DEBUG`。

### 3.3 必备字段

| 字段 | 作用 |
|---|---|
| `ts` | 时间，统一时区 |
| `level` | 级别 |
| `module` | 哪个模块打的 |
| `event` | 事件名，可聚合 |
| `request_id` | 一次请求的唯一标识，跨模块透传 |
| `session_id` | 多轮会话标识，和 request_id 分开 |
| `agent_type` / `stage` | 哪条业务链路、哪个阶段 |
| `attempt` | 第几次尝试 |
| `duration_ms` | 阶段耗时 |
| `error_type` / `error` | 异常类型与消息 |
| `fallback_used` | 是否走了降级 |

`request_id` 从入口生成或读取请求头，放进上下文变量，日志格式化时自动带上。
只有 `session_id` 不够：同一个会话里多次请求无法区分，排障时会把不同请求的日志混在一起。

### 3.4 一次模型调用要记什么

最少记这些：

```text
event=llm.call_finished
model, temperature, streaming,
input_chars, max_tokens,
attempt, duration_ms,
finish_reason, parse_ok,
fallback_used
```

默认**不要**记完整提示词和完整响应。需要时用 DEBUG 级别记前 200 字，或记哈希与长度。
这样才能回答：这次用的是哪个模型、第几次尝试、是超时还是限流、解析有没有成功、有没有降级。

### 3.5 异常日志

- 记录 `error_type` 和 `error`，不要只记一句「调用失败」。
- 需要堆栈时传 `exc_info=True`，不要手动 `traceback.print_exc()`。
- 不要 `except Exception: pass`；要么重试，要么降级，要么上抛。
- 捕获后重新抛出时保留原始异常，不要丢掉 cause。
- 一次失败只在一个地方记 ERROR，避免同一异常在每层各记一遍。

### 3.6 脱敏

日志里不能出现：

- API Key、访问凭据、Cookie、Authorization 头。
- 完整手机号、邮箱、身份证号、住址等个人信息。
- 完整用户输入与模型输出（默认不记，DEBUG 也只记截断片段）。

```python
def mask(value: str, keep: int = 4) -> str:
    if not value:
        return ""
    if len(value) <= keep * 2:
        return "*" * len(value)
    return value[:keep] + "*" * (len(value) - keep * 2) + value[-keep:]
```

配置打印也要脱敏：启动时打印配置摘要，只显示「已配置 / 未配置」，
不要打印值。异常信息里如果带 URL 凭据，先清洗再记录。

### 3.7 排障最小闭环

给定一个 `request_id`，应该能回答：

1. 请求在哪个阶段耗时最长？
2. 模型调了几次，每次多久，失败原因是什么？
3. 是重试后成功、降级成功，还是系统兜底？
4. 结构化输出是否解析成功，失败在解析还是校验？
5. 最终返回给用户的是正常结果还是降级结果？

答不上来，说明日志字段还不够，不要先怀疑模型。

---

## 4. 上线前检查清单

**模型调用**

- [ ] 所有调用走统一入口，没有散落的模型初始化。
- [ ] 连接超时、请求超时、单次尝试超时都已设置。
- [ ] 重试只对可重试异常生效，且只在一层重试。
- [ ] 降级结果结构一致，并带 `fallback_used` 或 `needs_review`。
- [ ] 批量调用有分组或信号量限流，单条失败不影响整批。
- [ ] 流式与非流式实例分开缓存。
- [ ] 输入截断、历史压缩、输出上限都有明确值。

**结构化输出**

- [ ] 优先使用 schema 绑定，字段描述写清楚。
- [ ] 解析前剥代码围栏与前后缀文字。
- [ ] 解析后校验必填、类型、枚举、数值范围。
- [ ] 修复重试最多一次，失败有保守默认值。
- [ ] 截断能识别，不把截断当普通格式错误。
- [ ] 降级有标记，日志能看出是解析失败还是调用失败。

**日志**

- [ ] 使用事件名 + 键值对，能按事件聚合。
- [ ] 请求入口有 `request_id`，跨模块透传。
- [ ] 模型调用记录模型、尝试次数、耗时、结束原因、解析结果。
- [ ] 异常带类型与堆栈，没有静默吞异常。
- [ ] 凭据与个人信息已脱敏。
- [ ] 生产级别为 `INFO`，第三方噪音已压低。

---

## 5. 原则速查

具体做法背后是几条判断原则。这里只做索引，展开看对应章节。

| 原则 | 一句话 | 对应做法 |
|---|---|---|
| 先可观测，再优化 | 没有 request_id 和阶段耗时，排障只能猜 | 3.3、3.4、3.7 |
| 契约先行 | 正常结果与降级结果必须同结构 | 1.4、2.6 |
| 失败分类 | 可重试、不可重试、需人工分开处理 | 1.3 |
| 重试有边界 | 次数、间隔、单次超时都要有上限 | 1.2、1.3 |
| 降级有信号 | 走了备用路径必须留下标记 | 1.4、2.6 |
| 并行隔离 | 单条失败不拖垮整批 | 1.5 |
| 幂等与重放 | 重试和重跑不能产生重复副作用 | 1.3、1.4 |
| 人在关键节点 | 低置信度与高风险动作交人工 | 1.4、2.6 |
| 输入决定上限 | 截断、缺失、脏数据要尽早暴露 | 1.7、2.5 |
| 配置外置 | 超时、模型名、开关不写死 | 1.1、1.2 |
| 小步变更 | 一次只改一个参数，留基线对照 | 4 |

原则之间会互相牵制：重试提高成功率，也放大成本与副作用；降级保证可用，也掩盖问题；
截断控制成本，也可能丢关键信息。成熟做法不是全部拉满，而是知道当前取舍并留下证据。

---

## 6. 踩过的坑与处置状态

| 现象 | 处置 | 状态 |
|---|---|---|
| 系统代理导致 TLS 握手失败 | `trust_env=False`，连接超时 15s | 已落地 |
| SDK 重试与业务重试叠加 | 模型层 `max_retries=0` | 已落地 |
| 模型把 JSON 包在代码围栏里 | 剥围栏、截取 `{` / `[` 起始段 | 已落地 |
| JSON 少字段、枚举越界、分数超限 | 默认值、允许列表、数值夹紧 | 已落地 |
| 一次并发几十条触发限流 | 组大小 3、组间顺序；大批量信号量 5 | 已落地 |
| 单条评分失败导致整批失败 | `return_exceptions=True`，失败项标记人工复核 | 已落地 |
| 解析失败后流程崩溃 | 空结果 + 上游兜底；0 分 + 置信度 0 | 已落地 |
| 批量任务无限等待 | 单次 30s 超时 + 最多 2 次重试 | 已落地 |
| 429 未读取 `Retry-After` | 目前统一固定退避 | 只有方向，未细化 |
| JSON 校验失败后把错误回灌修复 | 设计为最多一次 | 只有方案，未形成通用组件 |
| 熔断、失败任务落库、多模型切换 | 作为扩展方向 | 只有方向，未落地 |
| 输出截断识别（结束原因、拆任务） | 已写处置顺序 | 只有方案，未统一接入 |
| 请求级 `request_id` 透传 | 目前只有会话标识 | 未落地 |
| 日志脱敏 | 已写规则与工具函数 | 未统一接入 |
| 精确 token 计量 | 目前按字符截断 | 部分落地 |

优先补前三项「只有方向」的：429 等待策略、请求级标识、脱敏。
它们改动小，但对排障和成本的影响最直接。
