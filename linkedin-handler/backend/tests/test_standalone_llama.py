"""Tests for standalone llama.cpp runtime, hardware detection, resumable GGUF download, and SHA256 checks."""

from __future__ import annotations

import hashlib
import time
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from handler_app.ai_desktop import DesktopAILengthError
from handler_app.config import DesktopSettings
from handler_app.schemas import GitHubAnnouncementAIOutput
from handler_app.services import model_catalog
from handler_app.services.llama_runtime import DesktopLlamaCppClient
from handler_app.services.model_catalog import (
    detect_hardware,
    find_any_ready_model,
    verify_model_integrity,
)
from handler_app.services.model_downloader import ModelDownloadManager


def test_hardware_detection_and_ai_setup_endpoint(
    client: TestClient, desktop_settings: DesktopSettings
) -> None:
    hw = detect_hardware(desktop_settings.models_dir, llama_server_bin=None)
    assert hw["total_ram_gb"] > 0
    assert hw["recommended_model_id"] in model_catalog.MODEL_BY_ID
    assert Path(str(hw["models_dir"])) == desktop_settings.models_dir

    resp = client.get("/api/ai/setup")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["models"]) == len(model_catalog.MODEL_CATALOG)
    assert body["hardware"]["recommended_model_id"] in model_catalog.MODEL_BY_ID


def test_resumable_download_sha256_verification_and_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"GGUF_MOCK_MODEL_BYTES_" * 4096
    expected_sha = hashlib.sha256(payload).hexdigest()
    spec = replace(
        model_catalog.MODEL_CATALOG[0],
        model_id="mock-tiny-gguf",
        filename="mock-tiny.gguf",
        size_bytes=len(payload),
        sha256=expected_sha,
        download_url="https://example.local/mock-tiny.gguf",
    )
    monkeypatch.setitem(model_catalog.MODEL_BY_ID, "mock-tiny-gguf", spec)
    monkeypatch.setattr(
        "handler_app.services.model_downloader.MODEL_BY_ID",
        model_catalog.MODEL_BY_ID,
    )

    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    # Pre-seed an interrupted partial download (first 30000 bytes)
    part_path = model_catalog.partial_file_path(spec, models_dir)
    part_path.write_bytes(payload[:30000])

    observed_ranges: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        rng = request.headers.get("Range")
        observed_ranges.append(rng)
        if rng == "bytes=30000-":
            return httpx.Response(206, content=payload[30000:])
        return httpx.Response(200, content=payload)

    dl = ModelDownloadManager()
    dl.start(
        model_id="mock-tiny-gguf",
        models_dir=models_dir,
        http_transport=httpx.MockTransport(handler),
        auto_activate=False,
    )

    status = dl.get_status()
    for _ in range(60):
        status = dl.get_status()
        if status["phase"] in {"ready", "error"}:
            break
        time.sleep(0.03)

    assert status["phase"] == "ready", status
    assert status["sha256_verified"] is True
    assert observed_ranges == ["bytes=30000-"]

    # Subsequent check reuses verified file without re-downloading
    ok, note = verify_model_integrity(spec, models_dir, force_full_hash=True)
    assert ok is True
    assert note == "Verified"
    assert find_any_ready_model(models_dir, preferred_model_id="mock-tiny-gguf") == spec

    # Corruption detection
    target = model_catalog.model_file_path(spec, models_dir)
    tampered = bytearray(target.read_bytes())
    tampered[100] ^= 0xFF
    target.write_bytes(bytes(tampered))
    ok_corrupt, corrupt_note = verify_model_integrity(spec, models_dir, force_full_hash=True)
    assert ok_corrupt is False
    assert "sha256" in corrupt_note.lower()


def test_download_rejects_corrupted_sha256_checksum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"BAD_MODEL_DATA" * 1024
    spec = replace(
        model_catalog.MODEL_CATALOG[0],
        model_id="mock-corrupt-gguf",
        filename="mock-corrupt.gguf",
        size_bytes=len(payload),
        sha256="0" * 64,
        download_url="https://example.local/mock-corrupt.gguf",
    )
    monkeypatch.setitem(model_catalog.MODEL_BY_ID, "mock-corrupt-gguf", spec)
    monkeypatch.setattr(
        "handler_app.services.model_downloader.MODEL_BY_ID",
        model_catalog.MODEL_BY_ID,
    )

    models_dir = tmp_path / "models"
    dl = ModelDownloadManager()
    dl.start(
        model_id="mock-corrupt-gguf",
        models_dir=models_dir,
        http_transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=payload)),
        auto_activate=False,
    )

    status = dl.get_status()
    for _ in range(60):
        status = dl.get_status()
        if status["phase"] in {"ready", "error"}:
            break
        time.sleep(0.03)

    assert status["phase"] == "error"
    assert "sha256" in str(status["error_message"]).lower()
    assert not model_catalog.model_file_path(spec, models_dir).exists()


