"""Secrets at rest (the Google login): encrypted with Windows' own per-user encryption (DPAPI).

Only your Windows account on this PC can decrypt them: copying the file to another PC or account
is useless. On other systems (CI) the bytes are stored as they are, which is only used by tests.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

_ENTROPY = b"ORION secret store v1"  # extra salt: other apps using DPAPI can't decrypt ORION's files


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _call(name: str, data: bytes) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    out = _Blob()
    entropy = _blob(_ENTROPY)
    fn = getattr(crypt32, name)
    ok = fn(ctypes.byref(_blob(data)), None, ctypes.byref(entropy), None, None, 0x1, ctypes.byref(out))  # no UI
    if not ok:
        raise OSError(f"{name} failed (error {ctypes.GetLastError()})")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def protect(data: bytes) -> bytes:
    return _call("CryptProtectData", data) if sys.platform == "win32" else data


def unprotect(data: bytes) -> bytes:
    return _call("CryptUnprotectData", data) if sys.platform == "win32" else data


def save_secret(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".new")
    tmp.write_bytes(protect(data))
    tmp.replace(path)


def load_secret(path: Path) -> bytes | None:
    if not path.exists():
        return None
    return unprotect(path.read_bytes())
