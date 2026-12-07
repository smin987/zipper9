"""아카이브 내부 파일 목록 조회 모듈 (7z -slt, TAR/TAR.LZ4 스트리밍, ALZ/unalz)."""

import os
import re
import subprocess
import tarfile
import threading
from typing import List, Optional

from zipper9_ui.bridge.binaries import (
    LZ4_PATH,
    SEVEN_ZIP_PATH,
    STARTUP_INFO,
    SUBPROCESS_FLAGS,
    UNALZ_PATH,
    safe_decode_output,
)
from zipper9_ui.bridge.cmdline_secrets import p7z_password_arg, unalz_password_args
from zipper9_ui.bridge.i18n import t


COMPOUND_TAR_EXTS = (".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2", ".tar.zst")


def list_alz_entries(archive_path: str, password: Optional[str] = None) -> List[dict]:
    """unalz를 사용한 ALZ/분할ALZ 내부 파일 목록 조회."""
    if not UNALZ_PATH:
        return [{"name": t("err_lister_no_unalz"), "uncompressed_size": 0, "compressed_size": 0, "is_dir": False}]

    abs_archive = os.path.abspath(archive_path)
    cmd = [UNALZ_PATH, "-l"]
    if password:
        cmd.extend(unalz_password_args(password))
    cmd.append(abs_archive)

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
    unparsed_rows = 0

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
                "is_link": False,
                "is_hardlink": False,
                "link_target": "",
            })
        else:
            unparsed_rows += 1

    if res.returncode != 0 or (unparsed_rows > 0 and not results):
        raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")
    return results


def _tar_member_to_entry(member: tarfile.TarInfo) -> dict:
    """tarfile.TarInfo 객체를 링크 메타 포함 표준 엔트리 딕셔너리로 변환합니다."""
    is_sym = member.issym()
    is_hard = member.islnk()
    return {
        "name": member.name,
        "uncompressed_size": member.size,
        "compressed_size": member.size,
        "is_dir": member.isdir(),
        "is_encrypted": False,
        "is_link": is_sym,
        "is_hardlink": is_hard,
        "link_target": member.linkname if (is_sym or is_hard) else "",
    }


def _is_valid_lz4_stream(archive_path: str) -> bool:
    """단일 .lz4 파일이 실제 유효한 LZ4 압축 스트림인지 `lz4 -t`로 검증합니다."""
    if not LZ4_PATH:
        return False
    abs_archive = os.path.abspath(archive_path)
    try:
        res = subprocess.run(
            [LZ4_PATH, "-t", "--", abs_archive],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=SUBPROCESS_FLAGS,
            startupinfo=STARTUP_INFO,
        )
        return res.returncode == 0
    except Exception:
        return False


def _list_tar_lz4_streaming(archive_path: str) -> Optional[List[dict]]:
    """임시 파일 없이 `lz4 -dc` stdout 스트림을 tarfile.open(mode='r|')로 순회하여 목록을 조회합니다."""
    if not LZ4_PATH:
        return [{"name": t("err_lister_no_lz4"), "uncompressed_size": 0, "compressed_size": 0, "is_dir": False}]

    abs_archive = os.path.abspath(archive_path)
    proc = subprocess.Popen(
        [LZ4_PATH, "-dc", "--", abs_archive],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=SUBPROCESS_FLAGS,
        startupinfo=STARTUP_INFO,
    )
    results: List[dict] = []
    try:
        assert proc.stdout is not None
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tf:
            for member in tf:
                results.append(_tar_member_to_entry(member))
        proc.wait()
        if proc.returncode == 0:
            return results
        raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")
    except (tarfile.TarError, EOFError, OSError, ValueError):
        try:
            proc.terminate()
            proc.wait(timeout=1.0)
        except Exception:
            pass
        # 단일 .lz4 (non-tar) 파일인 경우 실제 LZ4 스트림 유효성(lz4 -t) 통과 시에만 단건 반환
        if (
            abs_archive.lower().endswith(".lz4")
            and not abs_archive.lower().endswith(".tar.lz4")
            and _is_valid_lz4_stream(abs_archive)
        ):
            base_name = os.path.basename(abs_archive)[:-4] or os.path.basename(abs_archive)
            sz = os.path.getsize(abs_archive) if os.path.isfile(abs_archive) else 0
            return [{
                "name": base_name,
                "uncompressed_size": sz,
                "compressed_size": sz,
                "is_dir": False,
                "is_encrypted": False,
                "is_link": False,
                "is_hardlink": False,
                "link_target": "",
            }]
        raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")
    finally:
        try:
            if proc.stdout:
                proc.stdout.close()
        except Exception:
            pass


