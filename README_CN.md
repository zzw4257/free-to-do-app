<p align="center">
  <img src=".github/assets/free_todo_banner.png" alt="FreeTodo" width="720">
</p>

<p align="center">
  <strong>FreeTodo 是一个给单人使用的 AI 待办服务器：一台固定 Windows 主机，多端客户端接入。</strong>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-FreeU%20Community-blue.svg"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-blue.svg">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-backend-009688.svg">
  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-frontend-black.svg">
  <img alt="Electron" src="https://img.shields.io/badge/Electron-desktop-47848f.svg">
</p>

<p align="center">
  <a href="#本地快速启动">快速启动</a> ·
  <a href="#架构">架构</a> ·
  <a href="#microsoft-同步">Microsoft 同步</a> ·
  <a href="#配置">配置</a> ·
  <a href="#开发">开发</a> ·
  <a href="README.md">English</a>
</p>

## FreeTodo 是什么

FreeTodo 正在被改造成一个个人统一待办中枢。目标部署方式很明确：固定 IP 的 Windows 机器作为唯一主服务器，后端、AI Key、本地配置、Microsoft OAuth token 都在这台服务器上；Mac、Windows 和未来 Android 客户端只连接这个服务器。

当前代码库包含 FastAPI 后端、Next.js/Electron 前端、SQLite 数据层、AI 待办工作流、日历式排期界面，以及基于 Microsoft Graph 的 Microsoft To Do / Outlook Calendar 同步模块。

## 当前能力

| 模块 | 状态 | 说明 |
| --- | --- | --- |
| 待办管理 | 已实现 | 层级待办、状态、优先级、备注、附件、标签、iCalendar 风格时间字段。 |
| AI 待办工作流 | 已实现 | AI 聊天、任务拆解、待办提取、待办上下文。 |
| 日历视图 | 已实现 | 前端日/周/月视图和待办排期界面。 |
| Microsoft To Do 同步 | 已实现，需配置 | 通过 Microsoft Graph To Do API，同步指定 To Do 列表。 |
| Microsoft Calendar 同步 | 已实现，需配置 | FreeTodo 中带时间信息的条目同步为 Microsoft/Outlook Calendar event。 |
| 同步冲突 | 已实现 | 本地和远端同时改动时不静默覆盖，记录冲突并在同步面板显示。 |
| 桌面客户端 | 已实现 | 仓库已有 Electron/Tauri 相关文件；客户端调用后端 API。 |
| Android 客户端 | 规划中 | 架构预留访问固定服务器的方向；第一版不做手机本机日历 agent。 |

## 架构

```mermaid
flowchart LR
    subgraph Clients["客户端"]
        Mac["Mac 客户端"]
        WinClient["Windows 客户端"]
        Android["未来 Android 客户端"]
    end

    subgraph Server["固定 Windows 主服务器"]
        Frontend["FreeTodo 前端"]
        Backend["FastAPI 后端"]
        DB[("SQLite 数据 + 同步映射")]
        AI["AI Key 与模型配置"]
        Scheduler["APScheduler 同步任务"]
    end

    Graph["Microsoft Graph"]
    Todo["Microsoft To Do"]
    Calendar["Outlook / Microsoft Calendar"]

    Mac --> Backend
    WinClient --> Backend
    Android -. 规划中 .-> Backend
    Frontend --> Backend
    Backend --> DB
    Backend --> AI
    Scheduler --> Backend
    Backend --> Graph
    Graph --> Todo
    Graph --> Calendar
```

第一版是单用户模式。默认身份是 `Admin / ZZW4257`；当前不做登录系统、多租户或复杂权限。

AI Key 和 Microsoft OAuth token 只应保存在 Windows 主服务器。客户端只需要服务器地址，不保存 AI Key，也不保存 Microsoft secret。

## Microsoft 同步

FreeTodo 使用 Microsoft Graph API 做同步，不依赖 Computer Use，也不自动操作本机 To Do/日历 App 界面。

官方 API 入口：

