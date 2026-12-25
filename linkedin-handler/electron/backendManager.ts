import { ChildProcess, spawn } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { app } from "electron";

export interface BackendHandle {
  baseUrl: string;
  desktopToken: string;
  stop: () => Promise<void>;
}

function resolveBackendLaunch(port: number, desktopToken: string): {
  command: string;
  args: string[];
  cwd: string;
  env: NodeJS.ProcessEnv;
} {
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    LINKEDIN_HANDLER_HOST: "127.0.0.1",
    LINKEDIN_HANDLER_PORT: String(port),
    DESKTOP_API_SECRET: desktopToken,
    PYTHONUNBUFFERED: "1",
  };

  if (app.isPackaged) {
    const exeName =
      process.platform === "win32" ? "linkedin-handler-backend.exe" : "linkedin-handler-backend";
    const packagedExe = path.join(process.resourcesPath, "backend", exeName);
    if (!fs.existsSync(packagedExe)) {
      throw new Error(`Packaged backend binary not found at ${packagedExe}`);
    }
    if (process.platform !== "win32") {
      try {
        fs.chmodSync(packagedExe, 0o755);
      } catch {
        // Ignore chmod failure on read-only mount if already executable
      }
    }
    return {
      command: packagedExe,
      args: [],
      cwd: path.dirname(packagedExe),
      env,
    };
  }

  const projectRoot = path.resolve(__dirname, "..");
  const backendDir = path.join(projectRoot, "backend");
  const venvPython =
    process.platform === "win32"
      ? path.join(backendDir, ".venv", "Scripts", "python.exe")
      : path.join(backendDir, ".venv", "bin", "python");
  const fallbackPython = process.platform === "win32" ? "python" : "python3";
  const pythonCmd = fs.existsSync(venvPython) ? venvPython : fallbackPython;

  return {
    command: pythonCmd,
    args: ["run_server.py"],
    cwd: backendDir,
    env,
  };
}

async function waitForHealth(baseUrl: string, timeoutMs: number): Promise<void> {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    try {
      const resp = await fetch(`${baseUrl}/health`);
      if (resp.ok) {
        return;
      }
    } catch {
      // Backend still booting
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`Local backend did not become healthy within ${timeoutMs}ms.`);
}

export async function startLocalBackend(): Promise<BackendHandle> {
  const port = Number(process.env.LINKEDIN_HANDLER_PORT || "8765");
  const baseUrl = `http://127.0.0.1:${port}`;
  const desktopToken = crypto.randomBytes(32).toString("hex");
  const launch = resolveBackendLaunch(port, desktopToken);

  const proc: ChildProcess = spawn(launch.command, launch.args, {
    cwd: launch.cwd,
    env: launch.env,
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: process.platform === "win32",
  });

  let stderrTail = "";
  proc.stdout?.on("data", (chunk: Buffer) => {
    const line = chunk.toString("utf8").trim();
    if (line) {
      console.log(`[backend] ${line}`);
    }
  });
  proc.stderr?.on("data", (chunk: Buffer) => {
    const line = chunk.toString("utf8").trim();
    if (line) {
      stderrTail = `${stderrTail}\n${line}`.slice(-2000);
      console.error(`[backend] ${line}`);
    }
  });

  proc.on("exit", (code) => {
    if (code !== null && code !== 0) {
      console.error(`[backend] exited prematurely with code ${code}`);
    }
  });

  try {
    await waitForHealth(baseUrl, 25000);
  } catch (err) {
    proc.kill();
    throw new Error(
      `Failed to start local backend: ${err instanceof Error ? err.message : String(err)}\n${stderrTail}`,
      { cause: err }
    );
  }

  return {
    baseUrl,
    desktopToken,
    stop: async () => {
      if (!proc.killed) {
        proc.kill();
      }
    },
  };
}
