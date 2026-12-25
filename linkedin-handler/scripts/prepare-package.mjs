import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const handlerRoot = path.resolve(__dirname, "..");
const repoRoot = path.resolve(handlerRoot, "..");
const pilotBackendApp = path.join(repoRoot, "backend", "app");
const backendDir = path.join(handlerRoot, "backend");
const pilotSharedRoot = path.join(backendDir, "pilot_shared");
const pilotSharedApp = path.join(pilotSharedRoot, "app");
const llamaRuntimeDir = path.join(backendDir, "llama_runtime");

const LLAMA_RELEASE_TAG = "b13603";
const WIN_LLAMA_ASSET_NAME = `llama-${LLAMA_RELEASE_TAG}-bin-win-vulkan-x64.zip`;
const WIN_LLAMA_ASSET_URL = `https://github.com/ggml-org/llama.cpp/releases/download/${LLAMA_RELEASE_TAG}/${WIN_LLAMA_ASSET_NAME}`;
const WIN_LLAMA_ASSET_SHA256 = "a29d9bf366af4c9f0c4d712990ebe2f867567b616746e66c341cc75465271b70";

const MAC_ARM64_ASSET_NAME = `llama-${LLAMA_RELEASE_TAG}-bin-macos-arm64.tar.gz`;
const MAC_ARM64_ASSET_URL = `https://github.com/ggml-org/llama.cpp/releases/download/${LLAMA_RELEASE_TAG}/${MAC_ARM64_ASSET_NAME}`;
const MAC_ARM64_ASSET_SHA256 = "31e72f2d28112a66f9e74eba0fee6a46d84c58bcd55a7d61022d164d59a79287";

const isWin = process.platform === "win32";
const isMac = process.platform === "darwin";

function parseTargetArch() {
  const cliArg = process.argv.find((a) => a.startsWith("--arch="));
  if (cliArg) {
    return cliArg.split("=", 2)[1];
  }
  if (process.env.TARGET_ARCH) {
    return process.env.TARGET_ARCH;
  }
  return process.arch;
}

const targetArch = parseTargetArch();

function resolvePythonExecutable() {
  const venvPython = isWin
    ? path.join(backendDir, ".venv", "Scripts", "python.exe")
    : path.join(backendDir, ".venv", "bin", "python");
  if (fs.existsSync(venvPython)) {
    return venvPython;
  }
  return isWin ? "python" : "python3";
}

function copyDirRecursive(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    if (entry.name === "__pycache__" || entry.name.endsWith(".pyc")) {
      continue;
    }
    const srcPath = path.join(src, entry.name);
    const dstPath = path.join(dst, entry.name);
    if (entry.isDirectory()) {
      copyDirRecursive(srcPath, dstPath);
    } else {
      fs.copyFileSync(srcPath, dstPath);
    }
  }
}

function stageSharedPilotModules() {
  if (!fs.existsSync(pilotBackendApp)) {
    throw new Error(`Expected reusable linkedin_pilot backend at ${pilotBackendApp}`);
  }
  fs.rmSync(pilotSharedRoot, { recursive: true, force: true });
  fs.mkdirSync(pilotSharedApp, { recursive: true });
  fs.copyFileSync(path.join(pilotBackendApp, "__init__.py"), path.join(pilotSharedApp, "__init__.py"));

  for (const sub of ["ai", "agents", "linkedin", "core"]) {
    copyDirRecursive(path.join(pilotBackendApp, sub), path.join(pilotSharedApp, sub));
  }
  console.log(`[package] Staged reusable linkedin_pilot modules into ${pilotSharedApp}`);
}

function ensureWindowsLlamaRuntime() {
  const serverExe = path.join(llamaRuntimeDir, "llama-server.exe");
  if (fs.existsSync(serverExe)) {
    const dllCount = fs
      .readdirSync(llamaRuntimeDir)
      .filter((name) => name.toLowerCase().endsWith(".dll")).length;
    if (dllCount > 0) {
      console.log(`[package] Verified cached llama.cpp runtime (${dllCount} DLLs) at ${llamaRuntimeDir}`);
      return;
    }
  }

  console.log(`[package] Fetching llama.cpp ${LLAMA_RELEASE_TAG} Windows runtime...`);
  const pythonExe = resolvePythonExecutable();
  const pyScript = `
import hashlib, httpx, io, zipfile
from pathlib import Path
out_dir = Path(r"""${llamaRuntimeDir}""")
out_dir.mkdir(parents=True, exist_ok=True)
with httpx.Client(timeout=120.0, follow_redirects=True) as client:
    resp = client.get("${WIN_LLAMA_ASSET_URL}")
    resp.raise_for_status()
    raw = resp.content
digest = hashlib.sha256(raw).hexdigest()
if digest != "${WIN_LLAMA_ASSET_SHA256}":
    raise RuntimeError(f"Checksum mismatch for llama.cpp archive: {digest}")
with zipfile.ZipFile(io.BytesIO(raw)) as zf:
    for info in zf.infolist():
        name = Path(info.filename).name
        if name == "llama-server.exe" or name.lower().endswith(".dll"):
            (out_dir / name).write_bytes(zf.read(info.filename))
print("Verified and extracted llama-server.exe")
`;
  execFileSync(pythonExe, ["-c", pyScript], { cwd: backendDir, stdio: "inherit" });
}

