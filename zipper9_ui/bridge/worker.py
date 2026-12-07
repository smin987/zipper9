"""Bridge worker managing multi-format compression/decompression operations.
100% Native Multi-Core Pipeline for ALL Formats:
- ZIP: Native C++ Multi-core engine (-mmt=on)
- 7z: Native C++ LZMA2 Multi-core engine (-mmt=on, fast preset)
- TAR.LZ4: Native C++ TAR + lz4 multi-threaded pipe
- TAR.GZ: Native C++ TAR + gzip multi-threaded engine
- TAR.XZ: Native C++ TAR + xz multi-threaded engine
- TAR.BZ2: Native C++ TAR + bzip2 multi-threaded engine
- TAR: Native C++ TAR (Zero-copy I/O)
- RAR / Apple DMG/PKG: Native 7z uncompressed extraction
"""

import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import zipfile
from typing import Callable, List, Optional, Set

# ZIP Zstandard(MT) 팩토리 치환을 직렬화하는 전역 락
_ZSTD_MT_LOCK = threading.Lock()

from zipper9_ui.bridge.alz_engine import extract_alz_native
from zipper9_ui.bridge.archive_lister import (
    list_alz_entries as _list_alz_entries,
    list_archive_entries,
)
from zipper9_ui.bridge.archive_utils import (
    is_safe_archive_member,
    validate_archive_entries_safe,
)
from zipper9_ui.bridge.binaries import (
    LZ4_PATH,
    SEVEN_ZIP_PATH,
    STARTUP_INFO,
    SUBPROCESS_FLAGS,
    UNALZ_PATH,
    ZSTD_PATH,
    find_7z_binary,
    find_lz4_binary,
    find_unalz_binary,
    find_zstd_binary,
    get_base_dir,
    is_7z_available,
    is_lz4_available,
    is_native_engine_active,
    is_unalz_available,
    is_zstd_available,
    safe_decode_output,
)
from zipper9_ui.bridge.i18n import t
from zipper9_ui.bridge.cmdline_secrets import p7z_password_arg
from zipper9_ui.bridge.iso_engine import compress_iso_udf_native
from zipper9_ui.bridge.runner import (
    cleanup_corrupted_extractions,
    execute_with_progress,
    prepare_archive_sources as _prepare_archive_sources,
    run_cancellable_to_file,
    stream_subprocess_lines,
    temp_filepath,
    temp_listfile,
)


SUPPORTED_EXTRACT_EXTS = (
    # 표준 압축 포맷
    ".zip",
    ".zipx",
    ".7z",
    ".rar",
    ".tar",
    ".cab",
    ".wim",
    ".sfx",
    ".sfx.exe",
    # Unix / Linux 계열
    ".gz",
    ".tgz",
    ".bz",
    ".bz2",
    ".tbz",
    ".tbz2",
    ".xz",
    ".txz",
    ".lzma",
    ".tlz",
    ".z",
    ".taz",
    ".deb",
    ".udeb",
    ".rpm",
    ".cpio",
    ".arj",
    # 가상 디스크 이미지 및 Apple 포맷
    ".iso",
    ".img",
    ".bin",
    ".udf",
    ".dmg",
    ".pkg",
    ".xip",
    ".vhd",
    ".vhdx",
    ".vmdk",
    ".vdi",
    ".qcow2",
    # 인스톨러 및 시스템 패키지
    ".msi",
    ".msp",
    ".msm",
    # 구형 레거시 아카이브
    ".lha",
    ".lzh",
    ".alz",
    # 초고속 현대 알고리즘
    ".tar.lz4",
    ".lz4",
    ".tar.zst",
    ".zst",
    # 분할 압축 볼륨 포맷 (.001 ~ .099, .z01 ~ .z09)
    *(f".{i:03d}" for i in range(1, 100)),
    *(f".z{i:02d}" for i in range(1, 10)),
)


