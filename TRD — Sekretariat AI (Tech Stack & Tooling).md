# **TRD — Sekretariat AI (Tech Stack & Tooling)**

# **1\. Tech Stack & Justifications**

| Layer | Technology | Version / Config | Justification |
| :---- | :---- | :---- | :---- |
| **Frontend Framework** | React \+ Vite \+ TypeScript | React 18/19, Vite 5+, TS 5+ | Fast HMR and strict TypeScript interfaces matching backend Pydantic schemas. |
| **Styling & Base UI** | Tailwind CSS \+ shadcn/ui | Tailwind CSS v4, Radix / Base UI primitives | Utility-first styling with copy-paste accessible primitives (`Table`, `Badge`, `Dialog`, `Sheet`, `Tabs`) and zero runtime lock-in. |
| **UI Component Registries** | Watermelon UI \+ Kokonut UI | Installed via `shadcn` CLI (`@watermelon`, `@kokonutui`) | Pre-built interactive data tables, dashboards, diff/review cards, inline citation badges, and AI status indicators compatible with `shadcn/ui`. |
| **Animation Engine** | Motion (`motion.dev`) | `motion` (React) | Hardware-accelerated micro-interactions, smooth drawer/sheet transitions, and layout animations without CSS keyframe bloat. |
| **Backend Framework** | Python \+ FastAPI \+ Pydantic | Python 3.11+, FastAPI 0.110+, Pydantic v2 | Native `async`/`await` event loop for non-blocking concurrent file uploads, parallel LLM calls, and strict JSON schema validation. |
| **Document Parsers** | `python-docx` \+ `pdfplumber` | `python-docx` 1.1+, `pdfplumber` 0.11+ | Extracts paragraphs, structured budget/AJK tables, and exact page/section references from `.docx` and text-based `.pdf` files without heavy binary dependencies. |
| **DOCX Template Engine** | `docxtpl` | `docxtpl` 0.16+ | Injects verified Jinja2 variables and dynamic table rows directly into pre-formatted club `.docx` templates (*Minit*, *Kertas Kerja*, *Borang 8*) while preserving original Word styling. |
| **Database & ORM** | PostgreSQL \+ SQLModel | PostgreSQL 15+ (Supabase/Neon) or SQLite (`aiosqlite` WAL fallback) | Combines SQLAlchemy async sessions with Pydantic models; supports row-level concurrency and SHA-256 `file_hash` deduplication indexing. |
| **Hosting & Deployment** | Vercel \+ Railway / Render | Edge CDN (Frontend) \+ Docker/Python Runtime (Backend) | Zero-config Git deployment separating static frontend assets from async Python worker execution. |

# **2\. External APIs & Inference Configuration**

| Service | Endpoint / SDK | Models / Auth | Usage & Constraints |
| :---- | :---- | :---- | :---- |
| **YTL AI Labs ILMU API** | Base URL: `https://api.ilmu.ai/v1` via Python `openai` SDK (`AsyncOpenAI`) | Models: `ILMU-GLM-5.3` (complex extraction & formal BM drafting), `ILMU-GLM-5.3 Flash` (fast classification); Auth: `Bearer $ILMU_API_KEY` | OpenAI-compatible chat completions with `response_format={"type": "json_object"}` for structured extraction and formal Bahasa Melayu drafting. Malaysian data residency. |
| **Backend REST API** | Internal FastAPI (`/api/...`) | Header: `X-Workspace-ID: <uuid>` (from browser `localStorage`) | Stateless session isolation without login; every query scopes data by `workspace_id`. |

# **3\. MCP Servers (AI Coding Agent Tooling)**

Configure these Model Context Protocol (MCP) servers in the IDE/coding agent so the agent can search documentation, inspect component props, and install UI blocks directly via CLI:

| MCP Server | Connection / Setup Command | Purpose |
| :---- | :---- | :---- |
| **shadcn/ui MCP** | `npx shadcn@latest mcp init` (reads `components.json` registries) | Enables the coding agent to browse, search, and install `shadcn/ui` primitives and third-party registry items (`@kokonutui`, Watermelon UI) automatically. |
| **Watermelon UI MCP** | Hosted HTTP MCP: `https://mcp.watermelon.sh/mcp` (`claude mcp add --transport http watermelon https://mcp.watermelon.sh/mcp`) | Lets the coding agent search Watermelon UI's catalog of dashboards, data tables, and animated blocks and install them via `npx shadcn@latest add https://registry.watermelon.sh/r/<name>.json`. |
| **Kokonut UI Registry (via shadcn MCP)** | Add `"@kokonutui": "https://kokonutui.com/r/{name}.json"` to `components.json` | Exposes AI-specific components (`diff-review`, `inline-citations`, `ai-tool-approval`, `save-status`, `smooth-drawer`) to the `shadcn` MCP server and CLI (`npx shadcn@latest add @kokonutui/<name>`). |
| **Motion (`motion.dev`) MCP** | `npx motion-ai@latest` | Gives the coding agent live access to Motion (`motion.dev`) React API docs, spring physics configs, and component animation examples. |

# **4\. Environment Variables**

```
# Backend (.env)
ILMU_API_KEY=your_ytl_ilmu_api_key
ILMU_BASE_URL=https://api.ilmu.ai/v1
DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/dbname

# Frontend (.env)
VITE_API_BASE_URL=http://localhost:8000
```