function ensureMacLlamaRuntime() {
  const serverBin = path.join(llamaRuntimeDir, "llama-server");
  if (fs.existsSync(serverBin)) {
    fs.chmodSync(serverBin, 0o755);
    console.log(`[package] Using pre-staged macOS llama-server (${targetArch}) at ${serverBin}`);
    return;
  }

  if (targetArch === "arm64") {
    console.log(`[package] Fetching llama.cpp ${LLAMA_RELEASE_TAG} macOS ARM64 Metal runtime...`);
    const pythonExe = resolvePythonExecutable();
    const archivePath = path.join(backendDir, MAC_ARM64_ASSET_NAME);
    const extractDir = path.join(backendDir, ".llama_extract_tmp");
    fs.rmSync(extractDir, { recursive: true, force: true });
    fs.mkdirSync(extractDir, { recursive: true });
    fs.mkdirSync(llamaRuntimeDir, { recursive: true });

    const fetchScript = `
import hashlib, httpx
from pathlib import Path
dest = Path(${JSON.stringify(archivePath)})
with httpx.Client(timeout=120.0, follow_redirects=True) as client:
    resp = client.get(${JSON.stringify(MAC_ARM64_ASSET_URL)})
    resp.raise_for_status()
    raw = resp.content
digest = hashlib.sha256(raw).hexdigest()
if digest != ${JSON.stringify(MAC_ARM64_ASSET_SHA256)}:
    raise RuntimeError(f"Checksum mismatch for macOS llama.cpp archive: {digest}")
dest.write_bytes(raw)
`;
    execFileSync(pythonExe, ["-c", fetchScript], { cwd: backendDir, stdio: "inherit" });
    execFileSync("tar", ["-xzf", archivePath, "-C", extractDir], { stdio: "inherit" });
    execFileSync(
      "bash",
      [
        "-lc",
        `find ${JSON.stringify(extractDir)} \\( -name "llama-server" -o -name "*.dylib" -o -name "*.metal" -o -name "*.metallib" \\) -exec cp -fL {} ${JSON.stringify(llamaRuntimeDir)}/ \\; && chmod 755 ${JSON.stringify(serverBin)}`,
      ],
      { stdio: "inherit" }
    );
    fs.rmSync(extractDir, { recursive: true, force: true });
    fs.rmSync(archivePath, { force: true });
    if (!fs.existsSync(serverBin)) {
      throw new Error(`macOS llama-server binary missing after extraction at ${serverBin}`);
    }
    return;
  }

  // Intel x64 fallback: compile llama-server with Metal + CPU support directly from upstream b13603 tag
  console.log(`[package] Building llama.cpp ${LLAMA_RELEASE_TAG} for macOS ${targetArch} (Metal + CPU)...`);
  const srcCloneDir = path.join(backendDir, ".llama_src_tmp");
  const buildTmpDir = path.join(srcCloneDir, "build");
  fs.rmSync(srcCloneDir, { recursive: true, force: true });
  fs.mkdirSync(llamaRuntimeDir, { recursive: true });
  execFileSync(
    "git",
    ["clone", "--depth", "1", "--branch", LLAMA_RELEASE_TAG, "https://github.com/ggml-org/llama.cpp.git", srcCloneDir],
    { stdio: "inherit" }
  );
  execFileSync(
    "cmake",
    [
      "-B",
      buildTmpDir,
      "-S",
      srcCloneDir,
      "-DCMAKE_BUILD_TYPE=Release",
      `-DCMAKE_OSX_ARCHITECTURES=${targetArch === "x64" ? "x86_64" : targetArch}`,
      "-DBUILD_SHARED_LIBS=OFF",
      "-DGGML_METAL=ON",
      "-DGGML_METAL_EMBED_LIBRARY=ON",
      "-DLLAMA_BUILD_SERVER=ON",
      "-DLLAMA_BUILD_TESTS=OFF",
      "-DLLAMA_BUILD_EXAMPLES=OFF",
      "-DLLAMA_CURL=OFF",
    ],
    { stdio: "inherit" }
  );
  execFileSync("cmake", ["--build", buildTmpDir, "--target", "llama-server", "-j"], {
    stdio: "inherit",
  });
  execFileSync(
    "bash",
    [
      "-lc",
      `find ${JSON.stringify(buildTmpDir)} -type f -name "llama-server" -exec cp -f {} ${JSON.stringify(serverBin)} \\; && chmod 755 ${JSON.stringify(serverBin)}`,
    ],
    { stdio: "inherit" }
  );
  fs.rmSync(srcCloneDir, { recursive: true, force: true });
  if (!fs.existsSync(serverBin)) {
    throw new Error(`Failed to produce macOS x64 llama-server binary at ${serverBin}`);
  }
}

