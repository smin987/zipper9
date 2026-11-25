"""네이티브 압축 엔진 바이너리 탐색, 프로세스 플래그 및 출력 디코딩 유틸리티."""

import os
import shutil
import subprocess
import sys
from typing import List, Optional

# Windows 환경에서 콘솔창(cmd 창) 팝업 및 깜빡임을 100% 원천 차단하는 플래그
SUBPROCESS_FLAGS = 0
STARTUP_INFO = None
if sys.platform == "win32":
    SUBPROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    STARTUP_INFO = subprocess.STARTUPINFO()
    STARTUP_INFO.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    STARTUP_INFO.wShowWindow = 0  # SW_HIDE


def get_base_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _find_tool_binary(
    tool_subdir: str,
    win_names: List[str],
    unix_names: List[str],
    extra_win_paths: Optional[List[str]] = None,
    extra_unix_paths: Optional[List[str]] = None,
) -> Optional[str]:
    base_dir = get_base_dir()
    is_win = sys.platform == "win32"
    bundled_names = win_names if is_win else unix_names

    for name in bundled_names:
        p = os.path.join(base_dir, "tools", tool_subdir, name)
        if os.path.isfile(p):
            return p
        if getattr(sys, "frozen", False):
            exe_side = os.path.join(os.path.dirname(sys.executable), "tools", tool_subdir, name)
            if os.path.isfile(exe_side):
                return exe_side

    candidates: List[Optional[str]] = [shutil.which(n) for n in bundled_names]
    if is_win and extra_win_paths:
        candidates.extend(extra_win_paths)
    elif not is_win and extra_unix_paths:
        candidates.extend(extra_unix_paths)

    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def find_7z_binary() -> Optional[str]:
    return _find_tool_binary(
        tool_subdir="7z",
        win_names=["7z.exe", "7z"],
        unix_names=["7zz", "7z", "7za"],
        extra_win_paths=[
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
            os.path.expanduser(r"~\AppData\Local\Programs\7-Zip\7z.exe"),
        ],
        extra_unix_paths=[
            "/usr/bin/7zz",
            "/usr/bin/7z",
            "/usr/bin/7za",
            "/usr/local/bin/7zz",
            "/usr/local/bin/7z",
            "/opt/homebrew/bin/7zz",
            "/opt/homebrew/bin/7z",
            "/opt/local/bin/7zz",
            "/opt/local/bin/7z",
        ],
    )


def find_lz4_binary() -> Optional[str]:
    return _find_tool_binary(
        tool_subdir="lz4",
        win_names=["lz4.exe", "lz4"],
        unix_names=["lz4"],
        extra_unix_paths=[
            "/usr/bin/lz4",
            "/usr/local/bin/lz4",
            "/opt/homebrew/bin/lz4",
            "/opt/local/bin/lz4",
        ],
    )


def find_zstd_binary() -> Optional[str]:
    return _find_tool_binary(
        tool_subdir="zstd",
        win_names=["zstd.exe", "zstd"],
        unix_names=["zstd"],
        extra_unix_paths=[
            "/usr/bin/zstd",
            "/usr/local/bin/zstd",
            "/opt/homebrew/bin/zstd",
            "/opt/local/bin/zstd",
        ],
    )


def find_unalz_binary() -> Optional[str]:
    return _find_tool_binary(
        tool_subdir="unalz",
        win_names=["unalz.exe", "unalz"],
        unix_names=["unalz"],
        extra_unix_paths=[
            "/usr/bin/unalz",
            "/usr/local/bin/unalz",
            "/opt/homebrew/bin/unalz",
        ],
    )


SEVEN_ZIP_PATH = find_7z_binary()
LZ4_PATH = find_lz4_binary()
ZSTD_PATH = find_zstd_binary()
UNALZ_PATH = find_unalz_binary()


def is_native_engine_active() -> bool:
    return SEVEN_ZIP_PATH is not None and LZ4_PATH is not None


def is_unalz_available() -> bool:
    return UNALZ_PATH is not None


def is_7z_available() -> bool:
    return SEVEN_ZIP_PATH is not None


def is_lz4_available() -> bool:
    return LZ4_PATH is not None


def is_zstd_available() -> bool:
    return ZSTD_PATH is not None


def safe_decode_output(raw_bytes: bytes) -> str:
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return raw_bytes.decode("cp949")
        except UnicodeDecodeError:
            return raw_bytes.decode("utf-8", errors="replace")
