"""Windows DPAPI and macOS Keychain helpers for protecting local encryption key material at rest."""

from __future__ import annotations

import base64
import ctypes
import os
import subprocess
import sys
from ctypes import wintypes

_KEYCHAIN_SERVICE = "com.linkedinhandler.desktop.masterkey"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def macos_keychain_store(account: str, secret_value: str) -> bool:
    """Persist secret string inside macOS login Keychain cleanly without interactive prompts."""
    if sys.platform != "darwin":
        return False
    try:
        proc = subprocess.run(
            [
                "/usr/bin/security",
                "add-generic-password",
                "-U",
                "-a",
                account,
                "-s",
                _KEYCHAIN_SERVICE,
                "-w",
                secret_value,
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def macos_keychain_load(account: str) -> str | None:
    """Load secret string from macOS login Keychain, returning None when absent or locked."""
    if sys.platform != "darwin":
        return None
    try:
        proc = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-a",
                account,
                "-s",
                _KEYCHAIN_SERVICE,
                "-w",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0:
            val = proc.stdout.strip()
            return val or None
        return None
    except Exception:
        return None


def dpapi_protect(plaintext: bytes) -> bytes:
    """Encrypt bytes using the current Windows user's DPAPI key (falls back cleanly off-Windows)."""
    if os.name != "nt":
        return b"RAW:" + base64.b64encode(plaintext)

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    in_buf = ctypes.create_string_buffer(plaintext, len(plaintext))
    in_blob = _DATA_BLOB(len(plaintext), in_buf)
    out_blob = _DATA_BLOB()

    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "LinkedInHandlerMasterKey",
        None,
        None,
        None,
        0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError("Windows DPAPI CryptProtectData failed.")

    try:
        protected = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return b"DPAPI:" + base64.b64encode(protected)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(stored: bytes) -> bytes:
    """Decrypt DPAPI-protected bytes (or decode legacy RAW fallback / Keychain marker)."""
    if stored.startswith(b"KEYCHAIN:"):
        account = stored[9:].decode("utf-8").strip()
        loaded = macos_keychain_load(account)
        if not loaded:
            raise OSError("Could not read encryption master key from macOS Keychain.")
        return loaded.encode("utf-8")
    if stored.startswith(b"RAW:"):
        return base64.b64decode(stored[4:])
    if not stored.startswith(b"DPAPI:"):
        raise ValueError("Unsupported protected key format.")
    if os.name != "nt":
        raise OSError("Cannot decrypt Windows DPAPI key on non-Windows platform.")

    raw_cipher = base64.b64decode(stored[6:])
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    in_buf = ctypes.create_string_buffer(raw_cipher, len(raw_cipher))
    in_blob = _DATA_BLOB(len(raw_cipher), in_buf)
    out_blob = _DATA_BLOB()

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0x01,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError("Windows DPAPI CryptUnprotectData failed.")

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