function ensureVcRuntimeInLlamaDir() {
  if (!isWin) {
    return;
  }
  const sys32 = path.join(process.env.SystemRoot || "C:\\Windows", "System32");
  const required = ["vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"];
  for (const dll of required) {
    const src = path.join(sys32, dll);
    const dst = path.join(llamaRuntimeDir, dll);
    if (fs.existsSync(src)) {
      fs.copyFileSync(src, dst);
    } else if (!fs.existsSync(dst)) {
      throw new Error(`Required Windows C++ runtime DLL not found for standalone llama.cpp bundle: ${src}`);
    }
  }
  console.log(`[package] Bundled MSVC runtime DLLs (${required.join(", ")}) into ${llamaRuntimeDir}`);
}

function buildBackendBinary() {
  const pythonExe = resolvePythonExecutable();

  try {
    execFileSync(pythonExe, ["-m", "PyInstaller", "--version"], { stdio: "ignore" });
  } catch {
    console.log("[package] Installing PyInstaller into backend environment...");
    execFileSync(pythonExe, ["-m", "pip", "install", "pyinstaller"], {
      cwd: backendDir,
      stdio: "inherit",
    });
  }

  const distPath = path.join(backendDir, "dist");
  const buildPath = path.join(backendDir, "build");
  fs.rmSync(distPath, { recursive: true, force: true });
  fs.rmSync(buildPath, { recursive: true, force: true });

  const addDataSep = isWin ? ";" : ":";
  const pyinstallerArgs = [
    "-m",
    "PyInstaller",
    "--noconfirm",
    "--onedir",
    "--console",
    "--name",
    "linkedin-handler-backend",
    "--paths",
    backendDir,
    "--paths",
    pilotSharedRoot,
    "--add-data",
    `${pilotSharedApp}${addDataSep}pilot_shared/app`,
    "--collect-all",
    "uvicorn",
    "--collect-all",
    "pypdfium2",
    "--hidden-import",
    "sqlalchemy.dialects.sqlite",
    "--hidden-import",
    "app.ai.client",
    "--hidden-import",
    "app.ai.untrusted",
    "--hidden-import",
    "app.agents.schemas",
    "--hidden-import",
    "app.agents.project_intelligence",
    "--hidden-import",
    "app.agents.linkedin_post_writer",
    "--hidden-import",
    "app.agents.engagement_assistant",
    "--hidden-import",
    "app.core.config",
    "--hidden-import",
    "app.core.exceptions",
    "--hidden-import",
    "app.core.logging",
    "--hidden-import",
    "app.linkedin.client",
    "--hidden-import",
    "app.linkedin.crypto",
    path.join(backendDir, "run_server.py"),
  ];

  console.log(`[package] Building standalone backend executable via PyInstaller (${process.platform}/${targetArch})...`);
  execFileSync(pythonExe, pyinstallerArgs, {
    cwd: backendDir,
    stdio: "inherit",
  });
  console.log("[package] Backend executable built at backend/dist/linkedin-handler-backend/");
}

function buildMacVisionOcrHelper() {
  if (!isMac) {
    return;
  }
  const swiftSrc = path.join(handlerRoot, "scripts", "macos_vision_ocr.swift");
  const outBin = path.join(backendDir, "dist", "linkedin-handler-backend", "linkedin-handler-ocr");
  const swiftTarget =
    targetArch === "arm64" ? "arm64-apple-macos13.0" : "x86_64-apple-macos13.0";

  console.log(`[package] Compiling native macOS Vision OCR helper (${swiftTarget})...`);
  execFileSync("xcrun", ["swiftc", "-O", "-target", swiftTarget, swiftSrc, "-o", outBin], {
    stdio: "inherit",
  });
  fs.chmodSync(outBin, 0o755);
  console.log(`[package] Compiled macOS Vision OCR helper at ${outBin}`);
}

stageSharedPilotModules();
if (isWin) {
  ensureWindowsLlamaRuntime();
  ensureVcRuntimeInLlamaDir();
} else if (isMac) {
  ensureMacLlamaRuntime();
}
buildBackendBinary();
buildMacVisionOcrHelper();
