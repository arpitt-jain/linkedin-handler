"""Resumable verified GGUF model downloader with SHA256 verification and runtime activation."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx

from handler_app.pilot_reuse import DomainValidationError, get_logger
from handler_app.services.llama_runtime import LlamaCppRuntimeManager, llama_runtime_manager
from handler_app.services.model_catalog import (
    MODEL_BY_ID,
    ModelSpec,
    check_disk_space_for_model,
    compute_sha256,
    model_file_path,
    partial_file_path,
    verify_model_integrity,
    write_verified_marker,
)

logger = get_logger("desktop.model_download")

DownloadPhase = Literal[
    "idle",
    "downloading",
    "paused",
    "verifying",
    "starting_runtime",
    "testing_inference",
    "ready",
    "error",
]


@dataclass
class DownloadState:
    model_id: str | None = None
    phase: DownloadPhase = "idle"
    downloaded_bytes: int = 0
    total_bytes: int = 0
    percent: float = 0.0
    speed_bps: float = 0.0
    eta_seconds: float | None = None
    sha256_verified: bool = False
    error_message: str | None = None
    elapsed_seconds: float = 0.0

    def to_dict(self) -> dict[str, object]:
        return {
            "model_id": self.model_id,
            "phase": self.phase,
            "downloaded_bytes": self.downloaded_bytes,
            "total_bytes": self.total_bytes,
            "percent": round(self.percent, 2),
            "speed_bps": round(self.speed_bps, 1),
            "eta_seconds": round(self.eta_seconds, 1) if self.eta_seconds is not None else None,
            "sha256_verified": self.sha256_verified,
            "error_message": self.error_message,
            "elapsed_seconds": round(self.elapsed_seconds, 1),
        }


class ModelDownloadManager:
    """Thread-safe resumable GGUF downloader with Range resume and strict SHA256 validation."""

    def __init__(self, runtime_manager: LlamaCppRuntimeManager | None = None) -> None:
        self._lock = threading.Lock()
        self._state = DownloadState()
        self._stop_event = threading.Event()
        self._pause_requested = False
        self._worker: threading.Thread | None = None
        self._runtime = runtime_manager or llama_runtime_manager

    def get_status(self) -> dict[str, object]:
        with self._lock:
            return self._state.to_dict()

    def pause(self) -> dict[str, object]:
        with self._lock:
            if self._state.phase == "downloading":
                self._pause_requested = True
                self._stop_event.set()
            return self._state.to_dict()

    def cancel(self, *, models_dir: Path, remove_partial: bool = True) -> dict[str, object]:
        with self._lock:
            model_id = self._state.model_id
            self._pause_requested = False
            self._stop_event.set()
            worker = self._worker
        if worker and worker.is_alive():
            worker.join(timeout=3.0)
        if remove_partial and model_id and model_id in MODEL_BY_ID:
            partial_file_path(MODEL_BY_ID[model_id], models_dir).unlink(missing_ok=True)
        with self._lock:
            self._state = DownloadState(phase="idle")
            return self._state.to_dict()

    def start(
        self,
        *,
        model_id: str,
        models_dir: Path,
        http_transport: httpx.BaseTransport | None = None,
        on_ready_callback: Callable[[str], None] | None = None,
        auto_activate: bool = True,
    ) -> dict[str, object]:
        if model_id not in MODEL_BY_ID:
            raise DomainValidationError(f"Unknown model id: '{model_id}'.")
        spec = MODEL_BY_ID[model_id]
        models_dir.mkdir(parents=True, exist_ok=True)

        with self._lock:
            if self._worker and self._worker.is_alive():
                if self._state.model_id == model_id and self._state.phase in {
                    "downloading",
                    "verifying",
                    "starting_runtime",
                    "testing_inference",
                }:
                    return self._state.to_dict()
                raise DomainValidationError("Another model download is already running.")

            part = partial_file_path(spec, models_dir)
            existing_bytes = part.stat().st_size if part.is_file() else 0
            target = model_file_path(spec, models_dir)
            target_verified, _ = (
                verify_model_integrity(spec, models_dir, force_full_hash=False)
                if target.is_file()
                else (False, "")
            )
            if not target_verified:
                has_space, free_bytes, needed_bytes = check_disk_space_for_model(
                    spec, models_dir, existing_partial_bytes=existing_bytes
                )
                if not has_space:
                    free_gb = free_bytes / (1024**3)
                    needed_gb = needed_bytes / (1024**3)
                    raise DomainValidationError(
                        f"Insufficient disk space in {models_dir}: need {needed_gb:.2f} GB free, "
                        f"only {free_gb:.2f} GB available."
                    )

            self._stop_event.clear()
            self._pause_requested = False
            self._state = DownloadState(
                model_id=model_id,
                phase="downloading",
                downloaded_bytes=existing_bytes,
                total_bytes=spec.size_bytes,
                percent=(existing_bytes / spec.size_bytes * 100.0) if spec.size_bytes else 0.0,
            )

            self._worker = threading.Thread(
                target=self._run_download_job,
                kwargs={
                    "spec": spec,
                    "models_dir": models_dir,
                    "http_transport": http_transport,
                    "on_ready_callback": on_ready_callback,
                    "auto_activate": auto_activate,
                },
                daemon=True,
                name=f"model-dl-{model_id}",
            )
            self._worker.start()
            return self._state.to_dict()

    def _run_download_job(
        self,
        *,
        spec: ModelSpec,
        models_dir: Path,
        http_transport: httpx.BaseTransport | None,
        on_ready_callback: Callable[[str], None] | None,
        auto_activate: bool,
    ) -> None:
        started_at = time.monotonic()
        target = model_file_path(spec, models_dir)
        part = partial_file_path(spec, models_dir)

        try:
            # Skip network if target already exists and passes integrity check
            if target.is_file():
                ok, _ = verify_model_integrity(spec, models_dir, force_full_hash=True)
                if ok:
                    self._finish_activation(
                        spec=spec,
                        models_dir=models_dir,
                        started_at=started_at,
                        on_ready_callback=on_ready_callback,
                        auto_activate=auto_activate,
                    )
                    return

            resume_offset = part.stat().st_size if part.is_file() else 0
            if resume_offset > spec.size_bytes:
                part.unlink(missing_ok=True)
                resume_offset = 0

            if resume_offset < spec.size_bytes:
                has_space, free_bytes, needed_bytes = check_disk_space_for_model(
                    spec, models_dir, existing_partial_bytes=resume_offset
                )
                if not has_space:
                    raise RuntimeError(
                        f"Insufficient disk space ({free_bytes / (1024**3):.2f} GB available, "
                        f"need {needed_bytes / (1024**3):.2f} GB free)."
                    )

                client_kwargs: dict[str, object] = {
                    "timeout": httpx.Timeout(connect=20.0, read=60.0, write=30.0, pool=10.0),
                    "follow_redirects": True,
                }
                if http_transport is not None:
                    client_kwargs["transport"] = http_transport

                max_stream_attempts = 3
                for attempt in range(1, max_stream_attempts + 1):
                    resume_offset = part.stat().st_size if part.is_file() else 0
                    if resume_offset >= spec.size_bytes:
                        break
                    headers: dict[str, str] = {"User-Agent": "linkedin-handler-desktop/1.0"}
                    if resume_offset > 0:
                        headers["Range"] = f"bytes={resume_offset}-"

                    try:
                        with httpx.Client(**client_kwargs) as client:  # type: ignore[arg-type]
                            with client.stream("GET", spec.download_url, headers=headers) as resp:
                                if resp.status_code == 416:
                                    part.unlink(missing_ok=True)
                                    raise RuntimeError("Server rejected resume byte range; partial file cleared.")
                                resp.raise_for_status()

                                is_append = resp.status_code == 206 and resume_offset > 0
                                mode = "ab" if is_append else "wb"
                                written = resume_offset if is_append else 0
                                total = spec.size_bytes

                                sample_t0 = time.monotonic()
                                sample_bytes = 0
                                smoothed_speed = 0.0

                                with part.open(mode) as fh:
                                    for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                                        if self._stop_event.is_set():
                                            fh.flush()
                                            with self._lock:
                                                self._state.phase = "paused" if self._pause_requested else "idle"
                                                self._state.speed_bps = 0.0
                                                self._state.eta_seconds = None
                                                self._state.elapsed_seconds = time.monotonic() - started_at
                                            return

                                        if not chunk:
                                            continue
                                        fh.write(chunk)
                                        written += len(chunk)
                                        sample_bytes += len(chunk)

                                        now = time.monotonic()
                                        dt = now - sample_t0
                                        if dt >= 0.4:
                                            instant = sample_bytes / dt
                                            smoothed_speed = (
                                                instant
                                                if smoothed_speed == 0.0
                                                else (0.35 * instant + 0.65 * smoothed_speed)
                                            )
                                            sample_t0 = now
                                            sample_bytes = 0

                                        eta = (
                                            (max(0, total - written) / smoothed_speed)
                                            if smoothed_speed > 1024
                                            else None
                                        )
                                        with self._lock:
                                            self._state.downloaded_bytes = written
                                            self._state.total_bytes = total
                                            self._state.percent = min(100.0, (written / total) * 100.0) if total else 0.0
                                            self._state.speed_bps = smoothed_speed
                                            self._state.eta_seconds = eta
                                            self._state.elapsed_seconds = now - started_at
                                    fh.flush()
                        break
                    except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as net_exc:
                        if attempt >= max_stream_attempts:
                            raise RuntimeError(f"Download interrupted by network error: {net_exc}") from net_exc
                        time.sleep(min(2.0, 0.5 * attempt))

            # Integrity check phase — existing working models stay completely untouched until SHA256 passes
            with self._lock:
                self._state.phase = "verifying"
                self._state.speed_bps = 0.0
                self._state.eta_seconds = 0.0
                self._state.percent = 100.0

            actual_size = part.stat().st_size if part.is_file() else 0
            if actual_size != spec.size_bytes:
                part.unlink(missing_ok=True)
                raise RuntimeError(
                    f"Downloaded file size mismatch ({actual_size} bytes vs expected {spec.size_bytes} bytes)."
                )

            actual_sha = compute_sha256(part)
            if actual_sha != spec.sha256:
                part.unlink(missing_ok=True)
                raise RuntimeError(
                    f"SHA256 verification failed (got {actual_sha[:12]}..., expected {spec.sha256[:12]}...). "
                    "Corrupted file removed."
                )

            if self._runtime.active_model_id == spec.model_id and self._runtime.is_running():
                self._runtime.stop()
            part.replace(target)
            write_verified_marker(spec, models_dir, actual_size)

            self._finish_activation(
                spec=spec,
                models_dir=models_dir,
                started_at=started_at,
                on_ready_callback=on_ready_callback,
                auto_activate=auto_activate,
            )
        except Exception as exc:
            logger.warning("Model download failed (%s): %s", spec.model_id, exc)
            with self._lock:
                self._state.phase = "error"
                self._state.speed_bps = 0.0
                self._state.eta_seconds = None
                self._state.error_message = str(exc)
                self._state.elapsed_seconds = time.monotonic() - started_at

    def _finish_activation(
        self,
        *,
        spec: ModelSpec,
        models_dir: Path,
        started_at: float,
        on_ready_callback: Callable[[str], None] | None,
        auto_activate: bool,
    ) -> None:
        with self._lock:
            self._state.sha256_verified = True
            self._state.downloaded_bytes = spec.size_bytes
            self._state.total_bytes = spec.size_bytes
            self._state.percent = 100.0

        if not auto_activate:
            with self._lock:
                self._state.phase = "ready"
                self._state.elapsed_seconds = time.monotonic() - started_at
            if on_ready_callback is not None:
                on_ready_callback(spec.model_id)
            return

        with self._lock:
            self._state.phase = "starting_runtime"
        status = self._runtime.ensure_started(
            models_dir=models_dir,
            preferred_model_id=spec.model_id,
            run_startup_test=False,
        )
        if not status.get("server_running"):
            raise RuntimeError(str(status.get("last_error") or "Failed to start local llama.cpp server."))

        with self._lock:
            self._state.phase = "testing_inference"
        self._runtime.run_test_inference(models_dir=models_dir)

        if on_ready_callback is not None:
            on_ready_callback(spec.model_id)

        with self._lock:
            self._state.phase = "ready"
            self._state.error_message = None
            self._state.elapsed_seconds = time.monotonic() - started_at


model_download_manager = ModelDownloadManager()
