"""Native same-parent create-new rename without reconciliation or fallback."""

from __future__ import annotations

import ctypes
import errno
import os
import sys
from enum import Enum
from pathlib import Path


class CreateNewResult(str, Enum):
    CREATED = "CREATED"
    EXISTS = "EXISTS"


class NativeAtomicPublishError(RuntimeError):
    def __init__(self, code: str, message: str, *, native_error: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.native_error = native_error


def _normalized_parent(path: Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path.parent)))


def _native_platform() -> str:
    if os.name == "nt":
        return "windows"
    if sys.platform == "linux":
        return "linux"
    return "unsupported"


def atomic_rename_create_new(source: Path, target: Path) -> CreateNewResult:
    """Rename source to a new target atomically, or report that target exists.

    The caller owns type/link validation and reconciliation. This primitive only
    accepts two distinct paths in the same parent and never overwrites target.
    """
    source = Path(source)
    target = Path(target)
    if source == target or _normalized_parent(source) != _normalized_parent(target):
        raise NativeAtomicPublishError(
            "NATIVE_ATOMIC_PUBLISH_PATH_INVALID",
            "source and target must be distinct paths in the same parent directory",
        )

    platform = _native_platform()
    if platform == "windows":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        move = kernel32.MoveFileExW
        move.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
        move.restype = ctypes.c_int
        if move(str(source), str(target), 0):
            return CreateNewResult.CREATED
        error = ctypes.get_last_error()
        if error in {80, 183}:  # ERROR_FILE_EXISTS / ERROR_ALREADY_EXISTS
            return CreateNewResult.EXISTS
        raise NativeAtomicPublishError(
            "NATIVE_ATOMIC_PUBLISH_FAILED",
            f"MoveFileExW failed with Windows error {error}",
            native_error=error,
        )

    if platform != "linux":
        raise NativeAtomicPublishError(
            "NATIVE_ATOMIC_PUBLISH_UNAVAILABLE",
            f"native create-new rename is unsupported on {sys.platform}",
        )
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is None:
        raise NativeAtomicPublishError(
            "NATIVE_ATOMIC_PUBLISH_UNAVAILABLE",
            "renameat2(RENAME_NOREPLACE) is unavailable",
        )
    renameat2.argtypes = (
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    )
    renameat2.restype = ctypes.c_int
    result = renameat2(-100, os.fsencode(source), -100, os.fsencode(target), 1)
    if result == 0:
        return CreateNewResult.CREATED
    error = ctypes.get_errno()
    if error == errno.EEXIST:
        return CreateNewResult.EXISTS
    raise NativeAtomicPublishError(
        "NATIVE_ATOMIC_PUBLISH_FAILED",
        f"renameat2(RENAME_NOREPLACE) failed with errno {error}",
        native_error=error,
    )
