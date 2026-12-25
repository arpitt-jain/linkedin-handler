"""Cross-platform macOS & Metal adaptation unit tests."""

from __future__ import annotations

import io
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from handler_app import config as config_mod
from handler_app import dpapi as dpapi_mod
from handler_app.services import llama_runtime as runtime_mod
from handler_app.services import model_catalog as catalog_mod
from handler_app.services import ocr_service as ocr_mod


def test_default_data_dir_macos_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("LINKEDIN_HANDLER_DATA_DIR", raising=False)
    monkeypatch.setattr(config_mod.sys, "platform", "darwin")
    monkeypatch.setattr(config_mod.Path, "home", classmethod(lambda cls: tmp_path))

    resolved = config_mod.default_data_dir()
    assert resolved == tmp_path / "Library" / "Application Support" / "LinkedInHandler"
    assert resolved.is_dir()


def test_macos_keychain_storage_and_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_mod.sys, "platform", "darwin")
    monkeypatch.setattr(dpapi_mod.sys, "platform", "darwin")

    store: dict[str, str] = {}

    def fake_store(account: str, secret_value: str) -> bool:
        store[account] = secret_value
        return True

    def fake_load(account: str) -> str | None:
        return store.get(account)

    monkeypatch.setattr(config_mod, "macos_keychain_store", fake_store)
    monkeypatch.setattr(dpapi_mod, "macos_keychain_load", fake_load)

    key1 = config_mod.load_or_create_machine_key(tmp_path)
    assert len(key1) >= 32
    marker = (tmp_path / ".master.key.dpapi").read_bytes()
    assert marker.startswith(b"KEYCHAIN:")
    assert key1.encode("utf-8") not in marker

    key2 = config_mod.load_or_create_machine_key(tmp_path)
    assert key2 == key1


def test_metal_device_parsing_and_binary_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_exe = tmp_path / "Contents" / "Resources" / "backend" / "linkedin-handler-backend"
    fake_llama = tmp_path / "Contents" / "Resources" / "llama" / "llama-server"
    fake_exe.parent.mkdir(parents=True)
    fake_llama.parent.mkdir(parents=True)
    fake_exe.write_bytes(b"")
    fake_llama.write_bytes(b"")

    monkeypatch.delenv("LINKEDIN_HANDLER_LLAMA_BIN", raising=False)
    monkeypatch.setattr(runtime_mod.sys, "platform", "darwin")
    monkeypatch.setattr(runtime_mod.sys, "frozen", True, raising=False)
    monkeypatch.setattr(runtime_mod.sys, "executable", str(fake_exe))

    located = runtime_mod.resolve_llama_server_binary()
    assert located == fake_llama

    fake_proc = SimpleNamespace(
        stdout="Available devices:\n  MTL0: Apple M2 Pro (10922 MiB, 10922 MiB free)\n",
        stderr="",
    )
    monkeypatch.setattr(catalog_mod.subprocess, "run", lambda *a, **kw: fake_proc)
    monkeypatch.setattr(catalog_mod.sys, "platform", "darwin")
    devices = catalog_mod._detect_vulkan_gpus(fake_llama)
    assert len(devices) == 1
    assert devices[0]["id"] == "MTL0"
    assert devices[0]["backend"] == "metal"
    assert catalog_mod.select_discrete_vulkan_device(devices) == devices[0]


def test_macos_vision_ocr_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr_mod.sys, "platform", "darwin")
    monkeypatch.setattr(ocr_mod, "_ocr_with_macos_vision", lambda img: "Certificate of Completion\nPratyush")

    img = Image.new("RGB", (320, 120), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    res = ocr_mod.extract_certificate_text(
        raw_bytes=buf.getvalue(),
        mime_type="image/png",
        settings=config_mod.DesktopSettings(_env_file=None),
    )
    assert res.method == "macos_vision_ocr"
    assert "Certificate of Completion" in res.text
