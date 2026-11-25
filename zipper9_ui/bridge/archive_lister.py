"""아카이브 내부 파일 목록 조회 모듈 (7z -slt, TAR.LZ4, ALZ/unalz)."""

import os
import re
import subprocess
import tempfile
import time
from typing import List, Optional

from zipper9_ui.bridge.binaries import (
    LZ4_PATH,
    SEVEN_ZIP_PATH,
    STARTUP_INFO,
    SUBPROCESS_FLAGS,
    UNALZ_PATH,
    safe_decode_output,
)
from zipper9_ui.bridge.i18n import t


def list_alz_entries(archive_path: str, password: Optional[str] = None) -> List[dict]:
    """unalz를 사용한 ALZ/분할ALZ 내부 파일 목록 조회."""
    if not UNALZ_PATH:
        return [{"name": t("err_lister_no_unalz"), "uncompressed_size": 0, "compressed_size": 0, "is_dir": False}]

    cmd = [UNALZ_PATH, "-l"]
    if password:
        cmd.extend(["-pwd", password])
    cmd.append(archive_path)

    res = subprocess.run(
        cmd,
        capture_output=True,
        creationflags=SUBPROCESS_FLAGS,
        startupinfo=STARTUP_INFO,
    )
    text_out = safe_decode_output(res.stdout)
    err_out = safe_decode_output(res.stderr)
    combined = (err_out + "\n" + text_out).lower()

    if "invalid password" in combined or "err code(28)" in combined:
        raise PermissionError(f"PASSWORD_REQUIRED: {t('err_pwd_required')}")

    results = []
    lines = text_out.splitlines()
    in_table = False

    for line in lines:
        line_strip = line.strip()
        if line_strip.startswith("---- ------------ ------------"):
            in_table = not in_table
            continue
        if not in_table or not line_strip:
            continue
        if "Total" in line_strip and "file" in line_strip:
            continue

        m = re.match(r"^([A-Z_]{4})\s+(\d+)\s+(\d+)\s+(.+?)\s{2,}(.+)$", line_strip)
        if m:
            attr, uncomp_s, comp_s, dt, fname = m.groups()
            is_enc = fname.endswith("*")
            if is_enc:
                fname = fname[:-1]
            is_d = "D" in attr or fname.endswith("/") or fname.endswith("\\")
            results.append({
                "name": fname,
                "uncompressed_size": int(uncomp_s),
                "compressed_size": int(comp_s),
                "is_dir": is_d,
                "is_encrypted": is_enc,
            })
    return results


def _append_7z_entry(results: List[dict], current: dict, archive_path: str) -> None:
    """파싱된 7z -slt 엔트리 딕셔너리를 표준 목록 항목으로 변환하여 추가합니다."""
    if "Path" not in current or current["Path"] == archive_path:
        return
    size_str = current.get("Size", "")
    packed_str = current.get("Packed Size", "")
    sz = int(size_str) if size_str.isdigit() else 0
    csz = int(packed_str) if packed_str.isdigit() else sz
    results.append({
        "name": current["Path"],
        "uncompressed_size": sz,
        "compressed_size": csz,
        "is_dir": current.get("Folder", "-") == "+",
        "is_encrypted": current.get("Encrypted", "-") == "+",
    })


def list_archive_entries(archive_path: str, password: Optional[str] = None) -> List[dict]:
    """아카이브 내부 파일 목록 조회 (100% 네이티브 엔진, 암호화 아카이브 지원)."""
    lower = archive_path.lower()

    if lower.endswith(".alz"):
        return list_alz_entries(archive_path, password=password)

    if lower.endswith(".tar.lz4") or lower.endswith(".lz4"):
        if not LZ4_PATH:
            return [{"name": t("err_lister_no_lz4"), "uncompressed_size": 0, "compressed_size": 0, "is_dir": False}]
        temp_tar = os.path.join(tempfile.gettempdir(), f"zipper9_peek_{os.getpid()}_{int(time.time()*1000)}.tar")
        try:
            res = subprocess.run(
                [LZ4_PATH, "-d", "-f", archive_path, temp_tar],
                capture_output=True,
                creationflags=SUBPROCESS_FLAGS,
                startupinfo=STARTUP_INFO,
            )
            if res.returncode == 0 and os.path.exists(temp_tar):
                return list_archive_entries(temp_tar, password=password)
        finally:
            if os.path.exists(temp_tar):
                try:
                    os.remove(temp_tar)
                except Exception:
                    pass

    if SEVEN_ZIP_PATH:
        cmd = [SEVEN_ZIP_PATH, "l", "-slt", "-sccUTF-8"]
        if password:
            cmd.append(f"-p{password}")
        else:
            cmd.append("-p-")
        cmd.append(archive_path)

        res = subprocess.run(
            cmd,
            capture_output=True,
            creationflags=SUBPROCESS_FLAGS,
            startupinfo=STARTUP_INFO,
        )
        text_out = safe_decode_output(res.stdout)
        err_out = safe_decode_output(res.stderr)

        if res.returncode != 0:
            combined_err = (err_out + "\n" + text_out).lower()
            if (
                "wrong password" in combined_err
                or "cannot open encrypted" in combined_err
                or "headers error" in combined_err
            ):
                raise PermissionError(f"PASSWORD_REQUIRED: {t('err_pwd_required')}")
            if (
                "cannot open the file as archive" in combined_err
                or "can not open the file as archive" in combined_err
            ):
                raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")
            raise RuntimeError(t("err_open_archive_raw", detail=err_out.strip() or text_out.strip()))

        results = []
        current = {}
        has_sep = any(l.strip().startswith("----------") for l in text_out.splitlines())
        in_entries = not has_sep

        for line in text_out.splitlines():
            line_strip = line.strip()
            if line_strip.startswith("----------"):
                in_entries = True
                current = {}
                continue
            if not in_entries:
                continue

            if not line_strip:
                _append_7z_entry(results, current, archive_path)
                current = {}
                continue
            if "=" in line_strip:
                k, v = line_strip.split("=", 1)
                current[k.strip()] = v.strip()

        if in_entries:
            _append_7z_entry(results, current, archive_path)

        if results:
            return results

        if res.returncode != 0:
            raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")
        return []

    raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")
