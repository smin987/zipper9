"""공통 서브프로세스 진행률 실행기, 소스 경로 정규화, @listfile 및 실패 롤백 정리 유틸리티."""

from contextlib import contextmanager
import os
import re
import shutil
import subprocess
import tempfile
import time
from typing import Callable, Iterator, List, Optional, Set, Tuple

from zipper9_ui.bridge.archive_utils import is_safe_archive_member
from zipper9_ui.bridge.binaries import (
    STARTUP_INFO,
    SUBPROCESS_FLAGS,
    safe_decode_output,
)
from zipper9_ui.bridge.i18n import t


def prepare_archive_sources(source_paths: List[str]) -> Tuple[Optional[str], List[str]]:
    """아카이브 생성 시 불필요한 전체 경로 포함 방지:
    동일 부모 폴더 내 항목들이면 base_dir과 상대 경로 목록을 반환."""
    norm_paths = [os.path.abspath(os.path.normpath(p)) for p in source_paths]
    parents = [os.path.dirname(p) for p in norm_paths]
    if len(set(parents)) == 1 and parents[0]:
        base_dir = parents[0]
        rel_paths = [os.path.basename(p) for p in norm_paths]
        return base_dir, rel_paths
    return None, norm_paths


@contextmanager
def temp_filepath(prefix: str, suffix: str) -> Iterator[str]:
    """안전한 임시 파일 경로를 생성하고 블록 종료 시 자동 삭제합니다."""
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=suffix)
    os.close(fd)
    try:
        os.remove(path)
    except Exception:
        pass
    try:
        yield path
    finally:
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass


@contextmanager
def temp_listfile(paths: List[str]) -> Iterator[str]:
    """Windows 32KB 커맨드라인 길이 제한을 회피하기 위한 UTF-8 @listfile 컨텍스트."""
    fd, list_path = tempfile.mkstemp(prefix="zipper9_list_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(paths))
        yield list_path
    finally:
        if os.path.exists(list_path):
            try:
                os.remove(list_path)
            except Exception:
                pass


def stream_subprocess_lines(
    cmd: List[str],
    on_line: Optional[Callable[[str], None]] = None,
    cwd: Optional[str] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
    on_process_change: Optional[Callable[[Optional[subprocess.Popen]], None]] = None,
) -> Tuple[int, str, str]:
    """서브프로세스를 실행하고 \\r/\\n 단위로 stdout 라인을 스트리밍하며 취소를 감시합니다."""
    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        cwd=cwd,
        creationflags=SUBPROCESS_FLAGS,
        startupinfo=STARTUP_INFO,
    )
    if on_process_change:
        on_process_change(process)

    buffer = b""

    try:
        assert process.stdout is not None and process.stderr is not None
        while True:
            if is_cancelled and is_cancelled():
                try:
                    process.terminate()
                    process.kill()
                except Exception:
                    pass
                raise RuntimeError(t("err_cancelled"))

            chunk = process.stdout.read(64)
            if not chunk:
                if process.poll() is not None:
                    break
                time.sleep(0.01)
                continue

            buffer += chunk
            while b"\r" in buffer or b"\n" in buffer:
                idx_r = buffer.find(b"\r")
                idx_n = buffer.find(b"\n")
                if idx_r != -1 and (idx_n == -1 or idx_r < idx_n):
                    split_idx = idx_r
                else:
                    split_idx = idx_n

                raw_line = buffer[:split_idx]
                buffer = buffer[split_idx + 1:]

                line_str = safe_decode_output(raw_line).strip()
                if line_str and on_line:
                    on_line(line_str)

        process.wait()
        if is_cancelled and is_cancelled():
            raise RuntimeError(t("err_cancelled"))

        rest_out = safe_decode_output(buffer + process.stdout.read())
        err_text = safe_decode_output(process.stderr.read())
        return process.returncode, rest_out, err_text
    finally:
        if on_process_change:
            on_process_change(None)
        try:
            if process.stdout:
                process.stdout.close()
            if process.stderr:
                process.stderr.close()
        except Exception:
            pass


def run_cancellable_to_file(
    cmd: List[str],
    out_file_path: str,
    is_cancelled: Optional[Callable[[], bool]] = None,
    on_process_change: Optional[Callable[[Optional[subprocess.Popen]], None]] = None,
) -> Tuple[int, str]:
    """stdout 바이너리 스트림을 파일로 쓰면서 취소를 즉시 감시합니다."""
    with open(out_file_path, "wb") as f_out:
        process = subprocess.Popen(
            cmd,
            stdout=f_out,
            stderr=subprocess.PIPE,
            creationflags=SUBPROCESS_FLAGS,
            startupinfo=STARTUP_INFO,
        )
        if on_process_change:
            on_process_change(process)

        try:
            while process.poll() is None:
                if is_cancelled and is_cancelled():
                    try:
                        process.terminate()
                        process.kill()
                    except Exception:
                        pass
                    raise RuntimeError(t("err_cancelled"))
                time.sleep(0.05)

            if is_cancelled and is_cancelled():
                raise RuntimeError(t("err_cancelled"))

            err_raw = process.stderr.read() if process.stderr else b""
            return process.returncode, safe_decode_output(err_raw)
        finally:
            if on_process_change:
                on_process_change(None)
            try:
                if process.stderr:
                    process.stderr.close()
            except Exception:
                pass


