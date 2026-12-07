"""unalz 네이티브 엔진 기반 ALZ / 분할ALZ 압축 해제 모듈."""

import os
import subprocess
import time
from typing import Callable, List, Optional

from zipper9_ui.bridge.binaries import UNALZ_PATH
from zipper9_ui.bridge.cmdline_secrets import unalz_password_args
from zipper9_ui.bridge.i18n import t
from zipper9_ui.bridge.runner import stream_subprocess_lines


def extract_alz_native(
    archive_path: str,
    output_dir: str,
    on_progress: Optional[Callable[[dict], None]],
    start_time: float,
    password: Optional[str] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
    on_process_change: Optional[Callable[[Optional[subprocess.Popen]], None]] = None,
) -> None:
    """unalz 네이티브 엔진을 사용한 ALZ/분할ALZ(.alz, .a00) 초고속 압축 해제."""
    if not UNALZ_PATH:
        raise RuntimeError(t("err_missing_unalz"))

    abs_out_dir = os.path.abspath(output_dir)
    os.makedirs(abs_out_dir, exist_ok=True)

    cmd = [UNALZ_PATH, "-d", abs_out_dir]
    if password:
        cmd.extend(unalz_password_args(password))
    cmd.append(os.path.abspath(archive_path))

    cur_file = t("status_extract_alz")
    last_callback_time = 0.0
    recent_lines: List[str] = []

    def _handle_line(line_str: str) -> None:
        nonlocal cur_file, last_callback_time
        recent_lines.append(line_str)
        if len(recent_lines) > 30:
            recent_lines.pop(0)

        if "unalziiiing :" in line_str:
            try:
                f_part = line_str.split("unalziiiing :")[1].strip()
                cur_file = f_part.split("(")[0].strip() if "(" in f_part else f_part
            except Exception:
                pass

        now = time.time()
        if on_progress and (now - last_callback_time >= 0.04):
            last_callback_time = now
            on_progress({
                "file": cur_file,
                "processed": 50,
                "total": 100,
                "percentage": 50.0,
                "elapsed": now - start_time,
            })

    returncode, rest_out, err_text = stream_subprocess_lines(
        cmd=cmd,
        on_line=_handle_line,
        is_cancelled=is_cancelled,
        on_process_change=on_process_change,
    )

    combined_msg = "\n".join(recent_lines) + "\n" + rest_out + "\n" + err_text
    lower_comb = combined_msg.lower()
    if "invalid password" in lower_comb or "err code(28)" in lower_comb:
        raise PermissionError(f"PASSWORD_REQUIRED: {t('err_pwd_required')}")

    if returncode != 0 or "failed" in lower_comb:
        if "err code(" in lower_comb:
            raise RuntimeError(t("err_alz_failed", detail=combined_msg.strip()))
        if returncode != 0:
            raise RuntimeError(t("err_alz_code", code=returncode))

    if on_progress:
        on_progress({
            "file": t("status_worker_done"),
            "processed": 100,
            "total": 100,
            "percentage": 100.0,
            "elapsed": time.time() - start_time,
        })
