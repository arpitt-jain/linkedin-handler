# LinkedIn Handler — Desktop Application

Cross-platform **Electron + React + FastAPI** desktop workspace with embedded **`llama.cpp`** local AI (`Qwen 3.5 4B Q4_K_M` downloaded on first launch).

See the repository root [README.md](../README.md), [CHANGELOG.md](../CHANGELOG.md), and [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) for full architecture, security, and testing details.

## Development Launch

```powershell
cd linkedin-handler
npm install
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # macOS: source .venv/bin/activate
pip install -r requirements.txt pytest ruff pyinstaller
cd ..
npm run dev
```

## Build Installers

```powershell
# Windows x64 NSIS (.exe)
npm run package:win

# macOS Apple Silicon (.dmg)
npm run package:mac:arm64

# macOS Intel x64 (.dmg)
npm run package:mac:x64
```

## Environment Variables (`linkedin-handler/.env`)

- `LINKEDIN_CLIENT_ID=<your-client-id>`
- `LINKEDIN_CLIENT_SECRET=<your-client-secret>`
- `LINKEDIN_REDIRECT_URI=http://127.0.0.1:8765/api/linkedin/oauth/callback`
- `LINKEDIN_TOKEN_ENCRYPTION_KEY=<optional-fernet-key-or-passphrase>`
- `GITHUB_TOKEN=<optional-for-private-repos>`
- `TESSERACT_CMD=<optional-path-to-tesseract.exe>`

## LinkedIn Developer Portal Configuration

1. Open [LinkedIn Developer Portal](https://www.linkedin.com/developers/apps) and select or create your app.
2. Under **Products**, enable:
   - **Sign In with LinkedIn using OpenID Connect** (`openid`, `profile`, `email`)
   - **Share on LinkedIn** (`w_member_social`)
3. Under **Auth -> OAuth 2.0 settings -> Authorized redirect URLs for your app**, add:
   `http://127.0.0.1:8765/api/linkedin/oauth/callback`
4. Copy **Client ID** and **Client Secret** into `linkedin-handler/.env` or configure them inside the **Settings** page in the app.