- [Microsoft Graph To Do API](https://learn.microsoft.com/en-us/graph/api/resources/todo-overview)
- [Microsoft Graph Calendar API](https://learn.microsoft.com/en-us/graph/api/resources/calendar-overview)

已实现的后端接口：

| 接口 | 作用 |
| --- | --- |
| `GET /api/sync/status` | 查看服务器 URL、授权状态、最近同步、最近错误、冲突数量。 |
| `POST /api/sync/microsoft/auth-url` | 生成 Microsoft OAuth 授权链接。 |
| `GET /api/sync/microsoft/callback` | JSON OAuth 回调。 |
| `GET /api/sync/microsoft/callback/html` | 浏览器友好的 OAuth 回调页。 |
| `POST /api/sync/run` | 手动触发同步。 |
| `GET /api/sync/conflicts` | 查看同步冲突。 |
| `POST /api/sync/conflicts/{id}/resolve` | 标记冲突已处理。 |

后端会在 SQLite 中保存同步账户、外部实体映射、delta cursor、同步运行记录和冲突记录。定时同步任务 ID 是 `sync_job`，默认间隔为 120 秒。

## 本地快速启动

后端：

```bash
uv sync
python -m lifetrace.server
```

前端：

```bash
cd free-todo-frontend
pnpm install
pnpm dev
```

后端默认从 `8001` 开始找端口，前端默认从 `3001` 开始找端口；如果端口被占用，会使用下一个可用端口。前端通过 `/health` 自动发现后端。

## 部署为 Windows 主服务器

1. 在固定 IP 的 Windows 机器上运行后端。
2. 让后端监听局域网，并写入稳定访问地址：

```yaml
server:
  host: 0.0.0.0
  port: 8001
  public_url: http://你的固定Windows_IP:8001
```

3. AI Key 只放在 Windows 主服务器配置里：

```yaml
llm:
  api_key: YOUR_SERVER_SIDE_KEY
```

4. 在服务器上配置 Microsoft Graph，完成一次人工授权，再启用同步任务：

```yaml
jobs:
  sync:
    enabled: true
    interval: 120

sync:
  identity: Admin / ZZW4257
  microsoft:
    tenant: common
    client_id: YOUR_MICROSOFT_APP_CLIENT_ID
    client_secret: ""
    redirect_uri: http://你的固定Windows_IP:8001/api/sync/microsoft/callback/html
    todo_list_id: default
    calendar_id: primary
```

5. Mac/Windows 客户端通过 `FREETODO_SERVER_URL` 或固定服务器 URL 访问后端。

## 配置

关键配置在 `lifetrace/config/config.yaml`。首次运行时，系统会从 `lifetrace/config/default_config.yaml` 生成它。

| 配置项 | 作用 |
| --- | --- |
| `server.host` | Windows 主服务器建议用 `0.0.0.0`，方便局域网客户端访问。 |
| `server.port` | 后端固定端口，默认 `8001`。 |
| `server.public_url` | 客户端可见的稳定 URL，通常是固定 Windows IP。 |
| `jobs.sync.enabled` | 是否启用 Microsoft 定时同步。 |
| `jobs.sync.interval` | 同步间隔，单位秒，默认 `120`。 |
| `sync.microsoft.client_id` | Microsoft Entra 应用 client ID。 |
| `sync.microsoft.client_secret` | 可选服务器端 secret；不要提交真实值。 |
| `sync.microsoft.redirect_uri` | Microsoft Entra 中登记的 OAuth 回调地址。 |
| `sync.microsoft.todo_list_id` | To Do list ID；`default` 会解析默认列表。 |
| `sync.microsoft.calendar_id` | Calendar ID；`primary` 使用默认日历。 |

## 开发

后端检查：

```bash
uv run pytest
uv run ruff check .
```

前端检查：

```bash
cd free-todo-frontend
pnpm type-check
pnpm check
```

项目结构：

```text
lifetrace/                 FastAPI 后端、存储、任务、服务、路由
lifetrace/integrations/    外部服务 adapter，例如 Microsoft Graph
lifetrace/migrations/      Alembic 数据库迁移
free-todo-frontend/        Next.js 前端与 Electron/Tauri 桌面文件
.github/assets/            README 与仓库品牌素材
```

## 路线图

- 把同步冲突从“标记已处理”升级为真正执行 local-wins / remote-wins。
- 补 Windows 固定 IP 主服务器的服务化部署说明。
- 增加只连接 Windows server 的轻量 Android 客户端。
- Mac/Windows 本机日历 App 先通过同一个 Microsoft 账号间接同步；除非后续明确需要，否则不做本机 UI 自动化 agent。
- 第一版继续保持单用户，不提前引入复杂身份系统。

## License

FreeTodo 使用 [LICENSE](LICENSE) 中的许可协议。
