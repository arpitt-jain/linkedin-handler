import fs from "node:fs";
import path from "node:path";
import { app, BrowserWindow, dialog, ipcMain, shell } from "electron";
import { BackendHandle, startLocalBackend } from "./backendManager";
import {
  AuthorizedPathRegistry,
  buildSecureWebPreferences,
  isAllowedIpcSender,
  isSafeExternalUrl,
} from "./security";

let mainWindow: BrowserWindow | null = null;
let backendHandle: BackendHandle | null = null;
const authorizedPaths = new AuthorizedPathRegistry();

function assertTrustedIpcSender(event: Electron.IpcMainInvokeEvent): void {
  if (!mainWindow || event.sender !== mainWindow.webContents) {
    throw new Error("Rejected IPC call from untrusted WebContents.");
  }
  if (!isAllowedIpcSender(event.senderFrame?.url, process.env.ELECTRON_RENDERER_URL)) {
    throw new Error("Rejected IPC call from unauthorized frame URL.");
  }
}

type IpcApiResult =
  | { ok: true; data: unknown }
  | { ok: false; error: { code: string; message: string; status: number } };

async function parseBackendResponse(resp: Response, fallbackLabel: string): Promise<IpcApiResult> {
  const text = await resp.text();
  let parsed: unknown;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = { message: text };
  }

  if (!resp.ok) {
    const errObj = parsed as {
      error?: { code?: string; message?: string };
      detail?: string;
      message?: string;
    } | null;
    const code = errObj?.error?.code || "backend_error";
    const message =
      errObj?.error?.message ||
      errObj?.detail ||
      errObj?.message ||
      `${fallbackLabel} (${resp.status})`;
    return {
      ok: false,
      error: { code, message, status: resp.status },
    };
  }
  return { ok: true, data: parsed };
}

async function callBackendJson(
  endpoint: string,
  method: string = "GET",
  body?: unknown
): Promise<IpcApiResult> {
  if (!backendHandle) {
    return {
      ok: false,
      error: { code: "backend_unavailable", message: "Local backend is not running.", status: 503 },
    };
  }
  const headers: Record<string, string> = {
    "X-Desktop-Token": backendHandle.desktopToken,
  };
  let payload: string | undefined;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  try {
    const resp = await fetch(`${backendHandle.baseUrl}${endpoint}`, {
      method,
      headers,
      body: payload,
    });
    return await parseBackendResponse(resp, "Backend request failed");
  } catch (err) {
    return {
      ok: false,
      error: {
        code: "backend_unreachable",
        message: err instanceof Error ? err.message : "Could not reach local backend.",
        status: 503,
      },
    };
  }
}

async function callBackendUpload(
  endpoint: string,
  filename: string,
  bytes: Uint8Array,
  fields?: Record<string, string>
): Promise<IpcApiResult> {
  if (!backendHandle) {
    return {
      ok: false,
      error: { code: "backend_unavailable", message: "Local backend is not running.", status: 503 },
    };
  }
  const form = new FormData();
  const blob = new Blob([Buffer.from(bytes)]);
  form.append("file", blob, filename);
  if (fields) {
    for (const [k, v] of Object.entries(fields)) {
      form.append(k, v);
    }
  }
  try {
    const resp = await fetch(`${backendHandle.baseUrl}${endpoint}`, {
      method: "POST",
      headers: {
        "X-Desktop-Token": backendHandle.desktopToken,
      },
      body: form,
    });
    return await parseBackendResponse(resp, "Upload failed");
  } catch (err) {
    return {
      ok: false,
      error: {
        code: "backend_unreachable",
        message: err instanceof Error ? err.message : "Could not reach local backend.",
        status: 503,
      },
    };
  }
}

