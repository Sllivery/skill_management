# skill_management

技能管理 Agent（面试笔试项目），前后端分离架构。后端扫描并管理项目中的 skill，把它们提供给 GLM 模型按需加载；前端提供 skill 侧边栏和模型对话框。

> 功能已全部实现，并在真实模型（`glm-5.3-flash`）上联调通过：Skill 的发现、校验和同名冲突处理，注入 prompt 与 token 统计，`load_skill` / `read_skill_file` / `search_skills` 三个工具，`/reload` 热更新，以及侧边栏和对话区的全部展示。

| 层级 | 技术 | 版本要求 |
| --- | --- | --- |
| 后端 | Python + FastAPI | 3.11+ |
| 前端 | Node.js + Vue 3 + Vite | Node.js 20.19+ 或 22.12+ |
| 模型 | 智谱 GLM（OpenAI 兼容接口） | 默认 `glm-5.4`，可配置 |

设计文档见 [docs/DESIGN.md](docs/DESIGN.md)。

## 1. 项目运行

### 1.1 克隆仓库

```bash
git clone <仓库地址>
cd skill_management
```

### 1.2 配置 API Key（必填）

后端从 `backend/.env` 读取智谱 API Key。这个文件不会进入仓库：

```bash
cp backend/.env.example backend/.env
```

编辑 `backend/.env`，在 `GLM_API_KEY=` 后面填入 Key。模型、思考模式、接口地址等可选项见文件里的注释。

**修改 `.env` 之后要重启后端才生效**，配置只在启动时读取一次；启动日志的第一行会打印实际生效的模型。

默认使用 `glm-5.4` 并开启思考模式，回复上方可以展开查看思考过程。三点说明：

- 付费模型需要账户里有余额或资源包，否则会提示"模型服务账户额度不足"。
- `glm-5.3` 系列始终思考，不支持关闭思考模式。其它模型想要更快的响应，可以设置 `GLM_THINKING=disabled`。
- Skill 默认从项目根目录下的 `skills/company`、`skills/team`、`skills/personal` 三个目录加载，分别对应公司级、团队级、个人级。
- 每轮对话会把已加载的 skill 以"名字 + 描述"的形式注入 prompt。估算的 token 数超过 `SKILL_INDEX_TOKEN_BUDGET`（默认 8000）时降级为只注入名字，再超过则不注入。token 数是本地估算的，想对照智谱的分词接口验证精度，在 `backend/` 下运行 `python -m scripts.calibrate_tokens`。

### 1.3 启动后端

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # Windows 用 .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

后端运行在 http://127.0.0.1:8000，接口文档在 http://127.0.0.1:8000/docs，健康检查为 `GET /api/health`。

### 1.4 启动前端

新开一个终端：

```bash
cd frontend
npm install
npm run dev
```

打开 http://localhost:5173 。开发服务器会把 `/api` 请求转发到后端的 8000 端口。

### 1.5 运行测试

后端：

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

前端：

```bash
cd frontend
npm test            # 单元测试
npm run typecheck   # 类型检查
npm run build       # 生产构建
```

## 2. 所需依赖

### 2.1 环境依赖

| 依赖 | 版本要求 | 检查命令 |
| --- | --- | --- |
| Git | — | `git --version` |
| Python | >= 3.11 | `python3 --version` |
| Node.js（自带 npm） | ^20.19.0 或 >= 22.12.0（Vite 8 的要求） | `node --version` / `npm --version` |
| 智谱 API Key | — | 在 [智谱开放平台](https://open.bigmodel.cn) 创建 |

### 2.2 项目依赖

后端，见 `backend/requirements.txt`：

| 包 | 用途 |
| --- | --- |
| fastapi、uvicorn | Web 服务与 SSE 流式接口 |
| pydantic-settings | 读取环境变量和 `.env` |
| openai | 调用智谱的 OpenAI 兼容接口 |
| pyyaml | 解析 `SKILL.md` 的 frontmatter |

后端开发依赖，见 `backend/requirements-dev.txt`：pytest（测试）、httpx2（测试客户端和模拟 HTTP）。

前端，见 `frontend/package.json`：

| 包 | 用途 |
| --- | --- |
| vue、pinia | 界面与状态管理 |
| markdown-it | 渲染模型回复 |
| vite、@vitejs/plugin-vue | 开发服务器与构建 |
| typescript、vue-tsc | 类型检查 |
| vitest | 单元测试 |

## 3. 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查，附带当前使用的模型和是否配置了 Key |
| GET | `/api/skills` | 全量 skill 列表，包含已加载、被覆盖、加载失败三种，每条失败的原因，以及索引的 token 占用 |
| POST | `/api/skills/reload` | 重新扫描 skill 目录，返回新的列表和相比上一次新增、移除、修改了哪些 skill |
| POST | `/api/chat` | 对话，以 SSE 流式返回回复、工具调用的过程和这一轮加载了哪些 skill |

交互式接口文档在 http://127.0.0.1:8000/docs 。

## 4. Agent 如何使用 skill

每轮对话开始时，后端把**已加载**的 skill 以"名字 + 描述"的形式注入 system prompt，并给模型三个工具：

| 工具 | 作用 |
| --- | --- |
| `load_skill(name)` | 读取一个 skill 的正文。模型判断任务与某个 skill 相关时先调用它 |
| `read_skill_file(name, path)` | 读取 skill 正文引用的其它文件，例如 `references/`、`templates/` 下的文件。`path` 只能是 skill 目录内的相对路径，`..`、绝对路径、指向目录外的软链接都会被拒绝 |
| `search_skills(query)` | 按关键词查找 skill。skill 太多、prompt 里只放了名字时，模型先用它了解用途 |

被覆盖的、校验失败的 skill 不会提供给模型。一轮对话里最多执行 8 轮工具调用，之后模型必须给出回答。

## 5. 界面

- **左侧栏**：skill 按"已加载 / 已覆盖 / 加载失败"分组，可搜索。鼠标悬停显示来源目录、是否被覆盖、token 占用、加载状态。本次会话里被模型读取过的 skill 会高亮。
- **右侧对话区**：流式显示回复。生成过程中能看到模型正在调用哪个工具；每轮回复下方固定显示"本轮加载的 skill"。
- **`/reload` 命令**：在输入框里输入 `/reload`（或点侧边栏的"重新扫描"），改完 skill 文件后不用重启后端。正在进行的那一轮对话不受影响，下一轮使用新的 skill。
