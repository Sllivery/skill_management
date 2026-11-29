# skill_management 设计文档

> 状态：**已全部实现并联调通过** · 2026-11-29
>
> 本文是设计基线，实现中如有调整，同步更新本文与 [README](../README.md)。第 12 节的决策没有收到修改意见，均按默认方案执行。当前进度见第 11 节。

## 1. 项目概述

### 1.1 目标

做一个能加载项目内 Skill 的 Agent 应用。后端发现、校验、管理 skill，并把 skill 提供给 GLM 模型；前端展示 skill 列表，并提供与模型的对话框。

### 1.2 功能范围

| 编号 | 端 | 功能点 |
| --- | --- | --- |
| B1 | 后端 | 通过 API Key 接入 GLM 大模型，支持对话 |
| B2 | 后端 | Skill 发现：扫描工程目录下的 skill，解析 frontmatter；格式不对则不加载并报错 |
| B3 | 后端 | Skill 冲突：同名 skill 按优先级决定加载哪一个（公司级 > 团队级 > 个人级） |
| B4 | 后端 | Skill 注入：把所有 skill 的名字和描述注入 prompt，统计 token 占用；skill 超过 200 个时控制长度 |
| B5 | 后端 | Skill 加载：`load_skill(name)` 返回正文；`read_skill_file(name, path)` 读取引用文件，防止路径穿越 |
| B6 | 后端 | 热更新：`/reload` 命令重新加载项目 skill |
| F1 | 前端 | 左侧边栏：skill 卡片列表，悬停展示来源目录、是否被覆盖、token 占用、加载状态 |
| F2 | 前端 | 右侧对话区：与模型对话，每一轮展示加载了哪些 skill |
| F3 | 前端 | `/reload` 命令入口 |

### 1.3 术语