def _list_compound_tar_streaming(archive_path: str, password: Optional[str] = None) -> List[dict]:
    """복합 TAR(.tar.gz, .tar.xz, .tar.bz2 등) 내부 TAR 엔트리를 7z stdout 파이프로 직접 스트리밍 조회합니다."""
    if not SEVEN_ZIP_PATH:
        raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")

    abs_archive = os.path.abspath(archive_path)
    cmd = [SEVEN_ZIP_PATH, "e", "-so", "-y"]
    cmd.append(p7z_password_arg(password, empty_marker=True))
    cmd.extend(["--", abs_archive])

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=SUBPROCESS_FLAGS,
        startupinfo=STARTUP_INFO,
    )
    err_chunks: List[bytes] = []

    def _drain_stderr():
        assert proc.stderr is not None
        try:
            err_chunks.append(proc.stderr.read())
        except Exception:
            pass

    t_err = threading.Thread(target=_drain_stderr, daemon=True)
    t_err.start()

    results: List[dict] = []
    tar_error: Optional[Exception] = None
    try:
        assert proc.stdout is not None
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tf:
            for member in tf:
                results.append(_tar_member_to_entry(member))
    except (tarfile.TarError, EOFError, OSError) as exc:
        tar_error = exc
        try:
            proc.terminate()
        except Exception:
            pass
    finally:
        try:
            if proc.stdout:
                proc.stdout.close()
        except Exception:
            pass
        proc.wait()
        t_err.join(timeout=1.0)
        try:
            if proc.stderr:
                proc.stderr.close()
        except Exception:
            pass

    err_out = safe_decode_output(b"".join(err_chunks))
    combined_err = err_out.lower()
    if proc.returncode != 0:
        if (
            "wrong password" in combined_err
            or "cannot open encrypted" in combined_err
            or "headers error" in combined_err
            or "encrypted" in combined_err
        ):
            raise PermissionError(f"PASSWORD_REQUIRED: {t('err_pwd_required')}")
        if (
            "cannot open the file as archive" in combined_err
            or "can not open the file as archive" in combined_err
        ):
            raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")
        raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")

    if tar_error is not None:
        raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")
    return results


def _append_7z_entry(results: List[dict], current: dict, archive_path: str) -> None:
    """파싱된 7z -slt 엔트리 딕셔너리를 링크 메타 포함 표준 목록 항목으로 변환하여 추가합니다."""
    if "Path" not in current or current["Path"] == archive_path:
        return
    size_str = current.get("Size", "")
    packed_str = current.get("Packed Size", "")
    sz = int(size_str) if size_str.isdigit() else 0
    csz = int(packed_str) if packed_str.isdigit() else sz

    sym_target = current.get("Symbolic Link", "").strip()
    hard_target = current.get("Hard Link", "").strip()
    attrs = current.get("Attributes", "")
    mode = current.get("Mode", "")
    is_sym = bool(sym_target or mode.lower().startswith("l") or "L" in attrs)
    is_hard = bool(hard_target and not is_sym)

    results.append({
        "name": current["Path"],
        "uncompressed_size": sz,
        "compressed_size": csz,
        "is_dir": current.get("Folder", "-") == "+",
        "is_encrypted": current.get("Encrypted", "-") == "+",
        "is_link": is_sym,
        "is_hardlink": is_hard,
        "link_target": sym_target or hard_target,
    })


def list_archive_entries(archive_path: str, password: Optional[str] = None) -> List[dict]:
    """아카이브 내부 파일 목록 조회 (100% 네이티브 엔진, 암호화 아카이브 및 복합 TAR 지원)."""
    abs_archive = os.path.abspath(archive_path)
    lower = abs_archive.lower()

    if lower.endswith(".alz"):
        return list_alz_entries(abs_archive, password=password)

    if lower.endswith(".tar.lz4") or lower.endswith(".lz4"):
        stream_res = _list_tar_lz4_streaming(abs_archive)
        if stream_res is not None:
            return stream_res

    if any(lower.endswith(ext) for ext in COMPOUND_TAR_EXTS):
        return _list_compound_tar_streaming(abs_archive, password=password)

    if SEVEN_ZIP_PATH:
        cmd = [SEVEN_ZIP_PATH, "l", "-slt", "-sccUTF-8"]
        cmd.append(p7z_password_arg(password, empty_marker=True))
        cmd.extend(["--", abs_archive])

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
                _append_7z_entry(results, current, abs_archive)
                current = {}
                continue
            if "=" in line_strip:
                k, v = line_strip.split("=", 1)
                current[k.strip()] = v.strip()

        if in_entries:
            _append_7z_entry(results, current, abs_archive)

        return results

    raise ValueError(f"UNSUPPORTED_ARCHIVE: {t('err_unsupported_archive_format')}")
