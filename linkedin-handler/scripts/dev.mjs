import { spawn } from "node:child_process";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

function runCommand(cmd, args, extraEnv = {}) {
  const cleanEnv = { ...process.env, ...extraEnv };
  delete cleanEnv.ELECTRON_RUN_AS_NODE;
  return spawn(cmd, args, {
    cwd: rootDir,
    env: cleanEnv,
    stdio: "inherit",
    shell: process.platform === "win32",
  });
}

async function waitForUrl(url, timeoutMs = 20000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    try {
      const resp = await fetch(url);
      if (resp.ok || resp.status < 500) {
        return;
      }
    } catch {
      // keep polling
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function main() {
  console.log("[dev] Building Electron TypeScript files...");
  const tscProc = runCommand("npx", ["tsc", "-p", "tsconfig.electron.json"]);
  const tscCode = await new Promise((resolve) => tscProc.on("exit", resolve));
  if (tscCode !== 0) {
    process.exit(tscCode ?? 1);
  }

  console.log("[dev] Starting Vite renderer dev server...");
  const viteProc = runCommand("npx", ["vite", "--host", "127.0.0.1", "--port", "5173"]);

  const cleanup = () => {
    if (!viteProc.killed) {
      viteProc.kill();
    }
  };
  process.on("SIGINT", cleanup);
  process.on("SIGTERM", cleanup);

  await waitForUrl("http://127.0.0.1:5173");

  console.log("[dev] Launching Electron desktop window...");
  const electronProc = runCommand("npx", ["electron", "."], {
    ELECTRON_RENDERER_URL: "http://127.0.0.1:5173",
  });

  electronProc.on("exit", (code) => {
    cleanup();
    process.exit(code ?? 0);
  });
}

main().catch((err) => {
  console.error("[dev] Fatal error:", err);
  process.exit(1);
});