def test_llamacpp_structured_client_parses_and_handles_length_retry(
    desktop_settings: DesktopSettings,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if str(request.url).endswith("/health"):
            return httpx.Response(200, json={"status": "ok"})
        if attempts == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [{"finish_reason": "length", "message": {"content": "{\"title\": \"Partial"}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 500, "total_tokens": 600},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": "<think>ignored</think>```json\n"
                            '{"title": "Repo Launch", "project_purpose": "Local desktop AI tool.", '
                            '"problem_solved": "Offline inference without Ollama.", '
                            '"key_features": ["GGUF", "Vulkan"], "technologies_used": ["Python", "llama.cpp"], '
                            '"important_technical_work": ["SHA256 verification"], '
                            '"post_text": "Built a standalone desktop app using embedded llama.cpp inference with zero external Ollama setup required.", '
                            '"hashtags": ["#Python", "#LocalAI"]}\n```'
                        },
                    }
                ],
                "usage": {"prompt_tokens": 90, "completion_tokens": 140, "total_tokens": 230},
            },
        )

    client = DesktopLlamaCppClient(
        desktop_settings.to_pilot_settings(),
        base_url="http://127.0.0.1:11435",
        model_id="qwen3.5-4b-q4_k_m",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    avail = client.check_availability()
    assert avail["available"] is True

    res = client.parse_structured(
        instructions="Write announcement JSON",
        user_input="Repo details",
        text_format=GitHubAnnouncementAIOutput,
        max_output_tokens=2000,
    )
    assert res.parsed.title == "Repo Launch"
    assert res.usage.total_tokens == 230

    # Verify persistent length truncation raises DesktopAILengthError
    always_length = DesktopLlamaCppClient(
        desktop_settings.to_pilot_settings(),
        base_url="http://127.0.0.1:11435",
        model_id="qwen3.5-4b-q4_k_m",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    200,
                    json={
                        "choices": [{"finish_reason": "length", "message": {"content": "{truncated"}}],
                        "usage": {"prompt_tokens": 50, "completion_tokens": 50, "total_tokens": 100},
                    },
                )
            )
        ),
    )
    with pytest.raises(DesktopAILengthError):
        always_length.parse_structured(
            instructions="Write announcement JSON",
            user_input="Repo details",
            text_format=GitHubAnnouncementAIOutput,
        )


def test_download_rejects_insufficient_disk_space_and_unavailable_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from handler_app.pilot_reuse import DomainValidationError

    spec = replace(
        model_catalog.MODEL_CATALOG[0],
        model_id="mock-big-gguf",
        filename="mock-big.gguf",
        size_bytes=500 * 1024**3,
        sha256="a" * 64,
        download_url="https://example.local/mock-big.gguf",
    )
    monkeypatch.setitem(model_catalog.MODEL_BY_ID, "mock-big-gguf", spec)
    monkeypatch.setattr("handler_app.services.model_downloader.MODEL_BY_ID", model_catalog.MODEL_BY_ID)

    models_dir = tmp_path / "models"
    dl = ModelDownloadManager()
    with pytest.raises(DomainValidationError, match="Insufficient disk space"):
        dl.start(model_id="mock-big-gguf", models_dir=models_dir, auto_activate=False)

    # Small model with unavailable hosting (HTTP 503) must enter error cleanly & never mark verified
    small_payload = b"SMALL_GGUF_" * 512
    small_spec = replace(
        model_catalog.MODEL_CATALOG[0],
        model_id="mock-unavail-gguf",
        filename="mock-unavail.gguf",
        size_bytes=len(small_payload),
        sha256=hashlib.sha256(small_payload).hexdigest(),
        download_url="https://example.local/mock-unavail.gguf",
    )
    monkeypatch.setitem(model_catalog.MODEL_BY_ID, "mock-unavail-gguf", small_spec)
    dl.start(
        model_id="mock-unavail-gguf",
        models_dir=models_dir,
        http_transport=httpx.MockTransport(lambda _r: httpx.Response(503)),
        auto_activate=False,
    )
    status = dl.get_status()
    for _ in range(60):
        status = dl.get_status()
        if status["phase"] in {"ready", "error"}:
            break
        time.sleep(0.03)
    assert status["phase"] == "error"
    assert status["sha256_verified"] is False
    assert find_any_ready_model(models_dir, preferred_model_id="mock-unavail-gguf") is None