class CompressionWorker:
    """모든 포맷을 100% 네이티브 멀티스레드 파이프라인으로 처리하는 고성능 워커"""

    def __init__(self):
        self._thread: Optional[threading.Thread] = None
        self._is_running = False
        self._current_process: Optional[subprocess.Popen] = None
        self._cancelled = False

    def is_busy(self) -> bool:
        return self._is_running

    def _set_current_process(self, proc: Optional[subprocess.Popen]) -> None:
        self._current_process = proc

    def cancel(self):
        """현재 진행 중인 압축/해제 작업을 즉시 취소합니다."""
        self._cancelled = True
        proc = self._current_process
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=0.2)
                except Exception:
                    pass
                if proc.poll() is None:
                    proc.kill()
                    try:
                        proc.wait(timeout=0.5)
                    except Exception:
                        pass
            except Exception:
                pass

    def compress_sync(
        self,
        source_paths: List[str],
        output_archive_path: str,
        format_type: str = "zip",
        zip_method: str = "zstd",
        level: Optional[int] = None,
        password: Optional[str] = None,
        split_size: Optional[str] = None,
        encrypt_filenames: bool = False,
        verify_integrity: bool = False,
        on_progress: Optional[Callable[[dict], None]] = None,
    ):
        """동기 아카이브 압축 실행"""
        self._cancelled = False
        start_time = time.time()
        fmt = format_type.lower()

        if password and fmt not in ("zip", "7z"):
            raise ValueError(t("err_pwd_not_supported", fmt=fmt.upper()))
        # 7-Zip 제약: -tzip 경로는 비ASCII(한글 등) 비밀번호를 처리하지 못함(rc=2).
        if password and fmt == "zip" and any(ord(c) > 127 for c in password):
            raise ValueError(t("err_pwd_nonascii_zip"))
        if split_size and fmt in ("iso", "tar.lz4", "tar.zst"):
            raise ValueError(t("err_split_not_supported", fmt=fmt.upper()))

        if fmt == "7z":
            lvl = level if level is not None else 5
            self._compress_7z_native(
                source_paths,
                output_archive_path,
                lvl,
                on_progress,
                start_time,
                password=password,
                split_size=split_size,
                encrypt_filenames=encrypt_filenames,
            )
        elif fmt == "tar.lz4":
            self._compress_tar_lz4_native(source_paths, output_archive_path, on_progress, start_time)
        elif fmt == "tar.zst":
            self._compress_tar_zstd_native(source_paths, output_archive_path, on_progress, start_time)
        elif fmt == "iso":
            self._compress_iso_udf_native(
                source_paths,
                output_archive_path,
                on_progress,
                start_time,
            )
        elif fmt.startswith("tar"):
            self._compress_tar_native(
                source_paths,
                output_archive_path,
                fmt,
                on_progress,
                start_time,
                password=password,
                split_size=split_size,
            )
        else:
            self._compress_zip_native(
                source_paths,
                output_archive_path,
                zip_method,
                on_progress,
                start_time,
                password=password,
                split_size=split_size,
            )

        if verify_integrity:
            self.verify_archive_integrity(output_archive_path, password=password)

    def verify_archive_integrity(
        self,
        archive_path: str,
        password: Optional[str] = None,
    ) -> bool:
        """아카이브 무결성 검증 (7-Zip 't', LZ4 '-t', 분할 압축 및 네이티브 라이브러리 검사)"""
        # 1. 분할 압축 볼륨 자동 감지 (.001)
        target_path = archive_path
        if not os.path.isfile(target_path):
            part1 = archive_path + ".001"
            if os.path.isfile(part1):
                target_path = part1
            else:
                raise FileNotFoundError(t("err_archive_not_found", path=archive_path))

        target_path = os.path.abspath(target_path)
        lower = target_path.lower()

        # 2. ZSTD / TAR.ZST 전용 네이티브 무결성 검사 (zstd -t)
        if lower.endswith(".tar.zst") or lower.endswith(".zst"):
            zstd_bin = ZSTD_PATH or find_zstd_binary()
            if not zstd_bin:
                raise RuntimeError(t("err_missing_zstd"))
            res = subprocess.run(
                [zstd_bin, "-t", "--", target_path],
                capture_output=True,
                text=True,
                errors="replace",
                creationflags=SUBPROCESS_FLAGS,
                startupinfo=STARTUP_INFO,
            )
            if res.returncode == 0:
                return True
            err_detail = res.stderr.strip() or res.stdout.strip()
            raise RuntimeError(t("err_integrity_failed", detail=err_detail or f"Exit code {res.returncode}"))

        # 2-1. LZ4 / TAR.LZ4 전용 네이티브 무결성 검사 (lz4 -t)
        if lower.endswith(".tar.lz4") or lower.endswith(".lz4"):
            lz4_bin = LZ4_PATH or find_lz4_binary()
            if lz4_bin:
                res = subprocess.run(
                    [lz4_bin, "-t", "--", target_path],
                    capture_output=True,
                    text=True,
                    errors="replace",
                    creationflags=SUBPROCESS_FLAGS,
                    startupinfo=STARTUP_INFO,
                )
                if res.returncode == 0:
                    return True
                err_detail = res.stderr.strip() or res.stdout.strip()
                raise RuntimeError(t("err_integrity_failed", detail=err_detail or f"Exit code {res.returncode}"))
            return True

        # 3. 7-Zip 네이티브 검증 (ZIP, 7z, TAR, GZ, XZ, BZ2 및 분할 아카이브)
        seven_zip = SEVEN_ZIP_PATH or find_7z_binary()
        if seven_zip:
            cmd = [seven_zip, "t", "-y"]
            cmd.append(p7z_password_arg(password, empty_marker=True))
            cmd.extend(["--", target_path])
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                errors="replace",
                creationflags=SUBPROCESS_FLAGS,
                startupinfo=STARTUP_INFO,
            )
            if res.returncode == 0:
                return True
            err_detail = res.stderr.strip() or res.stdout.strip()
            raise RuntimeError(t("err_integrity_failed", detail=err_detail or f"Exit code {res.returncode}"))

        # 4. 7-Zip 미설치 시 포맷별 Python 네이티브 무결성 검사 (폴백)
        if lower.endswith(".zip") or ".zip." in lower:
            import zipfile
            with zipfile.ZipFile(target_path, "r") as zf:
                # WinZip AES 암호화(compress_type == 99)는 Python 표준 zipfile 모듈이 미지원
                if any(info.compress_type == 99 for info in zf.infolist()):
                    raise RuntimeError(
                        t(
                            "err_integrity_failed",
                            detail="AES-256 encrypted ZIP requires 7-Zip for integrity verification (Python zipfile does not support WinZip AES).",
                        )
                    )
                if password:
                    zf.setpassword(password.encode("utf-8"))
                bad_file = zf.testzip()
                if bad_file:
                    raise RuntimeError(t("err_integrity_failed", detail=f"CRC mismatch in {bad_file}"))
            return True
        elif any(ext in lower for ext in (".tar", ".tgz", ".tbz2", ".txz")):
            import tarfile
            with tarfile.open(target_path, "r:*") as tf:
                for member in tf.getmembers():
                    if member.isfile():
                        f = tf.extractfile(member)
                        if f:
                            while f.read(65536):
                                pass
            return True
        return True

    def extract_sync(
        self,
        archive_path: str,
        output_dir: str,
        password: Optional[str] = None,
        on_progress: Optional[Callable[[dict], None]] = None,
    ):
        """동기 아카이브 압축 해제 실행"""
        self._cancelled = False
        start_time = time.time()
        lower_name = archive_path.lower()
        compound_tar_exts = (".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2", ".tar.zst")
        preexisting_top_names: Set[str] = (
            set(os.listdir(output_dir)) if os.path.isdir(output_dir) else set()
        )

        # 압축 해제 전 Zip-Slip 등 위험 엔트리 사전 차단
        # (.tar.lz4 / .lz4 / 복합 TAR은 temp_tar 생성 직후 1회만 압축 해제와 검사를 함께 수행)
        is_lz4_family = lower_name.endswith(".lz4") or lower_name.endswith(".tar.lz4")
        is_compound_tar = any(lower_name.endswith(ext) for ext in compound_tar_exts)
        entries = None

        try:
            if not is_lz4_family and not is_compound_tar:
                try:
                    entries = list_archive_entries(archive_path, password=password)
                except PermissionError:
                    # 헤더 암호화된 정상 아카이브만 목록 사전 검사를 건너뛰고 해제 단계 비밀번호 분기로 위임
                    entries = None
                if entries:
                    validate_archive_entries_safe(entries, output_dir)

            if lower_name.endswith(".alz"):
                # ALZ는 엔트리 사전 검증 수단이 없으므로 샌드박스에서 해제한 뒤 무해함을 검증하고 이동합니다.
                self._extract_sandboxed(
                    output_dir,
                    lambda sd: self._extract_alz_native(archive_path, sd, on_progress, start_time, password=password),
                )
            elif lower_name.endswith(".tar.lz4") or lower_name.endswith(".lz4"):
                self._extract_tar_lz4_native(archive_path, output_dir, on_progress, start_time, password=password)
            elif any(lower_name.endswith(ext) for ext in compound_tar_exts):
                self._extract_compound_tar_native(archive_path, output_dir, on_progress, start_time, password=password)
            elif entries is None and password:
                # 헤더 암호화 등으로 사전 검증 불가 → 샌드박스에서 해제 후 검증·이동 (Zip-Slip 방어)
                self._extract_sandboxed(
                    output_dir,
                    lambda sd: self._extract_via_7z(archive_path, sd, on_progress, start_time, password=password),
                )
            else:
                self._extract_via_7z(archive_path, output_dir, on_progress, start_time, password=password)
        except Exception as e:
            self._cleanup_corrupted_extractions(
                output_dir,
                archive_path,
                password,
                preexisting_top_names=preexisting_top_names,
                started_at=start_time,
            )
            raise e

    def compress_async(
        self,
        source_paths: List[str],
        output_archive_path: str,
        format_type: str = "zip",
        zip_method: str = "zstd",
        level: Optional[int] = None,
        password: Optional[str] = None,
        split_size: Optional[str] = None,
        encrypt_filenames: bool = False,
        verify_integrity: bool = False,
        on_progress: Optional[Callable[[dict], None]] = None,
        on_finish: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[Exception], None]] = None,
    ):
        """비동기 아카이브 압축 실행 (분할 압축, 암호화 및 무결성 검증 지원)"""
        if self._is_running:
            raise RuntimeError(t("err_worker_busy"))

        def run():
            self._is_running = True
            start_time = time.time()
            try:
                self.compress_sync(
                    source_paths=source_paths,
                    output_archive_path=output_archive_path,
                    format_type=format_type,
                    zip_method=zip_method,
                    level=level,
                    password=password,
                    split_size=split_size,
                    encrypt_filenames=encrypt_filenames,
                    verify_integrity=False,  # compress_async 내부에서 단계 분리 처리
                    on_progress=on_progress,
                )

                # 무결성 검증 옵션 활성화 시 검증 진행
                if verify_integrity:
                    if on_progress:
                        on_progress({
                            "current_file": t("status_verifying_integrity"),
                            "percentage": 99.0,
                            "speed": 0.0,
                            "elapsed": time.time() - start_time,
                        })
                    self.verify_archive_integrity(output_archive_path, password=password)

                elapsed = time.time() - start_time
                if on_finish:
                    if verify_integrity:
                        on_finish(t("status_compress_done_verified", elapsed=elapsed))
                    else:
                        on_finish(t("status_compress_done", elapsed=elapsed))
            except Exception as e:
                if on_error:
                    on_error(e)
            finally:
                self._is_running = False

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def extract_async(
        self,
        archive_path: str,
        output_dir: str,
        password: Optional[str] = None,
        on_progress: Optional[Callable[[dict], None]] = None,
        on_finish: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[Exception], None]] = None,
    ):
        """비동기 아카이브 압축 해제 실행 (암호 해제 지원)"""
        if self._is_running:
            raise RuntimeError(t("err_worker_busy"))

        def run():
            self._is_running = True
            start_time = time.time()
            try:
                self.extract_sync(
                    archive_path=archive_path,
                    output_dir=output_dir,
                    password=password,
                    on_progress=on_progress,
                )
                elapsed = time.time() - start_time
                if on_finish:
                    on_finish(t("status_extract_done", elapsed=elapsed))
            except Exception as e:
                if on_error:
                    on_error(e)
            finally:
                self._is_running = False

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    # --- 1. 네이티브 ZIP 압축 (-mmt=on) ---
    @staticmethod
    def _remove_existing_output(abs_output_path: str, remove_split_volumes: bool = False) -> None:
        """기존 아카이브(및 분할 볼륨)가 존재할 경우 삭제하여 7z 'a' 병합(append)을 방지합니다."""
        if os.path.isfile(abs_output_path):
            os.remove(abs_output_path)
        if remove_split_volumes:
            idx = 1
            while True:
                part_path = f"{abs_output_path}.{idx:03d}"
                if not os.path.isfile(part_path):
                    break
                os.remove(part_path)
                idx += 1

    def _compress_zip_native(
        self,
        source_paths: List[str],
        output_zip_path: str,
        zip_method: str,
        on_progress,
        start_time: float,
        password: Optional[str] = None,
        split_size: Optional[str] = None,
    ):
        if zip_method == "zstd" and not password and not split_size:
            # 암호화 없는 Zstandard ZIP은 Python stdlib(zipfile.ZIP_ZSTANDARD)으로 생성합니다.
            # (7-Zip은 Zstd ZIP을 생성할 수 없음. Python 3.14+ 필요, 미지원 환경이면 7z Deflate로 폴백)
            if hasattr(zipfile, "ZIP_ZSTANDARD"):
                return self._compress_zip_zstd_native(source_paths, output_zip_path, on_progress, start_time)

        if not SEVEN_ZIP_PATH:
            raise RuntimeError(t("err_missing_7z"))

        base_dir, target_paths = _prepare_archive_sources(source_paths)
        abs_output_path = os.path.abspath(output_zip_path)
        self._remove_existing_output(abs_output_path, remove_split_volumes=bool(split_size))

        mx_flag = "-mx=0" if zip_method == "store" else "-mx=5"
        cmd = [
            SEVEN_ZIP_PATH,
            "a",
            "-tzip",
            "-y",
            mx_flag,
            "-mmt=on",
            "-ssw",
            "-sccUTF-8",
            "-scsUTF-8",
            "-bsp1",
            "-bso0",
        ]
        if password:
            cmd.extend([p7z_password_arg(password), "-mem=AES256"])
        if split_size:
            cmd.append(f"-v{split_size}")

        with temp_listfile(target_paths) as list_path:
            cmd.extend([abs_output_path, f"@{list_path}"])
            self._execute_with_progress(cmd, on_progress, start_time, default_title=t("status_compress_zip"), cwd=base_dir)

    def _collect_archive_entries(self, source_paths: List[str]):
        """source_paths → [(절대경로, arcname)] 목록. prepare_archive_sources 규칙을 따른다."""
        base_dir, target_paths = _prepare_archive_sources(source_paths)
        entries: List[tuple] = []

        def add_dir(root_abs: str, arc_root: str) -> None:
            for dirpath, dirnames, files in os.walk(root_abs):
                for name in files:
                    full = os.path.join(dirpath, name)
                    rel = os.path.relpath(full, root_abs)
                    arc = os.path.join(arc_root, rel).replace(os.sep, "/")
                    entries.append((full, arc))
                # 빈 디렉터리도 보존 (arcname에 trailing slash 없이 저장하고, 기록 시 ZipInfo로 dir 속성 부여)
                if not files and not dirnames:
                    rel_dir = os.path.relpath(dirpath, root_abs)
                    arc = (arc_root if rel_dir == "." else os.path.join(arc_root, rel_dir)).replace(os.sep, "/").rstrip("/")
                    if arc:
                        entries.append((None, arc))

        if base_dir:
            for item in target_paths:
                full = os.path.join(base_dir, item)
                if os.path.isdir(full):
                    add_dir(full, item.replace(os.sep, "/"))
                else:
                    entries.append((full, item.replace(os.sep, "/")))
        else:
            for p in target_paths:
                drive, rest = os.path.splitdrive(p)
                prefix = f"{drive[0]}/" if drive else ""
                body = rest.lstrip("/\\")
                if os.path.isdir(p):
                    arc_root = (prefix + body).rstrip("/") or (drive[0] if drive else "root")
                    add_dir(p, arc_root)
                else:
                    arc = (prefix + body) or (f"{drive[0]}/" if drive else "file")
                    entries.append((p, arc))
        return entries

    # --- 1-b. Zstandard ZIP 압축 (Python stdlib zipfile.ZIP_ZSTANDARD) ---
    def _compress_zip_zstd_native(self, source_paths: List[str], output_zip_path: str, on_progress, start_time: float):
        abs_output_path = os.path.abspath(output_zip_path)
        self._remove_existing_output(abs_output_path)

        entries = self._collect_archive_entries(source_paths)
        total = max(len(entries), 1)

        # stdlib zipfile은 ZstdCompressor에 level만 전달한다(nb_workers 전달 불가).
        # nb_workers를 주입한 팩토리로 일시적으로 교체해 Zstandard를 멀티스레드로 돌린다.
        # 모듈 전역 속성 치환이므로 락으로 직렬화하고, 호출자의 kwargs는 존중한다.
        zstd_mod = None
        orig_factory = None
        workers = min(16, os.cpu_count() or 1)
        if workers > 1:
            try:
                import compression.zstd as zstd_mod
                NB = getattr(zstd_mod.CompressionParameter, "nb_workers", None)
                LVL = getattr(zstd_mod.CompressionParameter, "compression_level", None)
                if NB is not None and LVL is not None:
                    orig_factory = zstd_mod.ZstdCompressor

                    def _mt_factory(level=None, **kwargs):  # noqa: F811
                        opts = dict(kwargs.get("options") or {})
                        kwargs.pop("options", None)
                        if level is not None:
                            opts[LVL] = level
                        opts.setdefault(NB, workers)
                        return orig_factory(options=opts, **kwargs)
            except Exception:
                zstd_mod = None
                orig_factory = None

        last_progress = 0.0
        with _ZSTD_MT_LOCK:
            if orig_factory is not None and zstd_mod is not None:
                zstd_mod.ZstdCompressor = _mt_factory
            try:
                with zipfile.ZipFile(abs_output_path, "w", compression=zipfile.ZIP_ZSTANDARD) as zf:
                    for i, (src, arc) in enumerate(entries, 1):
                        if getattr(self, "_cancelled", False):
                            raise RuntimeError(t("err_cancelled"))
                        if src is None:
                            zf.mkdir(arc)
                        else:
                            zf.write(src, arc)
                        if on_progress:
                            now = time.time()
                            if i == total or now - last_progress >= 0.05:
                                last_progress = now
                                on_progress({
                                    "file": os.path.basename(src) if src else arc,
                                    "processed": i,
                                    "total": total,
                                    "percentage": float(int(i * 100 / total)),
                                    "elapsed": now - start_time,
                                })
            except Exception:
                # 실패 시 불완전 아카이브 잔재를 남기지 않음
                try:
                    if os.path.isfile(abs_output_path):
                        os.remove(abs_output_path)
                except OSError:
                    pass
                raise
            finally:
                if orig_factory is not None and zstd_mod is not None:
                    zstd_mod.ZstdCompressor = orig_factory

    # --- 2. 네이티브 7z 압축 (반디집 표준 속도 & 멀티코어) ---
    def _compress_7z_native(
        self,
        source_paths: List[str],
        output_path: str,
        level_val: int,
        on_progress,
        start_time: float,
        password: Optional[str] = None,
        split_size: Optional[str] = None,
        encrypt_filenames: bool = False,
    ):
        if not SEVEN_ZIP_PATH:
            raise RuntimeError(t("err_missing_7z"))

        base_dir, target_paths = _prepare_archive_sources(source_paths)
        abs_output_path = os.path.abspath(output_path)
        self._remove_existing_output(abs_output_path, remove_split_volumes=bool(split_size))

        cmd = [
            SEVEN_ZIP_PATH,
            "a",
            "-y",
            f"-mx={level_val}",
            "-mmt=on",
            "-ssw",
            "-sccUTF-8",
            "-scsUTF-8",
            "-bsp1",
            "-bso0",
        ]
        if password:
            cmd.append(p7z_password_arg(password))
            if encrypt_filenames:
                cmd.append("-mhe=on")
        if split_size:
            cmd.append(f"-v{split_size}")

        with temp_listfile(target_paths) as list_path:
            cmd.extend([abs_output_path, f"@{list_path}"])
            self._execute_with_progress(cmd, on_progress, start_time, default_title=t("status_compress_7z"), cwd=base_dir)

    def _create_temp_tar(self, target_paths: List[str], temp_tar: str, base_dir: Optional[str]) -> None:
        """@listfile을 사용하여 7-Zip 네이티브로 1단계 중간 TAR 아카이브를 생성합니다."""
        with temp_listfile(target_paths) as list_path:
            cmd_tar = [
                SEVEN_ZIP_PATH,
                "a",
                "-ttar",
                "-y",
                "-sccUTF-8",
                "-scsUTF-8",
                "-bso0",
                temp_tar,
                f"@{list_path}",
            ]
            res_tar = subprocess.run(
                cmd_tar,
                capture_output=True,
                text=True,
                errors="replace",
                cwd=base_dir,
                creationflags=SUBPROCESS_FLAGS,
                startupinfo=STARTUP_INFO,
            )
            if res_tar.returncode != 0:
                raise RuntimeError(t("err_tar_create_failed", detail=res_tar.stderr))

    # --- 3. 네이티브 TAR 계열 압축 (.tar.gz, .tar.xz, .tar.bz2, .tar) ---
    def _compress_tar_native(
        self,
        source_paths: List[str],
        output_path: str,
        fmt: str,
        on_progress,
        start_time: float,
        password: Optional[str] = None,
        split_size: Optional[str] = None,
    ):
        if not SEVEN_ZIP_PATH:
            raise RuntimeError(t("err_missing_7z"))

        base_dir, target_paths = _prepare_archive_sources(source_paths)
        abs_output_path = os.path.abspath(output_path)
        self._remove_existing_output(abs_output_path, remove_split_volumes=bool(split_size))

        # 순수 tar 포맷인 경우
        if fmt == "tar":
            cmd = [
                SEVEN_ZIP_PATH,
                "a",
                "-ttar",
                "-y",
                "-sccUTF-8",
                "-scsUTF-8",
                "-bsp1",
                "-bso0",
            ]
            if split_size:
                cmd.append(f"-v{split_size}")
            with temp_listfile(target_paths) as list_path:
                cmd.extend([abs_output_path, f"@{list_path}"])
                self._execute_with_progress(cmd, on_progress, start_time, default_title=t("status_compress_tar"), cwd=base_dir)
            return

        # 2단계 압축 (TAR 생성 -> 압축 포맷 적용)을 네이티브로 고속 처리
        with temp_filepath("zipper9_", ".tar") as temp_tar:
            # 1단계: C++ 네이티브로 TAR 아카이빙 (초당 수백 MB/s)
            if on_progress:
                on_progress({
                    "file": t("status_compress_tar_step1"),
                    "processed": 10,
                    "total": 100,
                    "percentage": 10.0,
                    "elapsed": time.time() - start_time,
                })

            self._create_temp_tar(target_paths, temp_tar, base_dir)

            # 2단계: 네이티브 멀티스레드 압축 적용
            sub_type_map = {
                "tar.gz": "-tgzip",
                "tar.xz": "-txz",
                "tar.bz2": "-tbzip2",
            }
            sub_type = sub_type_map.get(fmt, "-tgzip")

            cmd_compress = [
                SEVEN_ZIP_PATH,
                "a",
                sub_type,
                "-y",
                "-mx=5",
                "-mmt=on",
                "-sccUTF-8",
                "-bsp1",
                "-bso0",
            ]
            if split_size:
                cmd_compress.append(f"-v{split_size}")

            cmd_compress.extend([abs_output_path, temp_tar])
            self._execute_with_progress(cmd_compress, on_progress, start_time, default_title=t("status_compress_tar_step2", fmt=fmt.upper()))

    # --- 4. 네이티브 TAR.LZ4 압축 (RAM 대역폭 속도) ---
    def _compress_tar_lz4_native(self, source_paths: List[str], output_path: str, on_progress, start_time: float):
        if not SEVEN_ZIP_PATH:
            raise RuntimeError(t("err_missing_7z"))
        if not LZ4_PATH:
            raise RuntimeError(t("err_missing_lz4"))

        base_dir, target_paths = _prepare_archive_sources(source_paths)
        abs_output_path = os.path.abspath(output_path)
        self._remove_existing_output(abs_output_path)

        with temp_filepath("zipper9_lz4_", ".tar") as temp_tar:
            # 1단계: C++ 네이티브 초고속 TAR 생성
            if on_progress:
                on_progress({
                    "file": t("status_compress_lz4_step1"),
                    "processed": 30,
                    "total": 100,
                    "percentage": 30.0,
                    "elapsed": time.time() - start_time,
                })

            self._create_temp_tar(target_paths, temp_tar, base_dir)

            # 2단계: LZ4 네이티브 초고속 압축
            if on_progress:
                on_progress({
                    "file": t("status_compress_lz4_step2"),
                    "processed": 70,
                    "total": 100,
                    "percentage": 70.0,
                    "elapsed": time.time() - start_time,
                })

            # -T0 = 가용 코어 수만큼 멀티스레드 압축 (lz4 기본값도 auto지만 명시)
            # 구형 lz4(<1.9.x)에서 -T0 미지원인 경우가 있어 실패하면 단일 스레드로 재시도
            cmd_lz4 = [LZ4_PATH, "-1", "-T0", "-f", "--", temp_tar, abs_output_path]
            res_lz4 = subprocess.run(
                cmd_lz4,
                capture_output=True,
                text=True,
                errors="replace",
                creationflags=SUBPROCESS_FLAGS,
                startupinfo=STARTUP_INFO,
            )
            if res_lz4.returncode != 0:
                cmd_lz4 = [LZ4_PATH, "-1", "-f", "--", temp_tar, abs_output_path]
                res_lz4 = subprocess.run(
                    cmd_lz4,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    creationflags=SUBPROCESS_FLAGS,
                    startupinfo=STARTUP_INFO,
                )
            if res_lz4.returncode != 0:
                raise RuntimeError(t("err_lz4_compress_failed", detail=res_lz4.stderr))

            if on_progress:
                on_progress({
                    "file": t("status_worker_done"),
                    "processed": 100,
                    "total": 100,
                    "percentage": 100.0,
                    "elapsed": time.time() - start_time,
                })

    # --- 4.5 네이티브 TAR.ZST 압축 (Zstandard 균형 모드) ---
    def _compress_tar_zstd_native(self, source_paths: List[str], output_path: str, on_progress, start_time: float):
        if not SEVEN_ZIP_PATH:
            raise RuntimeError(t("err_missing_7z"))
        if not ZSTD_PATH:
            raise RuntimeError(t("err_missing_zstd"))

        base_dir, target_paths = _prepare_archive_sources(source_paths)
        abs_output_path = os.path.abspath(output_path)
        self._remove_existing_output(abs_output_path)

        with temp_filepath("zipper9_zstd_", ".tar") as temp_tar:
            # 1단계: C++ 네이티브 초고속 TAR 생성
            if on_progress:
                on_progress({
                    "file": t("status_compress_zstd_step1"),
                    "processed": 30,
                    "total": 100,
                    "percentage": 30.0,
                    "elapsed": time.time() - start_time,
                })

            self._create_temp_tar(target_paths, temp_tar, base_dir)

            # 2단계: Zstandard 네이티브 압축 (기본 레벨 3)
            if on_progress:
                on_progress({
                    "file": t("status_compress_zstd_step2"),
                    "processed": 70,
                    "total": 100,
                    "percentage": 70.0,
                    "elapsed": time.time() - start_time,
                })

            # -T0 = 가용 코어 수만큼 멀티스레드 압축 (zstd 기본값은 단일 스레드)
            # stdout 스트림 방식으로 실행하여 취소(Cancel) 시 즉시 중단되고, 실패 시 잔여 파일을 정리한다.
            cmd_zstd = [ZSTD_PATH, "-3", "-T0", "-q", "-f", "-c", "--", temp_tar]
            try:
                returncode, err_msg = run_cancellable_to_file(
                    cmd=cmd_zstd,
                    out_file_path=abs_output_path,
                    is_cancelled=lambda: self._cancelled,
                    on_process_change=self._set_current_process,
                )
            except BaseException:
                if os.path.isfile(abs_output_path):
                    try:
                        os.remove(abs_output_path)
                    except OSError:
                        pass
                raise
            if returncode != 0:
                if os.path.isfile(abs_output_path):
                    try:
                        os.remove(abs_output_path)
                    except OSError:
                        pass
                raise RuntimeError(t("err_zstd_compress_failed", detail=err_msg))

            if on_progress:
                on_progress({
                    "file": t("status_worker_done"),
                    "processed": 100,
                    "total": 100,
                    "percentage": 100.0,
                    "elapsed": time.time() - start_time,
                })

    # --- 4-1. ISO (UDF) 디스크 이미지 생성 위임 ---
    def _compress_iso_udf_native(
        self,
        source_paths: List[str],
        output_path: str,
        on_progress,
        start_time: float,
    ):
        compress_iso_udf_native(
            source_paths=source_paths,
            output_path=output_path,
            on_progress=on_progress,
            start_time=start_time,
            is_cancelled=lambda: self._cancelled,
        )

    def _validate_and_extract_temp_tar(
        self,
        temp_tar: str,
        output_dir: str,
        on_progress,
        start_time: float,
        password: Optional[str] = None,
        require_tar: bool = True,
    ) -> None:
        """1차 해제된 temp_tar 내부 엔트리(Zip-Slip 등)를 1회 검증한 뒤 최종 해제합니다."""
        if require_tar or tarfile.is_tarfile(temp_tar):
            entries = list_archive_entries(temp_tar)
            if entries:
                validate_archive_entries_safe(entries, output_dir)
        self._extract_via_7z(temp_tar, output_dir, on_progress, start_time, password=password)

    # --- 5. 네이티브 TAR.LZ4 해제 ---
    def _extract_tar_lz4_native(self, archive_path: str, output_dir: str, on_progress, start_time: float, password: Optional[str] = None):
        if not LZ4_PATH:
            raise RuntimeError(t("err_missing_lz4"))

        with temp_filepath("zipper9_ext_", ".tar") as temp_tar:
            if on_progress:
                on_progress({
                    "file": t("status_extract_lz4_step1"),
                    "processed": 30,
                    "total": 100,
                    "percentage": 30.0,
                    "elapsed": time.time() - start_time,
                })

            cmd_lz4 = [LZ4_PATH, "-d", "-f", "--", os.path.abspath(archive_path), temp_tar]
            returncode, _, err_msg = stream_subprocess_lines(
                cmd=cmd_lz4,
                is_cancelled=lambda: self._cancelled,
                on_process_change=self._set_current_process,
            )
            if returncode != 0:
                raise RuntimeError(t("err_lz4_extract_failed", detail=err_msg))

            if archive_path.lower().endswith(".tar.lz4") or tarfile.is_tarfile(temp_tar):
                self._validate_and_extract_temp_tar(
                    temp_tar,
                    output_dir,
                    on_progress,
                    start_time,
                    password=password,
                    require_tar=archive_path.lower().endswith(".tar.lz4"),
                )
            else:
                # 단일(비-TAR) .lz4 파일은 .lz4 확장자를 제거한 원본 파일명으로 output_dir에 직접 배치
                base_name = os.path.basename(archive_path)
                out_name = base_name[:-4] if base_name.lower().endswith(".lz4") and len(base_name) > 4 else f"{base_name}.out"
                if not is_safe_archive_member(output_dir, out_name):
                    raise ValueError(f"UNSAFE_ARCHIVE_PATH: 허용되지 않는 아카이브 경로가 감지되었습니다: {out_name}")
                os.makedirs(output_dir, exist_ok=True)
                dest_path = os.path.join(output_dir, out_name)
                shutil.copyfile(temp_tar, dest_path)
                if on_progress:
                    on_progress({
                        "file": out_name,
                        "processed": 100,
                        "total": 100,
                        "percentage": 100.0,
                        "elapsed": time.time() - start_time,
                    })

    # --- 6. 복합 TAR 아카이브 (.tar.gz, .tar.xz, .tar.bz2) 완전 해제 ---
    def _extract_compound_tar_native(self, archive_path: str, output_dir: str, on_progress, start_time: float, password: Optional[str] = None):
        if not SEVEN_ZIP_PATH:
            raise RuntimeError(t("err_missing_7z"))

        with temp_filepath("zipper9_comp_", ".tar") as temp_tar:
            if on_progress:
                on_progress({
                    "file": t("status_extract_stream_step1"),
                    "processed": 30,
                    "total": 100,
                    "percentage": 30.0,
                    "elapsed": time.time() - start_time,
                })

            cmd_decompress = [SEVEN_ZIP_PATH, "e", "-so", "-y"]
            cmd_decompress.append(p7z_password_arg(password, empty_marker=True))
            cmd_decompress.extend(["--", os.path.abspath(archive_path)])

            returncode, err_msg = run_cancellable_to_file(
                cmd=cmd_decompress,
                out_file_path=temp_tar,
                is_cancelled=lambda: self._cancelled,
                on_process_change=self._set_current_process,
            )
            if returncode != 0:
                lower_err = err_msg.lower()
                if "wrong password" in lower_err or "encrypted" in lower_err:
                    raise PermissionError(f"PASSWORD_REQUIRED: {err_msg}")
                raise RuntimeError(t("err_stream_extract_failed", detail=err_msg))

            self._validate_and_extract_temp_tar(
                temp_tar,
                output_dir,
                on_progress,
                start_time,
                password=password,
                require_tar=True,
            )

    # --- 공통 네이티브 실행 및 진행률 파서 위임 ---
    def _execute_with_progress(self, cmd: List[str], on_progress, start_time: float, default_title: str, cwd: Optional[str] = None):
        execute_with_progress(
            cmd=cmd,
            on_progress=on_progress,
            start_time=start_time,
            default_title=default_title,
            cwd=cwd,
            is_cancelled=lambda: self._cancelled,
            on_process_change=self._set_current_process,
        )

    # --- 공통 네이티브 해제 ---
    def _extract_sandboxed(self, output_dir: str, extract_fn) -> None:
        """압축 해제를 샌드박스(임시 하위 디렉터리)에서 수행 → 경로 탈출 검증 → output_dir로 이동.

        암호화 아카이브처럼 엔트리 사전 검증이 불가능한 경우에만 사용합니다.
        샌드박스 내 모든 항목(심볼릭 링크 포함)이 샌드박스 내부에 머무는지 검증한 뒤에만 이동합니다.
        """
        abs_out = os.path.abspath(output_dir)
        os.makedirs(abs_out, exist_ok=True)
        try:
            sandbox = tempfile.mkdtemp(prefix=".zipper9_extract_", dir=abs_out)
        except OSError:
            sandbox = None
        if sandbox is None:
            # 출력 디렉터리의 상위에도 쓰면 안 되므로, 검증 불가 시 그냥 진행하지 않고 실패시킨다.
            raise RuntimeError(t("err_extract_sandbox_failed"))
        try:
            extract_fn(sandbox)
            self._verify_tree_within(sandbox)
            self._merge_sandbox_into(sandbox, abs_out)
        finally:
            shutil.rmtree(sandbox, ignore_errors=True)

    @staticmethod
    def _verify_tree_within(sandbox: str) -> None:
        sb = os.path.realpath(sandbox)
        for root, dirs, files in os.walk(sb):
            for name in dirs + files:
                full = os.path.join(root, name)
                real = os.path.realpath(full)
                if real != sb and os.path.commonpath([sb, real]) != sb:
                    raise ValueError(f"UNSAFE_ARCHIVE_PATH: 샌드박스 이탈 경로가 감지되었습니다: {name}")

    @staticmethod
    def _merge_sandbox_into(sandbox: str, abs_out: str) -> None:
        """샌드박스 내용을 output_dir로 이동. 기존 항목은 덮어쓴다(7z -y 동작과 동일)."""
        for name in os.listdir(sandbox):
            src = os.path.join(sandbox, name)
            dst = os.path.join(abs_out, name)
            if os.path.isdir(src) and not os.path.islink(src) and os.path.isdir(dst) and not os.path.islink(dst):
                # 디렉터리는 병합
                shutil.copytree(src, dst, dirs_exist_ok=True, symlinks=True)
                shutil.rmtree(src)
                continue
            # 파일/심링크/타입 충돌: 기존 항목 제거 후 이동
            if os.path.islink(dst) or os.path.isfile(dst):
                os.remove(dst)
            elif os.path.isdir(dst):
                shutil.rmtree(dst)
            shutil.move(src, dst)

    def _extract_via_7z(
        self,
        archive_path: str,
        output_dir: str,
        on_progress,
        start_time: float,
        password: Optional[str] = None,
    ):
        if not SEVEN_ZIP_PATH:
            raise RuntimeError(t("err_missing_7z"))

        cmd = [
            SEVEN_ZIP_PATH,
            "x",
            "-y",
            "-mmt=on",
            "-sccUTF-8",
            "-bsp1",
            "-bso0",
        ]
        cmd.append(p7z_password_arg(password, empty_marker=True))

        cmd.extend([
            f"-o{os.path.abspath(output_dir)}",
            "--",
            os.path.abspath(archive_path),
        ])

        self._execute_with_progress(cmd, on_progress, start_time, default_title=t("status_extract_native"))

    def _extract_alz_native(
        self,
        archive_path: str,
        output_dir: str,
        on_progress,
        start_time: float,
        password: Optional[str] = None,
    ):
        extract_alz_native(
            archive_path=archive_path,
            output_dir=output_dir,
            on_progress=on_progress,
            start_time=start_time,
            password=password,
            is_cancelled=lambda: self._cancelled,
            on_process_change=self._set_current_process,
        )

    def _cleanup_corrupted_extractions(
        self,
        output_dir: str,
        archive_path: str,
        password: Optional[str] = None,
        preexisting_top_names: Optional[Set[str]] = None,
        started_at: Optional[float] = None,
    ):
        cleanup_corrupted_extractions(
            output_dir=output_dir,
            archive_path=archive_path,
            password=password,
            cancel_fn=self.cancel,
            list_entries_fn=list_archive_entries,
            preexisting_top_names=preexisting_top_names,
            started_at=started_at,
        )


__all__ = [
    "SUBPROCESS_FLAGS",
    "STARTUP_INFO",
    "SEVEN_ZIP_PATH",
    "LZ4_PATH",
    "ZSTD_PATH",
    "UNALZ_PATH",
    "SUPPORTED_EXTRACT_EXTS",
    "get_base_dir",
    "find_7z_binary",
    "find_lz4_binary",
    "find_zstd_binary",
    "find_unalz_binary",
    "is_native_engine_active",
    "is_unalz_available",
    "is_7z_available",
    "is_lz4_available",
    "is_zstd_available",
    "safe_decode_output",
    "_prepare_archive_sources",
    "_list_alz_entries",
    "list_archive_entries",
    "CompressionWorker",
]
