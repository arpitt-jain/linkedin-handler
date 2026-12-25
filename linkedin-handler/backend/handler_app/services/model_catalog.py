"""Verified GGUF model manifest, Windows hardware detection, and persistent SHA256 verification."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ModelSpec:
    model_id: str
    display_name: str
    family: str
    quantization: str
    repo_id: str
    filename: str
    download_url: str
    size_bytes: int
    sha256: str
    min_ram_gb: float
    recommended_vram_gb: float
    description: str


MODEL_CATALOG: list[ModelSpec] = [
    ModelSpec(
        model_id="qwen3.5-4b-q4_k_m",
        display_name="Qwen 3.5 4B (Q4_K_M)",
        family="Qwen3.5",
        quantization="Q4_K_M",
        repo_id="unsloth/Qwen3.5-4B-GGUF",
        filename="Qwen3.5-4B-Q4_K_M.gguf",
        download_url="https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf",
        size_bytes=2740937888,
        sha256="00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4",
        min_ram_gb=8.0,
        recommended_vram_gb=3.5,
        description="Best writing quality & structured JSON extraction (recommended for >=12 GB RAM or 4 GB+ GPU).",
    ),
    ModelSpec(
        model_id="qwen2.5-3b-instruct-q4_k_m",
        display_name="Qwen 2.5 3B Instruct (Q4_K_M)",
        family="Qwen2.5",
        quantization="Q4_K_M",
        repo_id="Qwen/Qwen2.5-3B-Instruct-GGUF",
        filename="qwen2.5-3b-instruct-q4_k_m.gguf",
        download_url="https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
        size_bytes=2104932768,
        sha256="626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d",
        min_ram_gb=6.0,
        recommended_vram_gb=2.5,
        description="Balanced speed and accuracy for 8 GB laptops or CPU-only inference.",
    ),
    ModelSpec(
        model_id="qwen2.5-1.5b-instruct-q4_k_m",
        display_name="Qwen 2.5 1.5B Instruct (Q4_K_M)",
        family="Qwen2.5",
        quantization="Q4_K_M",
        repo_id="Qwen/Qwen2.5-1.5B-Instruct-GGUF",
        filename="qwen2.5-1.5b-instruct-q4_k_m.gguf",
        download_url="https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
        size_bytes=1117320736,
        sha256="6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
        min_ram_gb=4.0,
        recommended_vram_gb=1.5,
        description="Lightweight fast model for lower-RAM systems or smaller downloads.",
    ),
]

MODEL_BY_ID: dict[str, ModelSpec] = {m.model_id: m for m in MODEL_CATALOG}
DEFAULT_MODEL_ID = "qwen3.5-4b-q4_k_m"

_VULKAN_DEVICE_RE = re.compile(
    r"^\s*(Vulkan\d+):\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)",
    re.MULTILINE,
)
_METAL_DEVICE_RE = re.compile(
    r"^\s*(MTL\d+):\s*(.+?)(?:\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\))?\s*$",
    re.MULTILINE,
)


def get_model_spec(model_id: str | None) -> ModelSpec:
    if model_id and model_id in MODEL_BY_ID:
        return MODEL_BY_ID[model_id]
    return MODEL_BY_ID[DEFAULT_MODEL_ID]


def _get_windows_memory_gb() -> tuple[float, float]:
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
            total = round(stat.ullTotalPhys / (1024**3), 2)
            avail = round(stat.ullAvailPhys / (1024**3), 2)
            return total, avail
    return 8.0, 4.0


def _get_macos_memory_gb() -> tuple[float, float]:
    total_gb = 8.0
    avail_gb = 4.0
    try:
        mem_proc = subprocess.run(
            ["sysctl", "-n", "hw.memsize"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if mem_proc.returncode == 0 and mem_proc.stdout.strip().isdigit():
            total_bytes = int(mem_proc.stdout.strip())
            total_gb = round(total_bytes / (1024**3), 2)
            avail_gb = round(total_gb * 0.55, 2)
        vm_proc = subprocess.run(
            ["vm_stat"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if vm_proc.returncode == 0:
            ps_match = re.search(r"page size of (\d+) bytes", vm_proc.stdout)
            page_size = int(ps_match.group(1)) if ps_match else 16384
            free_pages = 0
            for label in ("Pages free:", "Pages inactive:", "Pages speculative:"):
                m = re.search(rf"{re.escape(label)}\s+(\d+)\.", vm_proc.stdout)
                if m:
                    free_pages += int(m.group(1))
            if free_pages > 0:
                avail_gb = round((free_pages * page_size) / (1024**3), 2)
    except Exception:
        pass
    return total_gb, min(total_gb, avail_gb)


def _get_system_memory_gb() -> tuple[float, float]:
    if os.name == "nt":
        return _get_windows_memory_gb()
    if sys.platform == "darwin":
        return _get_macos_memory_gb()
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        text = meminfo.read_text(encoding="utf-8", errors="replace")
        tot_m = re.search(r"MemTotal:\s+(\d+)\s+kB", text)
        avail_m = re.search(r"MemAvailable:\s+(\d+)\s+kB", text)
        total = round(int(tot_m.group(1)) / (1024**2), 2) if tot_m else 8.0
        avail = round(int(avail_m.group(1)) / (1024**2), 2) if avail_m else round(total * 0.5, 2)
        return total, avail
    return 8.0, 4.0


def _get_cpu_name() -> str:
    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except Exception:
            pass
    return platform.processor() or platform.machine() or "x86_64"


def _detect_vulkan_gpus(llama_server_bin: Path | None) -> list[dict[str, object]]:
    devices: list[dict[str, object]] = []
    if llama_server_bin is not None and llama_server_bin.is_file():
        try:
            kwargs: dict[str, object] = {
                "capture_output": True,
                "text": True,
                "timeout": 8,
                "encoding": "utf-8",
                "errors": "replace",
            }
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            else:
                env = dict(os.environ)
                lib_dir = str(llama_server_bin.parent)
                if sys.platform == "darwin":
                    env["DYLD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('DYLD_LIBRARY_PATH', '')}".rstrip(":")
                kwargs["env"] = env
            proc = subprocess.run([str(llama_server_bin), "--list-devices"], **kwargs)  # type: ignore[arg-type]
            combined = f"{proc.stdout}\n{proc.stderr}"
        except Exception:
            combined = ""

        for match in _VULKAN_DEVICE_RE.finditer(combined):
            devices.append(
                {
                    "id": match.group(1),
                    "backend": "vulkan",
                    "name": match.group(2).strip(),
                    "total_vram_mb": int(match.group(3)),
                    "free_vram_mb": int(match.group(4)),
                }
            )
        for match in _METAL_DEVICE_RE.finditer(combined):
            total_mb = int(match.group(3)) if match.group(3) else int(_get_macos_memory_gb()[0] * 1024 * 0.75)
            free_mb = int(match.group(4)) if match.group(4) else total_mb
            devices.append(
                {
                    "id": match.group(1),
                    "backend": "metal",
                    "name": match.group(2).strip(),
                    "total_vram_mb": total_mb,
                    "free_vram_mb": free_mb,
                }
            )

    if not devices and sys.platform == "darwin" and platform.machine() == "arm64":
        total_mb = int(_get_macos_memory_gb()[0] * 1024 * 0.75)
        devices.append(
            {
                "id": "MTL0",
                "backend": "metal",
                "name": "Apple Silicon Unified GPU (Metal)",
                "total_vram_mb": total_mb,
                "free_vram_mb": total_mb,
            }
        )
    return devices


def select_discrete_vulkan_device(gpu_devices: list[dict[str, object]]) -> dict[str, object] | None:
    """Return the discrete or Metal GPU entry when present, avoiding iGPU contention."""
    for dev in gpu_devices:
        name = str(dev.get("name", "")).lower()
        if dev.get("backend") == "metal" or any(
            vendor in name for vendor in ("nvidia", "radeon", "amd", "arc", "geforce", "quadro", "rtx", "apple")
        ):
            return dev
    return None


def detect_hardware(models_dir: Path, llama_server_bin: Path | None = None) -> dict[str, object]:
    models_dir.mkdir(parents=True, exist_ok=True)
    total_ram_gb, available_ram_gb = _get_system_memory_gb()
    usage = shutil.disk_usage(models_dir)
    disk_free_gb = round(usage.free / (1024**3), 2)
    cpu_cores = os.cpu_count() or 4
    cpu_name = _get_cpu_name()
    accel_label = "Metal/CPU" if sys.platform == "darwin" else "Vulkan/CPU"

    gpu_devices = _detect_vulkan_gpus(llama_server_bin)
    # Prefer dedicated discrete GPU or Apple Metal GPU over shared iGPU
    best_gpu = select_discrete_vulkan_device(gpu_devices)
    if best_gpu is None and gpu_devices:
        best_gpu = gpu_devices[0]

    best_vram_gb = round(int(best_gpu.get("total_vram_mb", 0)) / 1024, 2) if best_gpu else 0.0
    gpu_name = str(best_gpu.get("name")) if best_gpu else None

    if total_ram_gb >= 12.0 or best_vram_gb >= 3.5:
        recommended_id = "qwen3.5-4b-q4_k_m"
        reason = (
            f"Detected {total_ram_gb} GB RAM"
            + (f" and {gpu_name} ({best_vram_gb} GB VRAM)" if gpu_name else "")
            + f": Qwen 3.5 4B (Q4_K_M) fits comfortably with {accel_label} acceleration."
        )
    elif total_ram_gb >= 7.5:
        recommended_id = "qwen2.5-3b-instruct-q4_k_m"
        reason = f"Detected {total_ram_gb} GB RAM: Qwen 2.5 3B (Q4_K_M) balances speed and quality."
    else:
        recommended_id = "qwen2.5-1.5b-instruct-q4_k_m"
        reason = f"Detected {total_ram_gb} GB RAM: Qwen 2.5 1.5B (Q4_K_M) minimizes memory pressure."

    if disk_free_gb < 1.5:
        reason += f" Warning: low free disk space ({disk_free_gb} GB) in {models_dir}."

    return {
        "cpu_name": cpu_name,
        "cpu_cores": cpu_cores,
        "total_ram_gb": total_ram_gb,
        "available_ram_gb": available_ram_gb,
        "disk_free_gb": disk_free_gb,
        "gpu_name": gpu_name,
        "gpu_vram_gb": best_vram_gb,
        "gpu_devices": gpu_devices,
        "recommended_model_id": recommended_id,
        "recommendation_reason": reason,
        "models_dir": str(models_dir),
    }


def model_file_path(spec: ModelSpec, models_dir: Path) -> Path:
    return models_dir / spec.filename


def partial_file_path(spec: ModelSpec, models_dir: Path) -> Path:
    return models_dir / f"{spec.filename}.part"


def verified_marker_path(spec: ModelSpec, models_dir: Path) -> Path:
    return models_dir / f"{spec.filename}.verified.json"


def compute_sha256(path: Path, *, chunk_size: int = 4 * 1024 * 1024) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def check_disk_space_for_model(
    spec: ModelSpec,
    models_dir: Path,
    *,
    existing_partial_bytes: int = 0,
    headroom_bytes: int = 256 * 1024 * 1024,
) -> tuple[bool, int, int]:
    """Return (has_enough_space, free_bytes, required_bytes) before writing a GGUF file."""
    models_dir.mkdir(parents=True, exist_ok=True)
    free_bytes = int(shutil.disk_usage(models_dir).free)
    remaining = max(0, spec.size_bytes - max(0, existing_partial_bytes))
    required_bytes = remaining + max(0, headroom_bytes)
    return free_bytes >= required_bytes, free_bytes, required_bytes


def write_verified_marker(
    spec: ModelSpec, models_dir: Path, actual_size: int, mtime_ns: int | None = None
) -> None:
    target = model_file_path(spec, models_dir)
    resolved_mtime = mtime_ns
    if resolved_mtime is None and target.is_file():
        resolved_mtime = target.stat().st_mtime_ns
    payload = {
        "model_id": spec.model_id,
        "filename": spec.filename,
        "sha256": spec.sha256,
        "size_bytes": actual_size,
        "mtime_ns": resolved_mtime,
        "verified_at": datetime.now(UTC).isoformat(),
    }
    verified_marker_path(spec, models_dir).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def verify_model_integrity(
    spec: ModelSpec, models_dir: Path, *, force_full_hash: bool = False
) -> tuple[bool, str]:
    """Verify an installed GGUF file exists, matches expected size, and passes SHA256 verification."""
    target = model_file_path(spec, models_dir)
    if not target.is_file():
        return False, "Model file is not installed."

    stat_res = target.stat()
    actual_size = stat_res.st_size
    if actual_size != spec.size_bytes:
        return False, (
            f"Model file size mismatch ({actual_size} vs expected {spec.size_bytes} bytes). "
            "File may be incomplete or corrupted."
        )

    marker = verified_marker_path(spec, models_dir)
    if not force_full_hash and marker.is_file():
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
            recorded_mtime = data.get("mtime_ns")
            mtime_matches = recorded_mtime is None or int(recorded_mtime) == stat_res.st_mtime_ns
            if (
                data.get("sha256") == spec.sha256
                and int(data.get("size_bytes", -1)) == spec.size_bytes
                and mtime_matches
            ):
                return True, "Verified"
        except Exception:
            pass

    actual_hash = compute_sha256(target)
    if actual_hash != spec.sha256:
        return False, (
            f"SHA256 verification failed for {spec.filename} "
            f"(got {actual_hash[:12]}..., expected {spec.sha256[:12]}...)."
        )

    write_verified_marker(spec, models_dir, actual_size, mtime_ns=stat_res.st_mtime_ns)
    return True, "Verified"


def inspect_catalog_models(models_dir: Path) -> list[dict[str, object]]:
    models_dir.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, object]] = []
    for spec in MODEL_CATALOG:
        target = model_file_path(spec, models_dir)
        part = partial_file_path(spec, models_dir)
        installed = target.is_file()
        partial_bytes = part.stat().st_size if part.is_file() else 0
        verified = False
        integrity_note = "Not installed"
        if installed:
            verified, integrity_note = verify_model_integrity(spec, models_dir, force_full_hash=False)
        items.append(
            {
                "model_id": spec.model_id,
                "display_name": spec.display_name,
                "family": spec.family,
                "quantization": spec.quantization,
                "repo_id": spec.repo_id,
                "filename": spec.filename,
                "size_bytes": spec.size_bytes,
                "sha256": spec.sha256,
                "min_ram_gb": spec.min_ram_gb,
                "recommended_vram_gb": spec.recommended_vram_gb,
                "description": spec.description,
                "installed": installed,
                "verified": verified,
                "integrity_note": integrity_note,
                "partial_bytes": partial_bytes,
                "file_path": str(target) if installed else None,
            }
        )
    return items


def find_any_ready_model(models_dir: Path, preferred_model_id: str | None = None) -> ModelSpec | None:
    if preferred_model_id and preferred_model_id in MODEL_BY_ID:
        spec = MODEL_BY_ID[preferred_model_id]
        ok, _ = verify_model_integrity(spec, models_dir, force_full_hash=False)
        if ok:
            return spec
    for spec in MODEL_CATALOG:
        ok, _ = verify_model_integrity(spec, models_dir, force_full_hash=False)
        if ok:
            return spec
    return None


def delete_model_files(spec: ModelSpec, models_dir: Path) -> None:
    for p in (
        model_file_path(spec, models_dir),
        partial_file_path(spec, models_dir),
        verified_marker_path(spec, models_dir),
    ):
        p.unlink(missing_ok=True)
