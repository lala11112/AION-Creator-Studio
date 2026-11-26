"""Windows DPAPI storage for app-owned secrets (per Windows user, never plaintext on disk).

The primitives match the existing Haijak helper (CryptProtectData, user scope, UI forbidden),
but live inside this app so the packaged backend does not depend on files outside it.
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import secrets
import sys
from ctypes import wintypes
from pathlib import Path


class SecretError(RuntimeError):
    pass


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


_UI_FORBIDDEN = 0x1


def _require_windows():
    if sys.platform != "win32":
        raise SecretError("이 연결 정보는 Windows에서만 안전하게 저장할 수 있어요.")


def protect(data: bytes, description: str = "AION Creator Studio") -> bytes:
    _require_windows()
    source = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _Blob()
    ok = ctypes.windll.crypt32.CryptProtectData(ctypes.byref(blob_in), description, None, None, None,
                                                _UI_FORBIDDEN, ctypes.byref(blob_out))
    if not ok:
        raise SecretError("이 Windows 계정으로 연결 정보를 암호화하지 못했어요.")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def unprotect(data: bytes) -> bytes:
    _require_windows()
    source = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _Blob()
    ok = ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None,
                                                  _UI_FORBIDDEN, ctypes.byref(blob_out))
    if not ok:
        raise SecretError("이 Windows 계정에서 저장된 연결 정보를 읽지 못했어요.")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp-" + secrets.token_hex(8))
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json_secret(path: Path, value: dict):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    _atomic_write(Path(path), base64.b64encode(protect(raw)))


def read_json_secret(path: Path):
    path = Path(path)
    if not path.exists():
        return None
    try:
        return json.loads(unprotect(base64.b64decode(path.read_bytes(), validate=True)))
    except SecretError:
        raise
    except Exception:
        raise SecretError("저장된 연결 정보를 읽지 못했어요. 다시 연결해 주세요.") from None
