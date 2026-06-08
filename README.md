<p align="center">
  <img src=".github/assets/free_todo_banner.png" alt="FreeTodo" width="720">
</p>

<p align="center">
  <strong>FreeTodo is a personal AI todo server for one owner, one fixed Windows host, and many clients.</strong>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-FreeU%20Community-blue.svg"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-blue.svg">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-backend-009688.svg">
  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-frontend-black.svg">
  <img alt="Electron" src="https://img.shields.io/badge/Electron-desktop-47848f.svg">
</p>

<p align="center">
  <a href="#get-started-locally">Quick Start</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#microsoft-sync">Microsoft Sync</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#development">Development</a> ·
  <a href="README_CN.md">中文</a>
</p>

## What FreeTodo Is

FreeTodo is being shaped into a single-user personal todo hub. The intended deployment is simple: a fixed Windows machine runs the backend, keeps all local configuration and AI keys, and exposes one server URL for Mac, Windows, and future Android clients.

The current codebase includes a FastAPI backend, a Next.js/Electron frontend, a SQLite data layer, AI-assisted todo workflows, calendar-style scheduling, and a Microsoft Graph sync module for Microsoft To Do and Outlook/Microsoft Calendar.

## Current Capabilities

| Area | Status | Notes |
| --- | --- | --- |
| Todo management | Implemented | Hierarchical todos, status, priority, notes, attachments, tags, iCalendar-style time fields. |
| AI todo workflows | Implemented | AI chat, task breakdown, todo extraction, and context-aware todo support. |
| Calendar views | Implemented | Day/week/month UI and todo scheduling through the frontend calendar surface. |
| Microsoft To Do sync | Implemented, requires setup | Uses Microsoft Graph To Do APIs after server-side OAuth authorization. |
| Microsoft Calendar sync | Implemented, requires setup | Timed FreeTodo items sync with Microsoft/Outlook Calendar events through Microsoft Graph. |
| Sync conflicts | Implemented | Local and remote edits are not silently overwritten; conflicts are recorded and shown in the sync panel. |
| Desktop client | Implemented | Electron/Tauri files are present; clients call the backend API. |
| Android client | Planned | Architecture reserves client access through the fixed server URL; native Android calendar agent is not implemented. |

## Architecture

```mermaid
flowchart LR
    subgraph Clients
        Mac["Mac client"]
        WinClient["Windows client"]
        Android["Future Android client"]
    end

    subgraph Server["Fixed Windows server"]
        Frontend["FreeTodo frontend"]
        Backend["FastAPI backend"]
        DB[("SQLite data + sync mappings")]
        AI["AI keys and model config"]
        Scheduler["APScheduler sync job"]
    end

    Graph["Microsoft Graph"]
    Todo["Microsoft To Do"]
    Calendar["Outlook / Microsoft Calendar"]

    Mac --> Backend
    WinClient --> Backend
    Android -. planned .-> Backend
    Frontend --> Backend
    Backend --> DB
    Backend --> AI
    Scheduler --> Backend
    Backend --> Graph
    Graph --> Todo
    Graph --> Calendar
```

The first version is intentionally single-user. The default owner identity is `Admin / ZZW4257`; there is no production login, tenant, or multi-user permission system in this version.

AI keys and Microsoft OAuth tokens belong on the Windows server. Clients only need the server address and should not store AI keys or Microsoft secrets.

## Microsoft Sync

FreeTodo sync uses Microsoft Graph, not desktop UI automation.

Official API entry points:

- [Microsoft Graph To Do API](https://learn.microsoft.com/en-us/graph/api/resources/todo-overview)
- [Microsoft Graph Calendar API](https://learn.microsoft.com/en-us/graph/api/resources/calendar-overview)

Implemented server endpoints:

| Endpoint | Purpose |
| --- | --- |
| `GET /api/sync/status` | Server URL, authorization state, last run, last error, open conflicts. |
| `POST /api/sync/microsoft/auth-url` | Create a Microsoft OAuth authorization URL. |
| `GET /api/sync/microsoft/callback` | JSON OAuth callback. |
| `GET /api/sync/microsoft/callback/html` | Browser-friendly OAuth callback page. |
| `POST /api/sync/run` | Manually trigger Microsoft sync. |
| `GET /api/sync/conflicts` | List sync conflicts. |
| `POST /api/sync/conflicts/{id}/resolve` | Mark a conflict as handled. |

The backend stores sync accounts, entity mappings, delta cursors, run history, and conflicts in SQLite. The scheduled sync job is registered as `sync_job` and defaults to a 120-second interval.

## Get Started Locally

Backend:

```bash
uv sync
python -m lifetrace.server
```

Frontend:

```bash
cd free-todo-frontend
pnpm install
pnpm dev
```

The backend starts from port `8001` and the frontend starts from port `3001`, using the next available port when needed. The frontend detects the backend through `/health`.

## Deploy As The Windows Home Server

1. Run the backend on the fixed Windows machine.
2. Set the server to listen on the LAN:

```yaml
server:
  host: 0.0.0.0
  port: 8001
  public_url: http://YOUR_FIXED_WINDOWS_IP:8001
```

3. Keep AI keys in the Windows server config only:

```yaml
llm:
  api_key: YOUR_SERVER_SIDE_KEY
```

4. Configure Microsoft Graph on the server, authorize once, then enable the sync job:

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
    redirect_uri: http://YOUR_FIXED_WINDOWS_IP:8001/api/sync/microsoft/callback/html
    todo_list_id: default
    calendar_id: primary
```

5. Point Mac/Windows clients at `FREETODO_SERVER_URL` or the configured fixed server URL.

## Configuration

Important keys live in `lifetrace/config/config.yaml`, generated from `lifetrace/config/default_config.yaml` on first run.

| Key | Meaning |
| --- | --- |
| `server.host` | Use `0.0.0.0` on the Windows server for LAN clients. |
| `server.port` | Fixed backend port, default `8001`. |
| `server.public_url` | Stable client-visible URL, usually the fixed Windows IP. |
| `jobs.sync.enabled` | Enables scheduled Microsoft sync. |
| `jobs.sync.interval` | Sync interval in seconds, default `120`. |
| `sync.microsoft.client_id` | Microsoft Entra application client ID. |
| `sync.microsoft.client_secret` | Optional server-side secret; never commit real values. |
| `sync.microsoft.redirect_uri` | OAuth redirect URI registered in Microsoft Entra. |
| `sync.microsoft.todo_list_id` | To Do list ID; `default` resolves the default list. |
| `sync.microsoft.calendar_id` | Calendar ID; `primary` uses the default calendar. |

## Development

Backend checks:

```bash
uv run pytest
uv run ruff check .
```

Frontend checks:

```bash
cd free-todo-frontend
pnpm type-check
pnpm check
```

Project layout:

```text
lifetrace/                 FastAPI backend, storage, jobs, services, routers
lifetrace/integrations/    External adapters such as Microsoft Graph
lifetrace/migrations/      Alembic migrations
free-todo-frontend/        Next.js frontend and Electron/Tauri desktop files
.github/assets/            README and repository brand assets
```

## Roadmap

- Harden Microsoft conflict resolution beyond “mark handled” into explicit local-wins / remote-wins application.
- Add Windows deployment notes and service wrapper details for a fixed-IP home server.
- Add a thin Android client that talks to the Windows server.
- Keep Mac/Windows native Calendar app integration indirect through Microsoft Graph unless a separate local agent is explicitly needed.
- Move any future production authentication decision behind a real requirement; v1 remains single-user.

## License

FreeTodo is distributed under the license in [LICENSE](LICENSE).
