# LinkedIn Handler

Desktop productivity workspace built with **Electron**, **React + TypeScript**, **FastAPI**, and an embedded **llama.cpp** local AI runtime for turning GitHub repositories, verified certificates, and engineering milestones into reviewed LinkedIn posts.

## Key Capabilities

- **GitHub Project Intelligence:** Analyzes public or token-authorized private GitHub repositories via the official GitHub REST API (README, metadata, languages, releases) across six visible progress stages into editable LinkedIn announcement drafts.
- **Certificate OCR Automation:** Supports PDF, PNG, and JPG uploads with SHA-256 deduplication, local text/OCR extraction (PyPDF/Tesseract/WinRT on Windows; bundled Apple Vision OCR on macOS), manual verification of uncertain fields, and media attachment preparation.
- **Draft-First Publishing Safety:** Analysis, OCR, and generation stop at editable drafts. Publishing posts or comments requires two-step explicit confirmation enforced in both the UI and FastAPI backend.
- **Unicode Plain-Text Formatting:** `format_linkedin_post()` converts Markdown bold headings to clean Unicode bold text and strips literal Markdown markers before LinkedIn submission.
- **Official LinkedIn OAuth 2.0:** System-browser authorization using `openid`, `profile`, `email`, and `w_member_social` scopes. Separates live account connection health from historical OAuth audit logs.
- **Embedded Local AI (`llama.cpp`):** Bundles `llama-server` (Vulkan/CPU on Windows; Metal/CPU on macOS) and downloads the `Qwen 3.5 4B (Q4_K_M)` GGUF (~2.74 GB) or smaller fallback models once on first launch with pause/resume, disk-space checks, and SHA-256 verification. External Ollama, Python, or Node.js installations are not required by end users.

## Architecture & Security

See [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) for full details on:
- Electron IPC security (`contextIsolation: true`, `nodeIntegration: false`, per-session `X-Desktop-Token`).
- Local credential protection: Windows DPAPI (`CryptProtectData`/`CryptUnprotectData` in `%LOCALAPPDATA%\LinkedInHandler\.master.key.dpapi`) and macOS Login Keychain (`KEYCHAIN:` marker + `~/Library/Application Support/LinkedInHandler/`).
- Local SQLite persistence (`linkedin_handler.db`) and persistent GGUF storage (`models/`) preserved across application upgrades.

## Development Setup

### Prerequisites
- **Node.js 22+** and npm
- **Python 3.13**
- **macOS builds only:** Xcode Command Line Tools (`xcrun swiftc` for Apple Vision OCR) and `cmake` (needed when building Intel x64 `llama.cpp`)

### 1. Configure Environment Variables

Copy `linkedin-handler/.env.example` to `linkedin-handler/.env` and populate only local credentials (never commit `.env`):

| Variable | Required | Description |
| --- | --- | --- |
| `LINKEDIN_CLIENT_ID` | For LinkedIn OAuth | Client ID from LinkedIn Developer Portal (can also be set in-app on the Settings page). |
| `LINKEDIN_CLIENT_SECRET` | For LinkedIn OAuth | Client Secret from LinkedIn Developer Portal (encrypted locally via DPAPI / Keychain). |
| `LINKEDIN_REDIRECT_URI` | Optional | Defaults to `http://127.0.0.1:8765/api/linkedin/oauth/callback`. |
| `LINKEDIN_TOKEN_ENCRYPTION_KEY` | Optional | Auto-generated and protected via OS DPAPI / Keychain if omitted. |
| `GITHUB_TOKEN` | Optional | Only needed for private GitHub repositories or higher rate limits. |
| `TESSERACT_CMD` | Optional | Optional path to `tesseract.exe` on Windows when falling back from WinRT OCR. |

### 2. LinkedIn Developer Portal Setup

1. Open the LinkedIn Developer Portal and select or create an app.
2. Under **Products**, enable:
   - **Sign In with LinkedIn using OpenID Connect** (`openid`, `profile`, `email`)
   - **Share on LinkedIn** (`w_member_social`)
3. Under **Auth -> OAuth 2.0 settings -> Authorized redirect URLs**, add:
   `http://127.0.0.1:8765/api/linkedin/oauth/callback`

### 3. Install Dependencies & Launch in Development Mode

```powershell
cd linkedin-handler
npm install

cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # On macOS: source .venv/bin/activate
pip install -r requirements.txt pytest ruff pyinstaller
cd ..

npm run dev
```

## Running Tests & Quality Checks

```powershell
# Backend tests & lint
cd linkedin-handler/backend
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check .

# Frontend & Electron typecheck, ESLint, and Vitest
cd ..
npm run typecheck
npm run lint
npm run test
```

## Building Installers

- **Windows x64 NSIS (`LinkedIn-Handler-Setup-<version>.exe`):**
  ```powershell
  cd linkedin-handler
  npm run package:win
  ```
- **macOS Apple Silicon (`LinkedIn-Handler-macOS-arm64.dmg`):**
  ```bash
  cd linkedin-handler
  npm run package:mac:arm64
  ```
- **macOS Intel (`LinkedIn-Handler-macOS-x64.dmg`):**
  ```bash
  cd linkedin-handler
  npm run package:mac:x64
  ```

## Known Limitations

- **Unsigned Installers:** Windows installers are not Authenticode-signed (Windows Defender SmartScreen may display an Unknown Publisher warning), and macOS beta `.dmg` builds are unsigned/unnotarized (Gatekeeper may require Finder `Right-click -> Open` or `Privacy & Security -> Open Anyway`).
- **macOS Beta Status:** macOS builds have passed GitHub Actions packaging and automated backend/OCR/Keychain smoke tests; physical Apple Silicon and Intel Mac hardware verification is still required before promoting macOS out of beta.
- **LinkedIn API Boundaries:** Comment reading/creation and external post retrieval depend on LinkedIn API permissions approved for your app; when post text is unavailable, supply post context manually.
- **Local Scheduling:** Scheduled posts dispatch only while the desktop application remains running.
