import path from "node:path";

export function isSafeExternalUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

export function isAllowedIpcSender(
  senderFrameUrl: string | undefined,
  devServerUrl: string | undefined
): boolean {
  if (!senderFrameUrl) {
    return false;
  }
  try {
    const parsed = new URL(senderFrameUrl);
    if (devServerUrl) {
      const devOrigin = new URL(devServerUrl).origin;
      if (parsed.origin === devOrigin) {
        return true;
      }
    }
    return parsed.protocol === "file:";
  } catch {
    return false;
  }
}

export class AuthorizedPathRegistry {
  private readonly allowedPaths = new Set<string>();

  authorize(filePath: string): string {
    const resolved = path.resolve(filePath);
    this.allowedPaths.add(resolved);
    return resolved;
  }

  isAuthorized(filePath: string): boolean {
    const resolved = path.resolve(filePath);
    return this.allowedPaths.has(resolved);
  }

  revoke(filePath: string): void {
    this.allowedPaths.delete(path.resolve(filePath));
  }
}

export function buildSecureWebPreferences(preloadPath: string) {
  return {
    preload: preloadPath,
    contextIsolation: true,
    nodeIntegration: false,
    sandbox: true,
    webSecurity: true,
    allowRunningInsecureContent: false,
  } as const;
}
