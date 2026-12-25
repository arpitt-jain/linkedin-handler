"""Managed llama.cpp inference server and OllamaClient-compatible OpenAI JSON adapter."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from handler_app.ai_desktop import DesktopAILengthError
from handler_app.pilot_reuse import (
    AIUsageMetrics,
    OllamaClient,
    OllamaModelUnavailableError,
    OllamaUnavailableError,
    PilotSettings,
    UpstreamAIError,
    get_logger,
    redact_sensitive_text,
)
from handler_app.services.model_catalog import (
    MODEL_BY_ID,
    ModelSpec,
    _detect_vulkan_gpus,
    find_any_ready_model,
    model_file_path,
    select_discrete_vulkan_device,
    verify_model_integrity,
)

logger = get_logger("desktop.llamacpp")

TModel = TypeVar("TModel", bound=BaseModel)

_THINK_TAG_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_SEM_LOCK = threading.Lock()
_SEMS: dict[int, threading.BoundedSemaphore] = {}


def _get_sem(limit: int) -> threading.BoundedSemaphore:
    bounded = max(1, limit)
    with _SEM_LOCK:
        if bounded not in _SEMS:
            _SEMS[bounded] = threading.BoundedSemaphore(bounded)
        return _SEMS[bounded]


def _strip_json_and_think(raw_text: str) -> str:
    cleaned = _THINK_TAG_RE.sub("", raw_text).strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def resolve_llama_server_binary() -> Path | None:
    """Locate bundled or development llama-server binary across Windows and macOS."""
    override = os.environ.get("LINKEDIN_HANDLER_LLAMA_BIN", "").strip()
    if override:
        p = Path(override)
        return p if p.is_file() else None

    exe_name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        # Packaged Electron layout:
        # Windows: resources/backend/linkedin-handler-backend.exe -> resources/llama/llama-server.exe
        # macOS:   Contents/Resources/backend/linkedin-handler-backend -> Contents/Resources/llama/llama-server
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend(
            [
                exe_dir.parent / "llama" / exe_name,
                exe_dir / "llama" / exe_name,
            ]
        )
    here = Path(__file__).resolve()
    candidates.append(here.parents[2] / "llama_runtime" / exe_name)

    for candidate in candidates:
        if candidate.is_file():
            if os.name != "nt" and not os.access(candidate, os.X_OK):
                try:
                    os.chmod(candidate, 0o755)
                except OSError:
                    pass
            return candidate
    return None


def _pick_free_port(preferred_port: int = 11435) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferred_port)) != 0:
            return preferred_port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class DesktopLlamaCppClient(OllamaClient):
    """Structured-output client targeting local llama-server OpenAI /v1/chat/completions API."""

    def __init__(
        self,
        settings: PilotSettings,
        *,
        base_url: str,
        model_id: str,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(settings, http_client=http_client, sleep_fn=sleep_fn)
        self.llama_base_url = base_url.rstrip("/")
        self.active_model_id = model_id
        self._custom_http_client = http_client

    def check_availability(self) -> dict[str, object]:
        try:
            if self._custom_http_client is not None:
                resp = self._custom_http_client.get(f"{self.llama_base_url}/health", timeout=3.0)
            else:
                with httpx.Client(timeout=3.0, trust_env=False) as client:
                    resp = client.get(f"{self.llama_base_url}/health")
            ok = resp.status_code == 200
            return {
                "provider": "llama.cpp",
                "configured": True,
                "available": ok,
                "connected": ok,
                "model_available": ok,
                "model_id": self.active_model_id,
                "base_url": self.llama_base_url,
                "installed_models": [self.active_model_id] if ok else [],
                "reason": (
                    f"Embedded llama.cpp server ready with {self.active_model_id}."
                    if ok
                    else f"llama.cpp server returned HTTP {resp.status_code}."
                ),
            }
        except httpx.HTTPError:
            return {
                "provider": "llama.cpp",
                "configured": True,
                "available": False,
                "connected": False,
                "model_available": False,
                "model_id": self.active_model_id,
                "base_url": self.llama_base_url,
                "installed_models": [],
                "reason": f"Embedded llama.cpp server is not responding at {self.llama_base_url}.",
            }

    def _post_llama(self, payload: dict[str, object]) -> httpx.Response:
        url = f"{self.llama_base_url}/v1/chat/completions"
        if self._custom_http_client is not None:
            return self._custom_http_client.post(
                url,
                json=payload,
                timeout=self.settings.ollama_request_timeout_seconds,
            )
        with httpx.Client(timeout=self.settings.ollama_request_timeout_seconds, trust_env=False) as client:
            return client.post(url, json=payload)

    def _run_attempt(
        self,
        *,
        instructions: str,
        user_input: str,
        text_format: type[TModel],
        token_limit: int,
        temperature: float | None,
    ):
        from app.ai.client import (  # type: ignore[import-not-found]
            AIIncompleteResponseError,
            AIValidationError,
            StructuredGenerationResult,
        )

        payload: dict[str, object] = {
            "model": self.active_model_id,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": user_input},
            ],
            "temperature": 0.2 if temperature is None else temperature,
            "max_tokens": token_limit,
            "stream": False,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": text_format.__name__,
                    "strict": True,
                    "schema": text_format.model_json_schema(),
                },
            },
        }

        max_attempts = max(1, self.settings.ollama_max_retries + 1)
        response: httpx.Response | None = None
        last_exc: Exception | None = None

        with _get_sem(self.settings.ollama_max_concurrency):
            for attempt in range(1, max_attempts + 1):
                try:
                    candidate = self._post_llama(payload)
                except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
                    last_exc = exc
                    if attempt < max_attempts:
                        self._sleep(0.5 * (2 ** (attempt - 1)))
                    continue

                if candidate.status_code == 404:
                    raise OllamaModelUnavailableError(
                        f"Model '{self.active_model_id}' is not loaded in the local llama.cpp server."
                    )
                if candidate.status_code in {500, 502, 503, 504}:
                    last_exc = UpstreamAIError(f"llama.cpp returned HTTP {candidate.status_code}.")
                    if attempt < max_attempts:
                        self._sleep(0.5 * (2 ** (attempt - 1)))
                    continue
                if candidate.status_code >= 400:
                    raise UpstreamAIError(
                        f"Local llama.cpp inference failed ({candidate.status_code}): {redact_sensitive_text(candidate.text[:300])}"
                    )
                response = candidate
                break

        if response is None:
            if isinstance(last_exc, httpx.ConnectError):
                raise OllamaUnavailableError(
                    f"Embedded llama.cpp server is not reachable at {self.llama_base_url}."
                ) from last_exc
            raise UpstreamAIError(f"Local llama.cpp inference failed: {type(last_exc).__name__}") from last_exc

        data = response.json()
        choices = data.get("choices") or []
        if not choices or not isinstance(choices, list):
            raise AIValidationError("llama.cpp returned no choices.")

        choice = choices[0]
        finish_reason = str(choice.get("finish_reason") or "").strip()
        raw_content = str(((choice.get("message") or {}).get("content")) or "")
        usage_raw = data.get("usage") or {}
        timings = data.get("timings") or {}
        prompt_tokens = int(usage_raw.get("prompt_tokens") or 0)
        completion_tokens = int(usage_raw.get("completion_tokens") or 0)
        total_tokens = int(usage_raw.get("total_tokens") or (prompt_tokens + completion_tokens))
        logger.info(
            "llama.cpp inference telemetry: model=%s finish=%s prompt_tok=%d prompt_tps=%.1f gen_tok=%d gen_tps=%.1f",
            self.active_model_id,
            finish_reason,
            prompt_tokens,
            float(timings.get("prompt_per_second") or 0.0),
            completion_tokens,
            float(timings.get("predicted_per_second") or 0.0),
        )

        if finish_reason == "length":
            logger.warning(
                "llama.cpp truncated output (model=%s, prompt_tokens=%d, completion_tokens=%d, max_tokens=%d)",
                self.active_model_id,
                prompt_tokens,
                completion_tokens,
                token_limit,
            )
            raise AIIncompleteResponseError("length")

        if not raw_content.strip():
            raise AIValidationError("llama.cpp returned an empty message.")

        cleaned = _strip_json_and_think(raw_content)
        try:
            parsed_json = json.loads(cleaned)
            parsed = text_format.model_validate(parsed_json)
        except (ValueError, ValidationError) as exc:
            logger.warning("Invalid JSON from llama.cpp: %s", type(exc).__name__)
            raise AIValidationError(
                f"Local AI model '{self.active_model_id}' returned malformed JSON."
            ) from exc

        return StructuredGenerationResult(
            parsed=parsed,
            usage=AIUsageMetrics(
                model_id=self.active_model_id,
                input_tokens=prompt_tokens,
                output_tokens=completion_tokens,
                total_tokens=total_tokens,
            ),
        )

    def parse_structured(
        self,
        *,
        instructions: str,
        user_input: str,
        text_format: type[TModel],
        model: str | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        **_extra: object,
    ):
        del model
        from app.ai.client import AIIncompleteResponseError, AIValidationError  # type: ignore[import-not-found]

        configured_limit = max(256, max_output_tokens or self.settings.ollama_num_predict)
        try:
            return self._run_attempt(
                instructions=instructions,
                user_input=user_input,
                text_format=text_format,
                token_limit=configured_limit,
                temperature=temperature,
            )
        except (AIIncompleteResponseError, AIValidationError) as exc:
            if "length" not in exc.message.lower() and not isinstance(exc, AIValidationError):
                raise
            retry_input = (
                f"{user_input}\n\n"
                "CRITICAL CONCISENESS INSTRUCTION: Output strictly compact valid JSON "
                "fitting easily within token budget."
            )
            try:
                return self._run_attempt(
                    instructions=instructions,
                    user_input=retry_input,
                    text_format=text_format,
                    token_limit=configured_limit,
                    temperature=temperature,
                )
            except AIIncompleteResponseError as retry_exc:
                raise DesktopAILengthError(
                    "AI generation reached its output limit even after retrying with a shorter response."
                ) from retry_exc


class LlamaCppRuntimeManager:
    """Thread-safe singleton managing the local llama-server.exe child process."""

    def __init__(self) -> None:
        self._state_lock = threading.Lock()
        self._start_lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None
        self._port: int | None = None
        self._active_model_id: str | None = None
        self._inference_verified: bool = False
        self._booting: bool = False
        self._last_error: str | None = None
        self._last_benchmark: dict[str, object] | None = None
        self._gpu_mode: str = "unknown"

    @property
    def base_url(self) -> str | None:
        with self._state_lock:
            if self._port is None:
                return None
            return f"http://127.0.0.1:{self._port}"

    @property
    def active_model_id(self) -> str | None:
        with self._state_lock:
            return self._active_model_id

    @property
    def inference_verified(self) -> bool:
        with self._state_lock:
            return self._inference_verified

    def is_running(self) -> bool:
        with self._state_lock:
            return self._proc is not None and self._proc.poll() is None

    def _spawn_server(
        self,
        *,
        llama_bin: Path,
        spec: ModelSpec,
        model_path: Path,
        port: int,
        n_gpu_layers: str,
        vulkan_device: str | None = None,
    ) -> tuple[bool, str]:
        cmd = [
            str(llama_bin),
            "--model",
            str(model_path),
            "--alias",
            spec.model_id,
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--ctx-size",
            "6144",
            "--n-gpu-layers",
            n_gpu_layers,
            "--reasoning",
            "off",
            "--reasoning-budget",
            "0",
            "--no-webui",
        ]
        if n_gpu_layers != "0":
            cmd.extend(["-ctk", "q8_0", "-ctv", "q8_0"])
            if vulkan_device and sys.platform != "darwin":
                cmd.extend(["--device", vulkan_device])
        else:
            cpu_threads = max(4, min(12, os.cpu_count() or 8))
            cmd.extend(["--threads", str(cpu_threads)])

        env = dict(os.environ)
        if os.name != "nt":
            lib_dir = str(llama_bin.parent)
            if sys.platform == "darwin":
                env["DYLD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('DYLD_LIBRARY_PATH', '')}".rstrip(":")
            else:
                env["LD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
        if n_gpu_layers == "0":
            env["GGML_VK_VISIBLE_DEVICES"] = ""
            if sys.platform == "darwin":
                env["GGML_METAL"] = "0"

        popen_kwargs: dict[str, object] = {
            "cwd": str(llama_bin.parent),
            "env": env,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.PIPE,
            "stdin": subprocess.DEVNULL,
        }
        prev_error_mode: int | None = None
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                import ctypes

                # Prevent missing-DLL/driver OS popups from hanging child spawn on GPU-less Windows hosts.
                prev_error_mode = int(ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002))  # type: ignore[attr-defined]
            except Exception:
                prev_error_mode = None

        try:
            proc = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]
        finally:
            if prev_error_mode is not None:
                try:
                    import ctypes

                    ctypes.windll.kernel32.SetErrorMode(prev_error_mode)  # type: ignore[attr-defined]
                except Exception:
                    pass

        with self._state_lock:
            self._proc = proc
            self._port = port
            self._active_model_id = spec.model_id
            if n_gpu_layers == "0":
                self._gpu_mode = "cpu"
            elif sys.platform == "darwin":
                self._gpu_mode = "metal_auto"
            elif vulkan_device:
                self._gpu_mode = f"vulkan_{vulkan_device.lower()}"
            else:
                self._gpu_mode = "vulkan_auto"

        deadline = time.monotonic() + 45.0
        health_url = f"http://127.0.0.1:{port}/health"
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                stderr_bytes = proc.stderr.read() if proc.stderr else b""
                err_txt = stderr_bytes.decode("utf-8", errors="replace")[-600:]
                with self._state_lock:
                    self._stop_locked()
                return False, f"llama-server exited ({proc.returncode}): {err_txt}".strip()
            try:
                resp = httpx.get(health_url, timeout=1.5, trust_env=False)
                if resp.status_code == 200:
                    return True, "healthy"
            except httpx.HTTPError:
                pass
            time.sleep(0.35)

        with self._state_lock:
            self._stop_locked()
        return False, "Timed out waiting for local llama-server to report healthy."

    def ensure_started(
        self,
        *,
        models_dir: Path,
        preferred_model_id: str | None = None,
        run_startup_test: bool = False,
    ) -> dict[str, object]:
        llama_bin = resolve_llama_server_binary()
        if llama_bin is None:
            with self._state_lock:
                self._last_error = "Bundled llama-server runtime binary was not found."
            return self.get_status(models_dir=models_dir, preferred_model_id=preferred_model_id)

        spec = find_any_ready_model(models_dir, preferred_model_id=preferred_model_id)
        if spec is None:
            requested = MODEL_BY_ID.get(preferred_model_id or "")
            note = "No verified local GGUF model found."
            if requested and model_file_path(requested, models_dir).is_file():
                _, note = verify_model_integrity(requested, models_dir, force_full_hash=False)
            with self._state_lock:
                self._last_error = note
            return self.get_status(models_dir=models_dir, preferred_model_id=preferred_model_id)

        with self._start_lock:
            with self._state_lock:
                already_up = (
                    self._proc is not None
                    and self._proc.poll() is None
                    and self._active_model_id == spec.model_id
                    and self._port is not None
                )
                already_verified = self._inference_verified
            if already_up:
                if run_startup_test and not already_verified:
                    self.run_test_inference(models_dir=models_dir)
                return self.get_status(models_dir=models_dir, preferred_model_id=spec.model_id)

            with self._state_lock:
                self._booting = True
                self._last_error = None
                self._inference_verified = False
                self._stop_locked()

            try:
                model_path = model_file_path(spec, models_dir)
                preferred_port = int(os.environ.get("LINKEDIN_HANDLER_LLAMA_PORT", "11435"))
                port = _pick_free_port(preferred_port)

                gpu_devices = _detect_vulkan_gpus(llama_bin)
                discrete = select_discrete_vulkan_device(gpu_devices)
                discrete_id = (
                    str(discrete["id"])
                    if discrete and discrete.get("id") and discrete.get("backend") != "metal"
                    else None
                )

                if gpu_devices:
                    ok, note = self._spawn_server(
                        llama_bin=llama_bin,
                        spec=spec,
                        model_path=model_path,
                        port=port,
                        n_gpu_layers="auto",
                        vulkan_device=discrete_id,
                    )
                else:
                    ok, note = False, "No GPU acceleration devices detected; using CPU inference."

                if not ok:
                    if gpu_devices:
                        logger.warning("GPU runtime start failed (%s); falling back to CPU-only mode", note)
                    port = _pick_free_port(preferred_port)
                    ok, note = self._spawn_server(
                        llama_bin=llama_bin,
                        spec=spec,
                        model_path=model_path,
                        port=port,
                        n_gpu_layers="0",
                    )
                if not ok:
                    with self._state_lock:
                        self._last_error = note
                        self._stop_locked()
                    return self.get_status(models_dir=models_dir, preferred_model_id=spec.model_id)

                if run_startup_test:
                    self.run_test_inference(models_dir=models_dir)
            finally:
                with self._state_lock:
                    self._booting = False

        return self.get_status(models_dir=models_dir, preferred_model_id=spec.model_id)

    def run_test_inference(self, *, models_dir: Path) -> dict[str, object]:
        base = self.base_url
        model_id = self._active_model_id
        if not base or not model_id or not self.is_running():
            raise UpstreamAIError("Local llama.cpp server must be running before test inference.")

        t0 = time.monotonic()
        with httpx.Client(timeout=45.0, trust_env=False) as client:
            resp = client.post(
                f"{base}/v1/chat/completions",
                json={
                    "model": model_id,
                    "messages": [
                        {"role": "system", "content": "Reply in JSON: {\"status\": \"ok\"}"},
                        {"role": "user", "content": "Verify local inference readiness."},
                    ],
                    "temperature": 0.0,
                    "max_tokens": 32,
                    "stream": False,
                },
            )
        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
        if resp.status_code != 200:
            self._inference_verified = False
            self._last_error = f"Test inference failed with HTTP {resp.status_code}"
            raise UpstreamAIError(self._last_error)

        data = resp.json()
        choices = data.get("choices") or []
        content = str(((choices[0] or {}).get("message") or {}).get("content") or "").strip() if choices else ""
        if not content:
            self._inference_verified = False
            self._last_error = "Test inference returned empty output."
            raise UpstreamAIError(self._last_error)

        usage = data.get("usage") or {}
        timings = data.get("timings") or {}
        comp_tokens = int(usage.get("completion_tokens") or 0)
        tps = round(comp_tokens / max(elapsed_ms / 1000.0, 0.01), 1) if comp_tokens > 0 else 0.0
        self._inference_verified = True
        self._last_error = None
        self._last_benchmark = {
            "model_id": model_id,
            "latency_ms": elapsed_ms,
            "completion_tokens": comp_tokens,
            "tokens_per_sec": tps,
            "prompt_per_sec": round(float(timings.get("prompt_per_second") or 0.0), 1),
            "predicted_per_sec": round(float(timings.get("predicted_per_second") or tps), 1),
            "gpu_mode": self._gpu_mode,
        }
        del models_dir
        return dict(self._last_benchmark)

    def _stop_locked(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.poll() is None:
                    self._proc.terminate()
                    try:
                        self._proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        self._proc.kill()
                if self._proc.stderr:
                    self._proc.stderr.close()
            except Exception:
                pass
        self._proc = None
        self._port = None

    def stop(self) -> None:
        with self._state_lock:
            self._stop_locked()
            self._inference_verified = False
            self._booting = False

    def _snapshot_status(
        self,
        *,
        models_dir: Path,
        spec: ModelSpec | None,
        llama_bin: Path | None,
    ) -> dict[str, object]:
        running = self._proc is not None and self._proc.poll() is None and self._port is not None
        verified = False
        if spec is not None:
            verified, _ = verify_model_integrity(spec, models_dir, force_full_hash=False)
        ready = running and verified and self._inference_verified

        if llama_bin is None:
            state = "runtime_missing"
            reason = "Embedded llama-server runtime binary is missing from resources."
        elif spec is None:
            state = "model_missing"
            reason = "No verified local AI model found. Download a model to enable offline AI."
        elif not verified:
            state = "model_corrupted"
            reason = self._last_error or "Installed model failed SHA256/size verification."
        elif self._booting and not ready:
            state = "starting_runtime"
            reason = f"Starting standalone llama.cpp runtime for {spec.display_name}..."
        elif not running:
            state = "stopped"
            reason = self._last_error or "Local llama.cpp server is not running yet."
        elif not self._inference_verified:
            state = "inference_unverified"
            reason = self._last_error or "llama.cpp server started, awaiting test inference check."
        else:
            state = "ready"
            reason = f"AI Ready — standalone llama.cpp ({self._gpu_mode}) serving {spec.display_name}."

        return {
            "provider": "llama.cpp",
            "state": state,
            "runtime_available": llama_bin is not None,
            "runtime_path": str(llama_bin) if llama_bin else None,
            "server_running": running,
            "base_url": f"http://127.0.0.1:{self._port}" if running and self._port else None,
            "active_model_id": self._active_model_id or (spec.model_id if spec else None),
            "active_model_name": spec.display_name if spec else None,
            "model_installed": spec is not None,
            "model_verified": verified,
            "inference_verified": self._inference_verified,
            "ready": ready,
            "gpu_mode": self._gpu_mode,
            "last_benchmark": self._last_benchmark,
            "last_error": self._last_error,
            "reason": reason,
        }

    def get_status(
        self,
        *,
        models_dir: Path,
        preferred_model_id: str | None = None,
    ) -> dict[str, object]:
        llama_bin = resolve_llama_server_binary()
        spec = find_any_ready_model(models_dir, preferred_model_id=preferred_model_id)
        if spec is None and preferred_model_id in MODEL_BY_ID:
            cand = MODEL_BY_ID[preferred_model_id]
            if model_file_path(cand, models_dir).is_file():
                spec = cand
        with self._state_lock:
            return self._snapshot_status(models_dir=models_dir, spec=spec, llama_bin=llama_bin)


llama_runtime_manager = LlamaCppRuntimeManager()