def execute_with_progress(
    cmd: List[str],
    on_progress: Optional[Callable[[dict], None]],
    start_time: float,
    default_title: str,
    cwd: Optional[str] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
    on_process_change: Optional[Callable[[Optional[subprocess.Popen]], None]] = None,
) -> None:
    """7-Zip 계열 명령의 진행률(%)과 현재 파일명을 파싱하여 콜백을 전달합니다."""
    last_file = default_title
    pct_pattern = re.compile(r"(\d+)%")
    last_callback_time = 0.0

    def _handle_line(line_str: str) -> None:
        nonlocal last_file, last_callback_time
        match = pct_pattern.search(line_str)
        if not match:
            return
        pct = float(match.group(1))
        if "+" in line_str:
            extracted = line_str.split("+")[-1].strip()
            if extracted:
                last_file = extracted

        now = time.time()
        if on_progress and (now - last_callback_time >= 0.04 or pct >= 100.0):
            last_callback_time = now
            on_progress({
                "file": last_file,
                "processed": int(pct),
                "total": 100,
                "percentage": pct,
                "elapsed": now - start_time,
            })

    returncode, _, err_msg = stream_subprocess_lines(
        cmd=cmd,
        on_line=_handle_line,
        cwd=cwd,
        is_cancelled=is_cancelled,
        on_process_change=on_process_change,
    )

    if returncode != 0:
        if not err_msg.strip():
            err_msg = t("err_subprocess_generic")
        lower_err = err_msg.lower()
        if (
            "wrong password" in lower_err
            or "data error in encrypted file" in lower_err
            or "cannot open encrypted" in lower_err
        ):
            raise PermissionError(f"PASSWORD_REQUIRED: {err_msg}")
        raise RuntimeError(t("err_subprocess_code", code=returncode, detail=err_msg))

    if on_progress:
        on_progress({
            "file": t("status_worker_done"),
            "processed": 100,
            "total": 100,
            "percentage": 100.0,
            "elapsed": time.time() - start_time,
        })


def cleanup_corrupted_extractions(
    output_dir: str,
    archive_path: str,
    password: Optional[str] = None,
    cancel_fn: Optional[Callable[[], None]] = None,
    list_entries_fn: Optional[Callable[..., List[dict]]] = None,
    preexisting_top_names: Optional[Set[str]] = None,
    started_at: Optional[float] = None,
) -> None:
    """압축 해제 실패(취소, 비밀번호 오류, CRC 손상 등) 시 불완전 파일 및 빈 디렉터리 안전 롤백.
    기존에 있던 파일/폴더(preexisting_top_names)는 보호하여 데이터 손실을 방지합니다.
    """
    try:
        if cancel_fn:
            cancel_fn()
            time.sleep(0.1)

        if not os.path.isdir(output_dir):
            return

        def safe_remove_file(file_path: str):
            if not os.path.isfile(file_path):
                return
            for _ in range(5):
                try:
                    os.remove(file_path)
                    return
                except PermissionError:
                    time.sleep(0.1)
                except Exception:
                    break

        entries: List[dict] = []
        if list_entries_fn:
            try:
                entries = list_entries_fn(archive_path, password=password)
            except Exception:
                entries = []

        if entries:
            for e in entries:
                rel_name = e.get("name", "")
                if not rel_name or not is_safe_archive_member(output_dir, rel_name):
                    continue
                fp = os.path.abspath(os.path.join(output_dir, rel_name))
                if not os.path.isfile(fp):
                    continue
                # 기존부터 존재했고 이번 작업으로 수정되지 않은 파일은 보호
                top_name = rel_name.replace("\\", "/").lstrip("/").split("/")[0]
                if preexisting_top_names is not None and top_name in preexisting_top_names and started_at is not None:
                    try:
                        if os.path.getmtime(fp) < started_at - 0.1:
                            continue
                    except Exception:
                        continue
                safe_remove_file(fp)
        elif preexisting_top_names is not None:
            # 아카이브 목록을 알 수 없는 상태에서는 해제 시작 전 없던 최상위 항목만 안전 정리
            # (preexisting_top_names가 None이면 기존 사용자 파일 보호를 위해 전수 삭제 금지)
            current_top = set(os.listdir(output_dir))
            new_items = current_top - preexisting_top_names
            for item in new_items:
                item_path = os.path.abspath(os.path.join(output_dir, item))
                if os.path.isfile(item_path):
                    safe_remove_file(item_path)
                elif os.path.isdir(item_path):
                    shutil.rmtree(item_path, ignore_errors=True)

        if preexisting_top_names is not None:
            for root, dirs, _ in os.walk(output_dir, topdown=False):
                for d in dirs:
                    dp = os.path.abspath(os.path.join(root, d))
                    rel_d = os.path.relpath(dp, output_dir).replace("\\", "/").split("/")[0]
                    if rel_d in preexisting_top_names:
                        continue
                    try:
                        os.rmdir(dp)
                    except Exception:
                        pass

        if preexisting_top_names is not None and not preexisting_top_names and os.path.isdir(output_dir) and not os.listdir(output_dir):
            try:
                os.rmdir(output_dir)
            except Exception:
                pass
    except Exception:
        pass