function registerIpcHandlers(): void {
  ipcMain.handle(
    "api:request",
    async (event, args: { endpoint: string; method?: string; body?: unknown }) => {
      assertTrustedIpcSender(event);
      return callBackendJson(args.endpoint, args.method || "GET", args.body);
    }
  );

  ipcMain.handle(
    "api:uploadBytes",
    async (
      event,
      args: {
        endpoint: string;
        filename: string;
        bytes: number[];
        fields?: Record<string, string>;
      }
    ) => {
      assertTrustedIpcSender(event);
      return callBackendUpload(
        args.endpoint,
        args.filename,
        Uint8Array.from(args.bytes),
        args.fields
      );
    }
  );

  ipcMain.handle(
    "api:uploadFilePath",
    async (
      event,
      args: {
        endpoint: string;
        filePath: string;
        fields?: Record<string, string>;
      }
    ) => {
      assertTrustedIpcSender(event);
      const resolved = path.resolve(args.filePath);
      if (!authorizedPaths.isAuthorized(resolved)) {
        return {
          ok: false,
          error: {
            code: "unauthorized_path",
            message:
              "Unauthorized file path. Select files via the native file picker or drag-and-drop.",
            status: 403,
          },
        } satisfies IpcApiResult;
      }
      const buffer = await fs.promises.readFile(resolved);
      return callBackendUpload(
        args.endpoint,
        path.basename(resolved),
        new Uint8Array(buffer),
        args.fields
      );
    }
  );

  ipcMain.handle(
    "dialog:pickFile",
    async (
      event,
      args: { title: string; filters: Array<{ name: string; extensions: string[] }> }
    ) => {
      assertTrustedIpcSender(event);
      if (!mainWindow) {
        return null;
      }
      const res = await dialog.showOpenDialog(mainWindow, {
        title: args.title,
        properties: ["openFile"],
        filters: args.filters,
      });
      if (res.canceled || res.filePaths.length === 0) {
        return null;
      }
      const picked = authorizedPaths.authorize(res.filePaths[0]);
      const stat = await fs.promises.stat(picked);
      return {
        filePath: picked,
        filename: path.basename(picked),
        sizeBytes: stat.size,
      };
    }
  );

  ipcMain.handle("shell:openExternal", async (event, url: string) => {
    assertTrustedIpcSender(event);
    if (!isSafeExternalUrl(url)) {
      throw new Error("Blocked unsafe external URL.");
    }
    await shell.openExternal(url);
    return true;
  });

  ipcMain.handle("window:focus", (event) => {
    assertTrustedIpcSender(event);
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
    return true;
  });
}

function resolveAppIcon(): string | undefined {
  const iconFile = process.platform === "win32" ? "icon.ico" : "icon.png";
  const candidates = [
    path.join(__dirname, "..", "build", iconFile),
    path.join(process.resourcesPath || "", iconFile),
  ];
  return candidates.find((p) => p && fs.existsSync(p));
}

async function createMainWindow(): Promise<void> {
  mainWindow = new BrowserWindow({
    width: 1380,
    height: 880,
    minWidth: 1024,
    minHeight: 700,
    backgroundColor: "#0c0c0e",
    title: "LinkedIn Handler",
    icon: resolveAppIcon(),
    autoHideMenuBar: true,
    webPreferences: buildSecureWebPreferences(path.join(__dirname, "preload.js")),
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (isSafeExternalUrl(url)) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });

  mainWindow.webContents.on("will-navigate", (event, targetUrl) => {
    const devUrl = process.env.ELECTRON_RENDERER_URL;
    if (devUrl && targetUrl.startsWith(devUrl)) {
      return;
    }
    if (targetUrl.startsWith("file://")) {
      return;
    }
    event.preventDefault();
    if (isSafeExternalUrl(targetUrl)) {
      void shell.openExternal(targetUrl);
    }
  });

  const devServerUrl = process.env.ELECTRON_RENDERER_URL;
  if (devServerUrl) {
    await mainWindow.loadURL(devServerUrl);
  } else {
    const indexHtml = path.join(__dirname, "..", "dist", "index.html");
    await mainWindow.loadFile(indexHtml);
  }

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

app.whenReady().then(async () => {
  try {
    backendHandle = await startLocalBackend();
    registerIpcHandlers();
    await createMainWindow();
  } catch (err) {
    dialog.showErrorBox(
      "LinkedIn Handler Startup Error",
      err instanceof Error ? err.message : String(err)
    );
    app.quit();
  }

  app.on("activate", () => {
    if (process.platform === "darwin" && mainWindow === null && backendHandle) {
      void createMainWindow();
    }
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("will-quit", async () => {
  if (backendHandle) {
    await backendHandle.stop();
    backendHandle = null;
  }
});
