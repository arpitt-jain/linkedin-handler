# LinkedIn Handler — Architecture & Security Reference

## 1. Desktop & Process Architecture

LinkedIn Handler runs strictly locally on the user's machine with zero cloud AI dependencies:

1. **Electron Main Process (`linkedin-handler/electron/`):**
   - Spawns the packaged or development FastAPI backend (`127.0.0.1:8765`, or dynamic free port in desktop startup) with a per-session random `DESKTOP_API_SECRET` passed via environment variable.
   - Enforces `contextIsolation: true` and `nodeIntegration: false` in the renderer; exposes narrow IPC methods through `preload.ts`.
   - Opens official LinkedIn OAuth authorization URLs in the user's default system browser and handles local callbacks / deep links (`linkedinhandler://`).
2. **React + TypeScript Renderer (`linkedin-handler/src/`):**
   - Communicates exclusively through authenticated Electron IPC / local backend calls carrying `X-Desktop-Token`.
   - Never accesses LinkedIn client secrets or raw OAuth access tokens.
3. **FastAPI Local Backend (`linkedin-handler/backend/handler_app/`):**
   - Reuses core agents (`ProjectIntelligenceAgent`, `LinkedInPostWriterAgent`, `EngagementAssistantAgent`), untrusted-input sanitization, and official LinkedIn OAuth/Posts API clients from `backend/app/` via `handler_app/pilot_reuse.py`.
   - Stores drafts, certificates, GitHub analyses, scheduled items, and audit history in SQLite (`linkedin_handler.db`).

## 2. Embedded Local AI (`llama.cpp`)

- **Runtime Manager (`services/llama_runtime.py`):**
  - Launches bundled `llama-server` (`llama-server.exe` on Windows with bundled Vulkan/CPU DLLs; `llama-server` on macOS with `DYLD_LIBRARY_PATH` and Metal/CPU support).
  - Performs health polling and a real startup test inference before marking the runtime ready.
- **Model Catalog & Resumable Downloader (`services/model_catalog.py`, `services/model_downloader.py`):**
  - Detects system RAM, disk space, and GPU hardware (Vulkan on Windows; `sysctl` + Metal on macOS).
  - Downloads `Qwen 3.5 4B (Q4_K_M)` or smaller fallback GGUF models into the persistent per-user directory (`%LOCALAPPDATA%\LinkedInHandler\models` on Windows; `~/Library/Application Support/LinkedInHandler/models` on macOS).
  - Supports HTTP Range resume, pause/cancel, disk-space validation, partial-file staging, and strict SHA-256 checksum verification before activation.
- **Structured Output & Length Recovery:**
  - Sends OpenAI-compatible JSON schema requests to `llama-server`, detects `finish_reason="length"` or malformed JSON, retries once with tighter conciseness instructions, and refuses to save incomplete output as a publishable draft.

## 3. Security & Publishing Guardrails

- **Credential Protection at Rest (`dpapi.py`, `config.py`):**
  - Generates a per-user master encryption key wrapped with **Windows DPAPI** (`CryptProtectData`/`CryptUnprotectData`, prefix `DPAPI:`) on Windows or **macOS Login Keychain** (`com.linkedinhandler.desktop.masterkey`, marker `KEYCHAIN:<account>`) on macOS.
  - Database-stored OAuth tokens, LinkedIn client secrets, and optional GitHub tokens are encrypted via Fernet (`TokenCipher`).
  - Redacts `github_pat_`, `ghp_`, `Bearer`, JWT, and `sk-` patterns from backend logs.
- **Draft-First Confirmation Safeguards:**
  - Certificate extraction and GitHub analysis never trigger LinkedIn publication automatically (`auto_publish_*` and `auto_comment` remain locked `False`).
  - All public actions require explicit confirmation and use idempotency keys / status checks to prevent duplicate posts.
