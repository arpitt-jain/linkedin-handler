# LinkedIn Handler — Windows Desktop Application

Personal AI-powered LinkedIn desktop management application built with **Electron**, **TypeScript + React**, **FastAPI**, and local **Ollama (`qwen3.5:4b`)**, reusing verified AI agents and LinkedIn API clients from `linkedin_pilot`.

## Windows Development Launch Command

```powershell
cd linkedin-handler
npm run dev
```

## Build Windows Installer

```powershell
cd linkedin-handler
npm run package:win
```

Output installer: `linkedin-handler/release/LinkedIn-Handler-Setup-1.0.0.exe`

## Environment Variables (`linkedin-handler/.env`)

- `OLLAMA_BASE_URL=http://localhost:11434`
- `OLLAMA_MODEL=qwen3.5:4b`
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
4. Copy **Client ID** and **Client Secret** into `linkedin-handler/.env` or the **LinkedIn Account** page inside the app.
