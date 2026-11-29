# skill_management

技能管理 Agent（面试笔试项目），前后端分离架构。后端扫描并管理项目中的 skill，把它们提供给 GLM 模型按需加载；前端提供 skill 侧边栏和模型对话框。

> 当前进度：已完成前后端的对话功能（流式输出、多轮对话、停止生成、报错提示）。Skill 的发现、冲突处理、注入与热更新尚未实现。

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

默认使用 `glm-5.4` 并开启思考模式，回复上方可以展开查看思考过程；想要更快的响应，可以设置 `GLM_THINKING=disabled`。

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

后端开发依赖，见 `backend/requirements-dev.txt`：pytest（测试）、httpx2（测试客户端和模拟 HTTP）。

前端，见 `frontend/package.json`：

| 包 | 用途 |
| --- | --- |
| vue、pinia | 界面与状态管理 |
| markdown-it | 渲染模型回复 |
| vite、@vitejs/plugin-vue | 开发服务器与构建 |
| typescript、vue-tsc | 类型检查 |
| vitest | 单元测试 |