def test_partial_files_not_verified_and_failed_update_preserves_working_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good_payload = b"WORKING_GGUF_DATA_" * 1024
    good_sha = hashlib.sha256(good_payload).hexdigest()
    working_spec = replace(
        model_catalog.MODEL_CATALOG[0],
        model_id="mock-working-gguf",
        filename="mock-working.gguf",
        size_bytes=len(good_payload),
        sha256=good_sha,
        download_url="https://example.local/mock-working.gguf",
    )
    update_spec = replace(
        model_catalog.MODEL_CATALOG[1],
        model_id="mock-update-gguf",
        filename="mock-update.gguf",
        size_bytes=len(good_payload),
        sha256="b" * 64,  # intentionally mismatched SHA256
        download_url="https://example.local/mock-update.gguf",
    )
    monkeypatch.setitem(model_catalog.MODEL_BY_ID, "mock-working-gguf", working_spec)
    monkeypatch.setitem(model_catalog.MODEL_BY_ID, "mock-update-gguf", update_spec)
    monkeypatch.setattr("handler_app.services.model_downloader.MODEL_BY_ID", model_catalog.MODEL_BY_ID)

    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)

    # Pre-seed an unverified .part file for update_spec — must NOT count as ready
    part = model_catalog.partial_file_path(update_spec, models_dir)
    part.write_bytes(good_payload)
    assert find_any_ready_model(models_dir, preferred_model_id="mock-update-gguf") is None

    # Seed valid working model
    working_target = model_catalog.model_file_path(working_spec, models_dir)
    working_target.write_bytes(good_payload)
    model_catalog.write_verified_marker(working_spec, models_dir, len(good_payload))
    assert find_any_ready_model(models_dir, preferred_model_id="mock-working-gguf") == working_spec

    # Attempt update that fails SHA256 — working model MUST remain completely intact
    dl = ModelDownloadManager()
    part.unlink(missing_ok=True)
    dl.start(
        model_id="mock-update-gguf",
        models_dir=models_dir,
        http_transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=good_payload)),
        auto_activate=False,
    )
    status = dl.get_status()
    for _ in range(60):
        status = dl.get_status()
        if status["phase"] in {"ready", "error"}:
            break
        time.sleep(0.03)
    assert status["phase"] == "error"
    assert working_target.read_bytes() == good_payload
    assert verify_model_integrity(working_spec, models_dir, force_full_hash=True)[0] is True


def test_runtime_cpu_fallback_when_vulkan_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from handler_app.services.llama_runtime import LlamaCppRuntimeManager

    payload = b"CPU_FALLBACK_MODEL_" * 1024
    spec = replace(
        model_catalog.MODEL_CATALOG[0],
        model_id="mock-cpu-gguf",
        filename="mock-cpu.gguf",
        size_bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )
    monkeypatch.setitem(model_catalog.MODEL_BY_ID, "mock-cpu-gguf", spec)
    monkeypatch.setattr("handler_app.services.llama_runtime.MODEL_BY_ID", model_catalog.MODEL_BY_ID)
    monkeypatch.setattr("handler_app.services.model_catalog.MODEL_BY_ID", model_catalog.MODEL_BY_ID)

    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    model_catalog.model_file_path(spec, models_dir).write_bytes(payload)
    model_catalog.write_verified_marker(spec, models_dir, len(payload))

    fake_bin = tmp_path / "llama-server.exe"
    fake_bin.write_bytes(b"MZ")
    monkeypatch.setattr("handler_app.services.llama_runtime.resolve_llama_server_binary", lambda: fake_bin)
    monkeypatch.setattr("handler_app.services.llama_runtime._detect_vulkan_gpus", lambda _b: [])

    mgr = LlamaCppRuntimeManager()
    spawn_calls: list[tuple[str, str | None]] = []

    def fake_spawn(*, llama_bin, spec, model_path, port, n_gpu_layers, vulkan_device=None):
        spawn_calls.append((n_gpu_layers, vulkan_device))
        mgr._port = port
        mgr._active_model_id = spec.model_id
        mgr._gpu_mode = "cpu"
        return True, "healthy"

    monkeypatch.setattr(mgr, "_spawn_server", fake_spawn)
    monkeypatch.setattr(mgr, "is_running", lambda: True)
    status = mgr.ensure_started(models_dir=models_dir, preferred_model_id="mock-cpu-gguf", run_startup_test=False)
    assert spawn_calls == [("0", None)]
    assert status["gpu_mode"] == "cpu"
