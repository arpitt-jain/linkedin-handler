import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  AuthorizedPathRegistry,
  buildSecureWebPreferences,
  isAllowedIpcSender,
  isSafeExternalUrl,
} from "../../electron/security";

describe("Electron IPC and BrowserWindow security", () => {
  it("enforces contextIsolation, sandbox, webSecurity, and disables nodeIntegration", () => {
    const prefs = buildSecureWebPreferences(path.resolve("dist-electron/preload.js"));
    expect(prefs.contextIsolation).toBe(true);
    expect(prefs.nodeIntegration).toBe(false);
    expect(prefs.sandbox).toBe(true);
    expect(prefs.webSecurity).toBe(true);
    expect(prefs.allowRunningInsecureContent).toBe(false);
  });

  it("blocks dangerous external URL protocols and allows only http/https", () => {
    expect(isSafeExternalUrl("https://www.linkedin.com/oauth/v2/authorization")).toBe(true);
    expect(isSafeExternalUrl("http://127.0.0.1:8765/api/linkedin/oauth/callback")).toBe(true);
    expect(isSafeExternalUrl("file:///C:/Windows/System32/cmd.exe")).toBe(false);
    expect(isSafeExternalUrl("javascript:alert(1)")).toBe(false);
    expect(isSafeExternalUrl("ms-msdt:/id")).toBe(false);
  });

  it("restricts IPC senders to the packaged file:// origin or configured Vite dev server", () => {
    const devUrl = "http://localhost:5173";
    expect(isAllowedIpcSender("http://localhost:5173/", devUrl)).toBe(true);
    expect(isAllowedIpcSender("http://localhost:5173/index.html#settings", devUrl)).toBe(true);
    expect(
      isAllowedIpcSender(
        "file:///C:/Program%20Files/LinkedIn%20Handler/resources/app.asar/dist/index.html",
        undefined
      )
    ).toBe(true);

    expect(isAllowedIpcSender("https://evil.example.com/phish", devUrl)).toBe(false);
    expect(isAllowedIpcSender("http://localhost:9999/", devUrl)).toBe(false);
    expect(isAllowedIpcSender(undefined, devUrl)).toBe(false);
    expect(isAllowedIpcSender("not-a-valid-url", devUrl)).toBe(false);
  });

  it("restricts uploadFilePath IPC to files explicitly picked via native dialog", () => {
    const registry = new AuthorizedPathRegistry();
    expect(registry.isAuthorized("C:\\Users\\test\\.env")).toBe(false);

    const allowed = registry.authorize("C:\\Users\\test\\cert.pdf");
    expect(registry.isAuthorized(allowed)).toBe(true);
    expect(registry.isAuthorized("C:\\Users\\test\\other.pdf")).toBe(false);
  });
});
