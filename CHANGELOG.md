# Changelog

All notable releases and changes for **LinkedIn Handler** are documented in this file.

## [1.1.0-beta.1] - 2026-12-26

### Added
- **macOS Support (Apple Silicon `arm64` & Intel `x64` — Beta):**
  - Added `.dmg` packaging targets (`package:mac:arm64`, `package:mac:x64`) in Electron Builder.
  - Integrated bundled `llama.cpp` runtime with Metal GPU support and CPU fallback on macOS.
  - Added macOS Login Keychain protection (`KEYCHAIN:` marker) while preserving Windows DPAPI behavior.
  - Added native Apple Vision OCR (`linkedin-handler-ocr` Swift CLI) for macOS certificate image extraction.
  - Added macOS application data directory support (`~/Library/Application Support/LinkedInHandler`) and `linkedinhandler://` OAuth URL handling.
  - Added GitHub Actions workflow `.github/workflows/macos-build.yml` for automated `macos-15` (`arm64`) and `macos-15-intel` (`x64`) packaging and smoke testing.
- **Developer & Typing Cleanup:**
  - Consolidated `StructuredGenerationResult`, `AIIncompleteResponseError`, and `AIValidationError` exports inside `pilot_reuse.py` with Python 3.13 `TYPE_CHECKING` type aliases.

### Notes
- macOS installers are unsigned/unnotarized beta builds; physical Apple Silicon and Intel Mac hardware testing remains outstanding.
- Stable Windows distribution remains `v1.0.1` (`LinkedIn-Handler-Setup-1.0.1.exe`).

## [1.0.1] - 2026-12-23

### Fixed & Improved
- Separated active LinkedIn OAuth `CONNECTED` status cleanly from historical `linkedin.oauth.denied` audit logs.
- Highlighted the latest `linkedin.oauth.connected` event and added audit history filters (`All`, `Errors`, `Successful`).
- Preserved connected account credentials, local SQLite records, and `%LOCALAPPDATA%\LinkedInHandler\models` across upgrades.
- Replaced contaminated `LinkedIn-Handler-v1.0.1-source.zip` with sanitized source archive (`374,971` bytes, SHA-256 `34fd5a9d287071847cdbfa1425340488bb8719c6f382454f3fba0a65de03a76f`).

## [1.0.0] - 2026-12-22

### Initial Standalone Windows Release
- Bundled Electron 35 + React 19 desktop workspace and FastAPI local backend.
- Integrated standalone `llama.cpp` Windows runtime (`vulkan-x64` + CPU fallback) with first-launch resumable, SHA-256-verified GGUF downloads (`Qwen3.5 4B Q4_K_M`, ~2.74 GB).
- Draft-first GitHub repository analysis (6-stage progress) and Certificate OCR automation (`PDF`, `PNG`, `JPG`) with SHA-256 duplicate prevention.
- Unicode plain-text LinkedIn formatting (`format_linkedin_post()`), local scheduling queue, permission-aware comment drafting, and official LinkedIn OAuth 2.0 integration.