| 术语 | 含义 |
| --- | --- |
| Skill | 一个目录，内含 `SKILL.md`（YAML frontmatter + Markdown 正文），可带引用文件。格式遵循 [Agent Skills 规范](https://agentskills.io/specification) |
| 级别（level） | `company` / `team` / `personal`，由 skill 所在的来源目录决定 |
| 索引（index） | 注入 system prompt 的"skill 名字 + 描述"清单 |
| 正文（body） | `SKILL.md` 中 frontmatter 之后的 Markdown，agent 通过 `load_skill` 按需读取 |
| 快照（snapshot） | 某一时刻全部 skill 的扫描结果；接口与对话都只读快照 |

## 2. 整体架构

```
┌──────────────────────┐            ┌─────────────────────────────┐
│ 前端 Vue 3 + Vite     │   HTTP     │ 后端 FastAPI                 │
│  SkillSidebar        │ ─────────▶ │  /api/skills                 │
│  ChatPanel           │ ◀───────── │  /api/chat (SSE 流式)        │
└──────────────────────┘            │                             │
                                    │  SkillRegistry ── 快照       │
                                    │   Scanner    扫描目录         │
                                    │   Parser     解析并校验       │
                                    │   Resolver   同名优先级       │
                                    │   Index      构建索引/算 token │
                                    │                             │
                                    │  AgentRunner ── 工具循环      │
                                    │   Prompt     system prompt   │
                                    │   Tools      load_skill      │
                                    │              read_skill_file │
                                    │              search_skills   │
                                    └──────────────┬──────────────┘
                                                   │ OpenAI 兼容接口
                                    ┌──────────────▼──────────────┐
                                    │ 智谱 GLM API                  │
                                    └─────────────────────────────┘
```

一轮对话的流程：

```
前端                      后端                                GLM
 │ POST /api/chat          │                                    │
 │────────────────────────▶│ 取 skill 快照，构建 system prompt   │
 │◀─ turn_start ──────────│                                    │
 │                         │────────── 第 1 次请求 ─────────────▶│
 │◀─ tool_call ───────────│                                    │
 │                         │ 执行 load_skill("api-design")       │
 │◀─ skill_loaded ────────│                                    │
 │                         │────────── 第 2 次请求（带工具结果）─▶│
 │◀─ delta … ─────────────│                                    │
 │◀─ usage / turn_end ────│                                    │
```

1. 前端把完整对话历史发到 `POST /api/chat`。
2. 后端读取当前 skill 快照，构建 system prompt（基础指令 + skill 索引）。
3. 模型如果发起工具调用，后端执行工具（读取 skill 正文或文件），把结果回传给模型，循环直到模型给出最终回答。
4. 全程用 SSE 向前端推送进度：工具调用、本轮加载的 skill、文本增量、token 用量。

## 3. 技术选型

| 项 | 选型 | 理由 |
| --- | --- | --- |
| 后端框架 | FastAPI + Uvicorn | 原生 async，SSE 流式返回简单，请求体自动校验，自带接口文档 |
| LLM 接入 | `openai` SDK 指向智谱兼容地址 | 智谱接口兼容 OpenAI 格式（已核对官方文档），流式解析和工具调用拼接由 SDK 处理；通过 `LLMClient` 接口隔离，方便更换模型服务 |
| Agent 循环 | 自实现轻量工具循环 | 逻辑只有十几行，便于控制 token 和事件流，不引入 LangChain 等框架（评估过 deepagents，不采用，见第 14 节） |
| 配置 | pydantic-settings + `.env` | 环境变量与 `.env` 统一管理 |
| YAML 解析 | PyYAML（`safe_load`） | 安全加载，不会实例化任意对象 |
| 后端测试 | pytest + httpx2 | httpx2 同时是 openai SDK 和 FastAPI 测试客户端的依赖，用来模拟上游的 HTTP 响应 |
| 前端 | Vue 3 + Vite + TypeScript + Pinia | Composition API + `<script setup>` |
| 前端依赖 | markdown-it | 渲染模型回复；不引入 UI 组件库，样式自写 |
| 包管理 | pip + requirements.txt；npm | 无需额外安装工具 |

## 4. Skill 定义与数据模型

### 4.1 目录与文件格式

```
skills/
├── company/                  # 公司级
│   ├── code-review/
│   │   └── SKILL.md
│   └── git-commit/
│       └── SKILL.md
├── team/                     # 团队级
│   ├── code-review/          # 与公司级同名，会被覆盖
│   │   └── SKILL.md
│   └── api-design/
│       ├── SKILL.md
│       └── references/
│           └── rest-conventions.md
└── personal/                 # 个人级
    └── …
```

`SKILL.md` 示例：

````markdown
---
name: api-design
description: 设计 REST 接口时使用。给出接口命名、分页、错误码的团队规范。
---

# API 设计规范

…（正文。可引用同目录下的文件，例如 references/rest-conventions.md）
````

来源目录在配置里声明，每个来源绑定一个级别：

```json
[
  { "level": "company",  "path": "skills/company" },
  { "level": "team",     "path": "skills/team" },
  { "level": "personal", "path": "skills/personal" }
]
```

扫描规则：

- 在每个来源目录下**递归**查找 `SKILL.md`，它所在的目录就是 skill 目录，因此支持嵌套的分类目录。
- 跳过隐藏目录（`.` 开头）以及 `node_modules`、`__pycache__`；不跟随目录软链接，避免循环。
- 某个来源目录不存在时记为一条来源级错误，不影响其它来源。

### 4.2 校验规则（格式不对 → 不加载 + 报错）

按顺序检查，遇到第一条失败即停止。报错里的行号是文件里的行号：

| # | 规则 | 报错示例 |
| --- | --- | --- |
| 1 | 文件名必须是 `SKILL.md`，区分大小写 | 文件名必须是 `SKILL.md`（区分大小写），现在是 `skill.md` |
| 2 | 文件可按 UTF-8 读取 | 文件不是 UTF-8 编码 |
| 3 | 首行为 `---`，且后面有闭合的 `---` | frontmatter 没有闭合：缺少结束标记 `---` |
| 4 | frontmatter 非空、是合法 YAML，且为键值映射 | YAML 解析失败：第 3 行第 20 列，mapping values are not allowed here。可能是上一行的字段名后面缺少冒号，或者值里出现了「冒号加空格」；值里有冒号时请把整个值用引号括起来 |
| 5 | `name` 存在 | 缺少必填字段 `name` |
| 6 | `name` 是非空字符串 | `name` 必须是字符串，现在是 int 类型的 `123` |
| 7 | `name` 为 1–64 位，仅小写字母、数字、连字符，连字符不在首尾、也不连续 | `name` 不合法：只能使用小写字母、数字和连字符，长度不超过 64，连字符不能出现在开头、结尾或连续出现 |
| 8 | `name` 与所在目录名一致 | `name`（foo）与所在目录名（bar）不一致 |
| 9 | `description` 存在且是非空字符串 | 缺少必填字段 `description` |
| 10 | `description` 不超过 1024 字符 | `description` 超过 1024 个字符（现在有 1100 个） |
| 11 | 其它字段（`license`、`metadata`、`allowed-tools` 等）忽略 | — |

PyYAML 的报错原文是英文，常见的几种在报错里补了一句中文说明。字段"不存在"和"存在但为空"是两条不同的提示。

校验失败的 skill 不进入索引，也不能被 `load_skill` 加载；错误会出现在侧边栏的"加载失败"分组和 `/reload` 的结果里。

### 4.3 状态

| 状态 | 含义 | 进入索引 | 可被 `load_skill` | 侧边栏表现 |
| --- | --- | --- | --- | --- |
| `ready` | 校验通过，已加载 | 是 | 是 | 正常卡片，在"已加载"分组 |
| `shadowed` | 被更高优先级（或同级先声明）的同名 skill 覆盖 | 否 | 否 | 置灰，在"已覆盖"分组 |
| `error` | 校验失败 | 否 | 否 | 红色边框，在"加载失败"分组，显示报错 |

另外，前端会把当前会话中正文被 agent 读过的 `ready` skill 标记为"正文已加载"。这是会话内的状态，由前端根据每一轮的记录推导，后端不保存会话。

### 4.4 核心数据结构

```python
class Skill(BaseModel):
    name: str
    description: str
    level: Literal["company", "team", "personal"]
    source_dir: str                 # 绝对路径
    body: str                       # 正文，只在后端使用，不下发前端
    files: list[str]                # 引用文件的相对路径，不含 SKILL.md
    status: Literal["ready", "shadowed", "error"]
    overridden_by: str | None       # 被哪个级别覆盖
    overrides: list[str]            # 覆盖了哪些级别
    index_tokens: int               # 在索引中占用的 token
    body_tokens: int                # 正文占用的 token
    error: str | None
    mtime: float

class SkillSnapshot(BaseModel):
    skills: dict[str, Skill]        # name → ready 的 skill
    shadowed: list[Skill]
    errors: list[SkillError]        # {path, level, message}
    index: SkillIndex               # 索引文本、模式、token 数
    loaded_at: datetime
```

## 5. 后端设计

### 5.1 目录结构与配置

```
backend/
├── app/
│   ├── main.py                  # 入口；启动时加载 skill
│   ├── config.py                # 配置项
│   ├── schemas.py               # 请求/响应模型
│   ├── api/
│   │   ├── chat.py              # POST /api/chat（SSE）
│   │   └── skills.py            # GET /api/skills、POST /api/skills/reload
│   ├── skills/
│   │   ├── models.py
│   │   ├── frontmatter.py       # 解析与校验
│   │   ├── scanner.py           # 目录扫描
│   │   ├── registry.py          # 快照、冲突消解、reload
│   │   ├── index.py             # 构建索引（三种模式）
│   │   └── tokens.py            # token 估算
│   └── agent/
│       ├── client.py            # LLMClient 接口与 GLM 实现
│       ├── prompt.py            # system prompt
│       ├── tools.py             # 工具定义与执行
│       └── runner.py            # Agent 循环，产生 SSE 事件
├── tests/
├── scripts/gen_demo_skills.py   # 生成 N 个演示 skill，验证 200+ 场景
├── .env.example
└── requirements.txt
```

| 环境变量 | 说明 | 默认值 |
| --- | --- | --- |
| `GLM_API_KEY` | 智谱 API Key，必填 | — |
| `GLM_BASE_URL` | OpenAI 兼容接口地址；使用 Coding Plan 的 Key 时改为 `https://open.bigmodel.cn/api/coding/paas/v4` | `https://open.bigmodel.cn/api/paas/v4` |
| `GLM_MODEL` | 模型 code | `glm-5.4` |
| `GLM_THINKING` | 思考模式：`enabled` / `disabled` / `default`（不发送该参数） | `enabled` |
| `GLM_MAX_TOKENS` | 模型输出的 token 数上限，留空则不发送该参数 | `65536` |
| `GLM_TEMPERATURE` | 采样温度，取值 0 到 1 | `1.0` |
| `REQUEST_TIMEOUT_SECONDS` | 请求超时时间 | `120` |
| `SKILL_SOURCES` | 来源目录与级别（JSON 数组，见 4.1） | `skills/` 下 company / team / personal 三个目录 |
| `SKILL_INDEX_TOKEN_BUDGET` | 索引 token 预算 | `8000` |
| `SKILL_INDEX_DESC_MAX_CHARS` | 索引中单条 description 的最大字符数 | `200` |
| `SKILL_FILE_MAX_BYTES` | `read_skill_file` 可读文件的大小上限 | `204800` |
| `TOOL_RESULT_MAX_CHARS` | 单次工具返回内容的字符上限 | `20000` |
| `MAX_TOOL_ROUNDS` | 单轮对话最多的工具调用轮数 | `8` |
| `MAX_HISTORY_MESSAGES` | 随请求携带的历史消息条数上限 | `20` |

其中 `TOOL_RESULT_MAX_CHARS`、`MAX_TOOL_ROUNDS`、`SKILL_FILE_MAX_BYTES` 随后续功能实现，目前后端还不读取。

### 5.2 GLM 接入与 Agent 对话（B1）

调用方式：`openai` SDK 配置 `base_url`，`stream=True`。以下事实已于 2026-11-29 对照智谱官方文档核对，并用模拟的响应流验证过解析逻辑；还没有用真实 API Key 联调：

- 接口为 `POST {base_url}/chat/completions`，Bearer 鉴权。
- 流式响应默认在**最后一个数据块**返回 `usage`（`prompt_tokens`、`completion_tokens`）。
- 工具使用 OpenAI 格式的 function 定义；响应里是 `tool_calls[{id, function: {name, arguments}}]`；结果以 `role: tool` + `tool_call_id` 回传。
- 工具调用默认在流中一次性完整返回；实现时仍按 `index` 累加拼接，两种返回方式都兼容。
- `finish_reason` 可能是 `sensitive`（内容安全拦截）、`network_error`、`model_context_window_exceeded`，要转成可读的错误。
- 请求参数：`thinking.type` 默认就是 `enabled`；`temperature` 取值 0 到 1，GLM-5 系列默认 1.0；`max_tokens` 上限 128K。

Agent 循环：

```
snapshot = registry.current()
messages = [system_prompt(snapshot.index)] + history + [user_message]

重复最多 MAX_TOOL_ROUNDS 次:
    result = llm.chat(messages, tools)          # 文本增量边收边以 SSE 转发
    若 result 有 tool_calls:
        记录 assistant(tool_calls)
        逐个执行工具；失败也返回结构化的错误给模型
        追加 tool 消息
        继续
    否则:
        得到最终回答，结束
```

会话保持无状态：前端保存并回传历史（只含 user / assistant 的文本，没有内容的消息不回传）。工具调用的中间消息只在当轮使用，不进入历史。

思考模式默认开启，与接口的默认值一致。开启时，上游流里的 `reasoning_content` 会转成 `reasoning` 事件推给前端，与正文分开存放，界面折叠显示。需要更快的响应可以设置 `GLM_THINKING=disabled`。

工具循环已按上面的流程实现。system prompt 里带着 skill 索引和使用规则，要求模型在任务与某个 skill 匹配时先调用 `load_skill`。没有任何已加载的 skill 时不注册工具，prompt 里也没有 skill 这一段。

错误处理（`code` 是 `error` 事件里的字段）：

| 情况 | 返回给前端的信息 |
| --- | --- |
| 未配置 `GLM_API_KEY` | 开流之前直接返回 HTTP 500，提示在 `backend/.env` 中配置 |
| 401 | `unauthorized`：API Key 无效或已失效 |
| 429 | `rate_limited`：请求过于频繁或额度不足 |
| 400 且上游错误码为 1301 | `content_filtered`：内容触发安全审核 |
| 其它 400 | `bad_request`：附上游返回的说明 |
| 其它非 2xx | `upstream_error`：附 HTTP 状态码和上游说明 |
| 超时 | `timeout`：模型服务响应超时 |
| 连接失败 | `network_error`：无法连接模型服务 |
| `finish_reason = sensitive` | `content_filtered`：内容触发安全审核 |
| `finish_reason = network_error` | `upstream_error`：模型推理异常 |
| `finish_reason = model_context_window_exceeded` | `context_exceeded`：对话超出上下文窗口 |
| 工具轮数达到上限 | `too_many_tool_calls`：本轮调用工具的次数过多，已停止 |

### 5.3 Skill 发现与校验（B2）

```
scan(sources)            → [候选文件]
parse_and_validate(file) → Skill 或 SkillError
```

- 启动时扫描一次，之后只在 `/reload` 时重新扫描。
- 扫描在线程池中执行，不阻塞事件循环；完成后生成新的快照并整体替换，读取方不会看到扫描到一半的状态。
- 启动时没有任何可用 skill 也不报错退出，只是侧边栏为空或显示错误。
- 一个文件只报告第一条不合格的规则，报错文字直接面向写 skill 的人。
- 来源目录不存在时记为一条来源级的失败记录，不影响其它来源。
- 文件名写成 `skill.md` 这类大小写不对的情况会报错。macOS 不区分大小写，不单独处理的话这类文件会被静默忽略。
- 扫描结果会打进日志：已加载、被覆盖、加载失败的个数，以及每条失败的文件路径和原因。

### 5.4 同名冲突与优先级（B3）

1. `name` 相同的 skill 只加载一个：**company > team > personal**。
2. 胜出的标记为 `ready`，其余标记为 `shadowed`，并记录 `overridden_by`。
3. 同一级别出现同名（例如配置了两个团队级目录）时，配置中靠前的来源胜出，另一个同样标记为 `shadowed`，并产生一条"同级存在同名 skill"的告警。
4. 被覆盖的 skill 不进入索引，也不能被 `load_skill` 加载，但会显示在侧边栏的"已覆盖"分组里，方便发现意外的覆盖。

例：`company/code-review`、`team/code-review`、`personal/code-review` 同时存在时，公司级的被加载，它的 `overrides` 为 `["team", "personal"]`；另外两个的 `overridden_by` 为 `company`。

### 5.5 Skill 注入、token 统计与长度控制（B4）

**注入格式**（全量模式，每个 skill 一行，只放名字和描述）：

```
<skills>
- code-review: 审查代码中的缺陷与安全风险，输出结构化评审意见；提交合并请求前使用。
- api-design: 设计 REST 接口时使用，遵循团队接口命名与错误码规范。
</skills>
```

**token 统计**。GLM 的分词器没有公开，本地算不出精确值，因此采用"本地估算 + 真实用量对照"：

- 估算按字符类型分类，系数来自 2026-11-29 对智谱分词接口的实测（模型 `glm-5.3-flash`），可以用 `python -m scripts.calibrate_tokens` 重新验证：

  | 类别 | 折合的 token 数 | 说明 |
  | --- | --- | --- |
  | 汉字、假名、韩文 | 每个字符 0.64 个 | 与官方说的"token 与字数约 1 : 1.6"吻合 |
  | 字母、数字 | 每个字符 0.2 个 | 夹在它们之间的连字符、下划线算作同一类 |
  | 标点、符号 | 每个 1 个 | 单独出现的连字符（例如列表符号）按标点算 |
  | 空格 | 不计 | 通常和相邻的词合并成一个 token |
  | 换行 | 每个 1 个 | |

- 精度：用仓库里的样例对照，纯中文描述偏差 −0.7%，英文标识符 −8.6%，完整的索引文本 −0.9%；一次真实对话的整段 prompt 估算 464、实测 464。
- 最初设想的"汉字 ÷ 1.6 + 其它字符 ÷ 4"没有采用：它把标点和字母混在一起，对索引文本低估 14%。
- 扫描时为每个 skill 算好 `index_tokens`（索引占用，只属于被注入的 skill）和 `body_tokens`（正文占用，解析成功的 skill 都有），悬停卡片时展示。
- 每轮对话同时展示 API 返回的真实 `prompt_tokens`，可以对照估算的偏差。不同模型的分词器可能不同，换模型后建议重新校准。

**长度控制**。skill 很多时，按 token 预算自动降级：

| 模式 | 触发条件 | 注入内容 | 200 个 skill 时 |
| --- | --- | --- | --- |
| 全量 `full` | 索引估算 ≤ 预算 | 全部 skill 的 name + description | 每个 skill 约 30–60 tokens，取决于描述长度 |
| 精简 `compact` | 超出预算，但只算 name 不超 | 仅 name，按级别分组 | 每个 skill 约 3–5 tokens |
| 检索 `retrieval` | 只算 name 仍超出 | 不注入清单 | 0 |

只有一两个 skill 时，精简模式带着级别标签，可能比全量还长；这种情况会直接落到检索模式。

配套措施：

- 正文永远不进入 system prompt，只通过 `load_skill` 按需读取。
- 索引里单条 description 最多保留 200 字符，超出截断并加 `…`；完整描述仍在 `SKILL.md` 里。
- 新增工具 `search_skills(query)`：对 name 和完整 description 做关键词检索（中文按两字一组切分，无外部依赖），返回最相关的前 10 个。精简和检索模式下，system prompt 会明确提示模型"先 `search_skills` 了解用途，再 `load_skill` 读取正文"。没有加载任何 skill 时，三个工具都不注册。
- 侧边栏顶部显示当前索引模式和占用，例如"精简模式 · 1,240 / 8,000 tokens"。

没有选的两种做法：

- **按相关度只注入 Top-K**：需要向量模型，且有漏掉相关 skill 的风险。留作后续扩展。
- **把 description 统一截得很短**：会丢掉"什么时候用"的信息，模型选错 skill 的概率上升。不如明确告诉模型"这里只有名字"。

### 5.6 工具：load_skill 与 read_skill_file（B5）

**`load_skill(name: str)`** 返回 `{name, description, level, source_dir, content, files}`，其中 `content` 是 `SKILL.md` 的正文，`files` 是可读取的引用文件列表。skill 不存在、已被覆盖或校验失败时返回 `{error}`。

**`read_skill_file(name: str, path: str)`** 返回 `{name, path, content}`，`path` 是相对 skill 目录的路径。依次做以下检查，任何一步不通过就拒绝，并把原因作为工具结果返回给模型：

1. `path` 必须是非空字符串，且不含 `\0`。
2. 拒绝绝对路径：以 `/` 或 `\` 开头，或形如 `C:` 的盘符。
3. 按 `/` 和 `\` 切分后，任一段为 `..` 即拒绝；任一段以 `.` 开头（隐藏文件或目录）即拒绝。
4. 与 skill 目录拼接后调用 `resolve()` 展开软链接，结果必须仍在 skill 目录内。这一步兜底拦截软链接指向目录外和各种绕过写法。
5. 必须是已存在的普通文件；大小不超过 `SKILL_FILE_MAX_BYTES`；能按 UTF-8 解码且不含 `\0`（拒绝二进制）。
6. 返回内容超过 `TOOL_RESULT_MAX_CHARS` 时截断并注明。

### 5.7 热更新 /reload（B6）

- 接口 `POST /api/skills/reload`：重新扫描全部来源，返回与 `GET /api/skills` 相同的结构，外加 `changes: {added, removed, updated}`。
- 前端在输入框里识别到 `/reload` 时不作为对话发送，而是调用该接口、刷新侧边栏，并在对话区插入一条系统提示，例如"已重新加载：成功 6 · 覆盖 2 · 失败 2（新增 1 / 移除 0 / 更新 2）"。
- 正在进行的那一轮对话使用发起时的快照，不受影响；下一轮自动使用新的索引。
- 命令做成注册表（名称、说明、处理函数），之后加 `/help`、`/skills` 之类只需注册一项。

## 6. 接口设计

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查 |
| GET | `/api/skills` | 全量 skill 列表（含已覆盖、失败）、告警，以及索引的模式和 token 占用 |
| POST | `/api/skills/reload` | 重新扫描。返回与 `GET /api/skills` 相同的结构，外加 `changes: {added, removed, updated}` |
| POST | `/api/chat` | 对话，SSE 流式返回 |

**`GET /api/skills` 响应示例**

`skills` 按已加载、已覆盖、加载失败排列，各组内按名字排序：

```json
{
  "loaded_at": "2026-11-29T12:32:13.123456",
  "summary": { "ready": 8, "shadowed": 1, "error": 1 },
  "warnings": [],
  "index": { "mode": "full", "tokens": 337, "budget": 8000, "skill_count": 8 },
  "skills": [
    {
      "name": "short-drama-compliance",
      "description": "剧本、剧名或宣传文案上线前做合规审查时使用。……",
      "level": "company",
      "source_dir": "/abs/path/skills/company/short-drama-compliance",
      "status": "ready",
      "overridden_by": null,
      "overrides": ["team"],
      "files": ["references/platform-red-lines.md"],
      "error": null,
      "index_tokens": 45,
      "body_tokens": 513
    },
    {
      "name": "short-drama-compliance",
      "description": "剧本交稿前做合规自查时使用。……",
      "level": "team",
      "source_dir": "/abs/path/skills/team/short-drama-compliance",
      "status": "shadowed",
      "overridden_by": "company",
      "overrides": [],
      "files": [],
      "error": null,
      "index_tokens": 0,
      "body_tokens": 263
    },
    {
      "name": "short-drama-shot-list",
      "description": null,
      "level": "personal",
      "source_dir": "/abs/path/skills/personal/short-drama-shot-list",
      "status": "error",
      "overridden_by": null,
      "overrides": [],
      "files": [],
      "error": "YAML 解析失败：第 3 行第 20 列，mapping values are not allowed here。……",
      "index_tokens": 0,
      "body_tokens": 0
    }
  ]
}
```

`warnings` 是不影响加载的提醒，例如同一级别下有同名的 skill。`index` 描述注入 prompt 的那段索引：`mode` 是 `full`、`compact`、`retrieval` 之一，`tokens` 是整段索引的估算 token 数。每个 skill 的 `index_tokens` 是它在索引里自己那一行占用的 token，没有被注入时为 0；各项之和略小于 `index.tokens`，后者还包含 `<skills>` 标签。`body_tokens` 是正文的估算 token 数。

**`POST /api/chat` 请求**

```json
{ "messages": [
  { "role": "user", "content": "帮我审查这段代码" },
  { "role": "assistant", "content": "……" },
  { "role": "user", "content": "继续" }
] }
```

最后一条必须是 `user`。

**`POST /api/chat` 响应**（`text/event-stream`）

| event | data | 时机 |
| --- | --- | --- |
| `turn_start` | `{turn_id, skill_count, index_mode, index_tokens}`：这一轮注入的 skill 个数、索引模式和索引的估算 token 数 | 开始处理本轮 |
| `reasoning` | `{content}` | 思考过程的增量，只在开启思考模式时出现 |
| `tool_call` | `{call_id, tool, arguments}` | 模型发起一次工具调用，`arguments` 是解析后的参数对象 |
| `skill_loaded` | `{name, via, path, ok}`：`via` 为 `load_skill` 或 `read_skill_file`，`path` 只有读文件时才有，`ok` 表示是否成功 | 工具执行完毕。`search_skills` 不针对单个 skill，不产生这个事件 |
| `delta` | `{content}` | 回复文本增量 |
| `usage` | `{prompt_tokens, completion_tokens, total_tokens}`：一轮里多次调用模型的用量之和 | 本轮结束前发一次 |
| `turn_end` | `{finish_reason, skills: [{name, via, path, ok}], tool_rounds}` | 本轮正常结束 |
| `error` | `{code, message}` | 出错，之后流结束 |

工具调用的轮数达到上限时，以 `error` 事件结束，`code` 为 `too_many_tool_calls`。前端会忽略不认识的事件，后端可以先加新事件。

参数校验失败等在开流前就能发现的错误，直接返回 HTTP 4xx。

## 7. 前端设计

### 7.1 布局

```
┌────────────────────┬───────────────────────────────────────────
│ Skills  5 已加载    │  对话
│ 精简 · 1240/8000    │
│ [ 搜索 skill…     ] │       用户消息
│ ▾ 已加载 (5)        │
│   ┌ 卡片 ─────────┐ │       助手回复（Markdown 渲染）
│   │ code-review   │ │       本轮加载：api-design
│   └───────────────┘ │       索引注入 5 个 · 约 612 tokens
│ ▸ 已覆盖 (2)        │
│ ▸ 加载失败 (1)      │  ┌──────────────────────┐  ┌──────┐
│                    │  │ 输入消息（/reload）   │  │ 发送 │
│                    │  └──────────────────────┘  └──────┘
└────────────────────┴───────────────────────────────────────────
```

### 7.2 侧边栏（F1）

- 顶部：标题、刷新按钮、搜索框、三种状态的数量、索引的模式和 token 占用（一行说明加一条预算占用条），以及后端返回的告警。
- 分组："已加载"默认展开，"已覆盖"和"加载失败"默认折叠，点击切换。搜索匹配名称或描述（不区分大小写）；搜索时组标题显示"匹配数 / 总数"，没有匹配项的分组不显示。
- 卡片：name、级别标签（公司级 / 团队级 / 个人级）、description（最多 3 行）。`ready` 为正常样式，覆盖了同名 skill 的注明"覆盖了 N 个同名 skill"；`shadowed` 置灰并注明被哪一级覆盖；`error` 红色边框并显示报错摘要。本次会话里被模型读取过正文或引用文件的 skill，卡片左侧加一条高亮边并注明"本次会话已读取"。
- 悬停浮层：来源目录（绝对路径）、级别、是否被覆盖（被谁覆盖、覆盖了谁）、token 占用（索引 / 正文）、加载状态、引用文件。浮层挂到页面 body 上、按视口坐标定位，不会被侧边栏的滚动区域裁切；贴近窗口底部时自动上移。鼠标停稳 120 毫秒后才出现，避免快速划过时闪烁。
- token 占用：已加载的 skill 显示"索引 N · 正文 M tokens"；被覆盖的没有被注入，显示"未注入 · 正文 M tokens"；加载失败的显示"—"。
- 各种状态都有提示：加载中、后端不可用（显示原因和重试按钮，重试成功后恢复）、列表为空、搜索无结果。刷新失败时保留上一次的列表。
- 性能：分组内的卡片超过 100 张时，才对该分组启用 `content-visibility: auto`，跳过屏幕外卡片的渲染。数量少时不启用，因为被跳过渲染的内容对页内查找和读屏软件不可见。浮层只在悬停时渲染。

### 7.3 对话区（F2）

- 消息类型：用户气泡、助手气泡（Markdown 渲染）、系统提示（命令结果、错误）。
- 生成过程中显示工具调用的步骤，例如"加载 skill api-design""读取文件 api-design · references/style.md"，并标出"执行中"；此时工具过程默认展开，结束后收起，可以点开查看。
- 每轮结束后，在助手消息下方固定显示"本轮加载的 skill"标签，数据来自 `turn_end.skills`；同一个 skill 的正文和引用文件分成两个标签，加载失败的标为"（失败）"。同时显示"注入 N 个 skill · 索引约 X tokens"和真实的 `prompt_tokens`。本轮没有加载任何 skill 时不显示标签。
- 一轮在结果返回前被停止或被安全拦截时，还没有结果的工具步骤标为"已中断，没有结果"。
- 输入框：Enter 发送，Shift+Enter 换行；生成过程中可以停止。输入 `/` 时提示可用的命令。
- 对话历史保存在前端内存中，刷新页面会丢失。

### 7.4 /reload 命令（F3）

见 5.7。实现上是一个 `commands.ts` 注册表，输入以 `/` 开头时先匹配命令；匹配不到就提示"未知命令，可用：/reload"。

### 7.5 目录结构

```
frontend/
├── src/
│   ├── api/            # fetch 封装、SSE 解析
│   ├── components/     # SkillSidebar、SkillCard、SkillTooltip、
│   │                   # ChatPanel、ChatMessage、TurnSkills、ChatInput
│   ├── stores/         # skills.ts、chat.ts（Pinia）
│   ├── commands/       # commands.ts
│   ├── types/          # 与后端接口对应的 TS 类型
│   ├── App.vue
│   ├── main.ts
│   └── style.css
├── index.html
├── vite.config.ts      # 开发时代理 /api → http://127.0.0.1:8000
└── package.json
```

SSE 用 `fetch` + `ReadableStream` 读取（浏览器自带的 `EventSource` 只支持 GET，无法带请求体）。

## 8. 安全、性能与健壮性

| 方面 | 做法 |
| --- | --- |
| API Key | 只存在于后端环境变量；`.env` 加入 `.gitignore`，仓库里只放 `.env.example`；不下发前端 |
| 路径穿越 | 见 5.6 的六步检查；agent 只能读 skill 目录内的文件 |
| YAML | 只用 `safe_load` |
| 前端渲染 | Markdown 渲染时禁用原始 HTML，防止模型输出里的脚本被执行 |
| 跨域 | 开发环境经 Vite 代理访问 `/api`；后端 CORS 只放行本地开发地址 |
| 并发 | 快照整体替换，读取方无锁；扫描在线程池执行 |
| 中断 | 前端停止生成或断开连接时，后端结束本轮循环 |
| 已知局限 | skill 正文会进入模型上下文，恶意 skill 可以诱导模型（提示词注入）。首期通过"只扫描配置中声明的可信目录"来控制，不做内容检测 |

## 9. 测试计划

后端用 pytest：

| 文件 | 覆盖 |
| --- | --- |
| `test_frontmatter.py` | 合法文件；缺少 `---`；YAML 语法错误；缺 `name` 或 `description`；类型错误（如 `name: 123`）；超长；name 与目录名不一致；未知字段被忽略 |
| `test_registry.py` | 三级同名时公司级胜出；同级同名时先声明者胜出且有告警；来源目录不存在；错误不影响其它 skill |
| `test_path_safety.py` | `../`、绝对路径、`foo/../../x`、反斜杠形式、软链接指向目录外、隐藏文件、目录、二进制、超限文件；正常的相对路径可读 |
| `test_index.py` | token 估算；三种模式随预算切换；description 截断；`search_skills` 命中 |
| `test_reload.py` | 新增、修改、删除 skill 后 reload 的结果正确；下一轮对话使用新快照 |
| `test_agent.py` | 用假的 LLM 客户端驱动：工具调用 → 回传 → 最终回答的事件顺序；每轮 skill 记录；轮数超限；错误映射 |

前端对 SSE 解析器和命令注册表写少量单测（Vitest）。对话链路最后用真实的 API Key 手工联调。

## 10. 演示数据

仓库自带一组短剧业务的 skill，共 10 个 `SKILL.md`（9 个不同的名字），放在 `skills/` 下，覆盖各个功能点：

| skill | 级别 | 演示点 |
| --- | --- | --- |
| `company/short-drama-script`（含 `references/` 下 2 个文件） | 公司级 | 带引用文件，演示 `read_skill_file`；与 `short-drama-dialogue` 描述相近、容易混淆 |
| `company/short-drama-compliance`（含 `references/platform-red-lines.md`） | 公司级 | 带引用文件；与团队级同名，胜出 |
| `team/short-drama-compliance` | 团队级 | 被公司级同名 skill 覆盖，进入"已覆盖"分组 |
| `team/short-drama-dialogue` | 团队级 | 与 `short-drama-script` 描述相近、容易混淆 |
| `team/short-drama-character`（含 `templates/character-bio.md`） | 团队级 | 带模板文件 |
| `team/short-drama-hook`、`team/short-drama-outline` | 团队级 | 正常 skill |
| `personal/short-drama-shot-list` | 个人级 | frontmatter 格式错误：`description` 里有未加引号的半角冒号（`分镜: 按场次`），YAML 解析失败 |
| `personal/short-drama-title`、`personal/short-drama-shooting-plan` | 个人级 | 正常 skill |

启动后的预期结果：已加载 8 · 已覆盖 1 · 加载失败 1。`team/short-drama-compliance` 和 `personal/short-drama-shot-list` 是故意留的样例，不要修复或删除。

`scripts/gen_demo_skills.py` 可生成指定数量的 skill，用来验证 200 个以上时的模式切换。

## 11. 实施顺序

先做对话功能，再逐项接入 Skill。带 ✅ 的已完成（2026-11-29）。

| 步骤 | 内容 | 验证方式 |
| --- | --- | --- |
| 0 ✅ | 工程骨架：backend（FastAPI + `/api/health`）、frontend（Vite + Vue 3 + TS） | 前后端都能启动 |
| 1 ✅ | B1（对话部分）：GLM 接入、SSE、错误映射。工具循环随第 5 步实现 | pytest 38 条；模拟上游的浏览器联调 |
| 2 ✅ | F2（对话部分）：布局、对话区、流式渲染、停止、报错 | vitest 28 条；浏览器联调 41 项 |
| 3 ✅ | B2 + B3：发现、校验、冲突，`GET /api/skills` | pytest 53 条；用仓库里的真实样例验证 |
| 4 ✅ | B4：索引构建、token 估算、预算降级、注入 system prompt | pytest 29 条；对照智谱分词接口校准；一次真实对话验证 |
| 5 ✅ | B5：三个工具、路径防护、Agent 工具循环 | pytest：工具 27 条、路径检查 26 条，另有客户端拼接工具调用、runner 循环等用例；真实模型验证了"加载正文""加载正文后读引用文件""无关问题不调用工具"三种行为 |
| 6 ✅ | B6：`POST /api/skills/reload`，带新增 / 移除 / 修改的对比 | pytest 3 条 |
| 7 ✅ | F1：侧边栏卡片、悬停浮层（提前到 B4 之前完成） | vitest 11 条；浏览器联调 59 项，其中后端暂时给不出的场景用模拟响应验证 |
| 8 ✅ | F2（剩余）：工具调用过程、每轮加载的 skill、侧边栏高亮 | vitest：对话 store 25 条；浏览器联调 52 项（模拟 SSE） |
| 9 ✅ | F3：`/reload` 命令，侧边栏"重新扫描"按钮与之共用同一动作 | vitest：命令注册表 8 条；浏览器联调 |
| 10 ✅ | 联调、README 定稿 | 浏览器里走通"页面 → 后端 → 模型 → 工具 → 回复"的真实链路 |

最终数字：后端 pytest 200 条，前端 vitest 58 条，累计浏览器联调 152 项（对话 41、侧边栏 59、工具与热更新 52）。

### 11.1 实现中和设计不一样的地方

- **token 估算公式**换成了按四类字符分别计价，见 5.5。
- **只对超过 100 张卡片的分组启用 `content-visibility`**，见 7.2。
- **精简模式不一定比全量短**：只有一两个 skill 时，精简模式带着级别标签反而更长，这种情况会直接落到检索模式。
- **`/reload` 命令的识别规则**：只有整条输入恰好是 `/命令名` 时才当命令。`/reload 并解释一下`这样的输入是在跟模型说话，照常发送；只输入一个 `/` 时什么都不做。
- **工具步骤有第四种状态"已中断"**：一轮在结果返回前被停止或被安全拦截时，这一步不会再有结果，界面标为"已中断，没有结果"，而不是"失败"。
- **search_skills 那一步靠 `turn_end` 收尾**：它不针对单个 skill，后端不会为它发 `skill_loaded`。

## 12. 决策记录

以下决策没有收到修改意见，均按"默认方案"执行。

| # | 决策 | 采用的方案 | 备选 |
| --- | --- | --- | --- |
| 1 | 后端框架 | FastAPI + Uvicorn | Flask、Django |
| 2 | 包管理 | pip + requirements.txt；npm | uv；pnpm |
| 3 | 前端语言与 UI | TypeScript；不引入组件库，样式自写 | JavaScript；Element Plus、Naive UI |
| 4 | 级别的来源 | 由 skill 所在的来源目录决定 | 在 frontmatter 里写 `level` 字段 |
| 5 | `name` 校验 | 按 Agent Skills 规范：小写字母、数字、连字符，且与目录名一致 | 放宽为只要求非空 |
| 6 | token 统计 | 本地估算 + API 真实用量对照 | 调智谱 tokenizer 接口（精确，但每次要联网）；tiktoken（首次要下载词表） |
| 7 | 200 个以上的长度控制 | token 预算 + 三级降级，新增 `search_skills` 工具 | 只截断 description |
| 8 | `/reload` 的实现位置 | 前端识别命令后调用 REST 接口 | 后端在对话流里处理命令 |
| 9 | 会话状态 | 后端无状态，前端回传历史 | 后端保存会话 |
| 10 | 默认模型 | `glm-5.4`，可用 `GLM_MODEL` 修改 | `glm-5.3`（接口文档的默认模型）；`glm-4.7-flash`（免费，工具调用的稳定性需要实测） |
| 11 | 同级同名的冲突 | 配置靠前的来源胜出，并告警 | 两个都判为加载失败 |
| 12 | Agent 框架 | 不用 deepagents，自实现轻量循环 | deepagents，评估见第 14 节 |
| 13 | 思考模式 | 默认开启，与接口默认值一致；`GLM_THINKING=disabled` 可关闭 | 默认关闭 |

## 13. 暂不实现

- 文件变更后自动热更新（现在需要手动执行 `/reload`）
- 向量检索，或按当前问题的相关度只注入 Top-K
- 对话历史持久化
- 点击卡片查看 skill 正文
- 多会话管理

## 14. 附：deepagents 评估结论

2026-11-29 评估了 deepagents 0.7.43（读源码，未运行）。结论是不采用：

- **内置的 SkillsMiddleware 不符合本项目需求**：只扫描来源目录下的一层子目录；校验宽松，单个 skill 解析失败只写日志，不返回给调用方；冲突按"后出现的来源覆盖先出现的"处理，不记录覆盖关系；没有 token 统计和预算控制；模型通过通用的 `read_file(path)` 读 skill，没有 `load_skill(name)` 这样的专用接口。
- **默认自带的能力大多用不上**：文件工具、通用子代理、自动摘要都需要靠它 beta 阶段的 profile 机制裁掉；`system_prompt` 只接受静态字符串，动态注入要另写中间件。
- **成本更高**：依赖约 70 个包（自写方案约 26 个），其中包含用不到的 anthropic 和 google-genai SDK。
- **接入 GLM 有坑**：`model` 传 `"openai:模型名"` 这样的字符串会走 OpenAI 的 Responses API，必须传入 `ChatOpenAI` 实例并指定 `base_url`。

本项目需要的只是"工具循环加流式事件"，自写只有几十行，所以维持第 3 节的选型。
