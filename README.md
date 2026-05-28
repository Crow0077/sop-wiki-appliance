# SOP Wiki Appliance

**Self-hosted, AI-powered knowledge base for small businesses. One command to deploy, zero recurring fees, your data stays on your hardware.**

Turn your documents into a searchable, AI-powered wiki. Your employees ask questions in plain English, the AI answers from your SOPs. New hires get caught up in hours, not weeks.

## Quick Start

```bash
curl -fsSL https://raw.githubusercontent.com/Crow0077/sop-wiki-appliance/main/scripts/install.sh | bash
```

Or clone and run:

```bash
git clone https://github.com/Crow0077/sop-wiki-appliance.git
cd sop-wiki-appliance
docker compose up -d
```

Then open **http://localhost:8080**.

## Architecture

```
┌──────────┐  ┌───────────┐  ┌──────────┐
│  Caddy   │──│ Dashboard │──│   API    │──┐
│ (Proxy)  │  │  (Vue 3)  │  │ (FastAPI)│  │
└──────────┘  └───────────┘  └────┬─────┘  │
                                  │        │
                            ┌────▼─────┐  │
                            │  SQLite   │  │
                            │ + Markdown│  │
                            └──────────┘  │
                                  │        │
                            ┌────▼─────┐  │
                            │LLM (Ollama│  │
                            │ or API)   │◄─┘
                            └──────────┘
```

## Features

- **AI Search** — Ask questions in plain English, get answers from your documents
- **MCP Endpoint** — Connect your own AI agents via `POST /mcp`
- **auth.md** — Agents can register autonomously (IDJAG-based)
- **Document Upload** — Drag-drop markdown, PDF, or paste content
- **Confidence Scoring** — Shows how sure the AI is, "I'm not sure" fallback
- **Activity Log** — Every query and action timestamped
- **Feedback Loop** — Thumbs up/down per answer to track quality
- **Local LLM** — Defaults to Ollama (free, no data leaves your machine)
- **No Phone-Home** — Zero telemetry, zero cloud dependency
- **One Command Deploy** — `docker compose up` and it runs

## Vertical Template Packs

Pre-written SOPs for specific industries:

| Vertical | Status | Contents |
|----------|--------|----------|
| HVAC | ✅ Done | Emergency shutdown, maintenance, refrigerant handling, seasonal start-ups |
| Dental | 📋 Planned | Infection control, patient intake, insurance billing |
| Legal | 📋 Planned | Case checklists, filing deadlines, template libraries |
| Electrical | 📋 Planned | Safety protocols, code references, inspection checklists |

## Configuration

Edit `data/config.yml` after first run, or use the Settings page in the dashboard.

### LLM Options

| Provider | Cost | Data Leaves Your Machine |
|----------|------|--------------------------|
| Ollama (local) | Free | No |
| OpenAI API | Pay per token | Yes (but you control the key) |
| Anthropic API | Pay per token | Yes (but you control the key) |

## Safety

- Runs as non-root user inside containers
- Pinned Docker image versions
- Defaults to localhost-only binding
- No telemetry, no phone-home, no analytics
- Backups go to **your** Google Drive or S3
- Activity log for audit trail

## Tech Stack

- **Backend:** FastAPI, SQLite, httpx
- **Dashboard:** Vue 3 (SPA, single HTML file)
- **Proxy:** Caddy 2
- **Runtime:** Docker Compose
- **LLM:** Ollama (default) or OpenAI/Anthropic
