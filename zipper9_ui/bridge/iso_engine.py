"""ISO (UDF 2.60) 디스크 이미지 생성 엔진 모듈."""

import os
import time
from typing import Callable, List, Optional

from zipper9_ui.bridge.i18n import t
from zipper9_ui.bridge.runner import prepare_archive_sources


def compress_iso_udf_native(
    source_paths: List[str],
    output_path: str,
    on_progress: Optional[Callable[[dict], None]],
    start_time: float,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> None:
    try:
        import pycdlib
    except ImportError:
        raise RuntimeError(t("err_missing_pycdlib"))

    abs_output_path = os.path.abspath(output_path)
    out_dir = os.path.dirname(abs_output_path)
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir, exist_ok=True)

    base_dir, target_paths = prepare_archive_sources(source_paths)

    items_to_add = []  # (real_path, rel_udf_path)
    dirs_to_add = []   # rel_udf_dir

    if base_dir:
        for rel in target_paths:
            full = os.path.join(base_dir, rel)
            if os.path.isdir(full):
                dirs_to_add.append(rel)
                for root, dirs, files in os.walk(full):
                    rel_root = os.path.relpath(root, base_dir)
                    for d in dirs:
                        dirs_to_add.append(os.path.join(rel_root, d))
                    for f in files:
                        rf = os.path.join(root, f)
                        items_to_add.append((rf, os.path.join(rel_root, f)))
            elif os.path.isfile(full):
                items_to_add.append((full, rel))
    else:
        for p in target_paths:
            if os.path.isdir(p):
                bname = os.path.basename(p.rstrip(r"\/"))
                dirs_to_add.append(bname)
                for root, dirs, files in os.walk(p):
                    rel_root = os.path.relpath(root, os.path.dirname(p))
                    for d in dirs:
                        dirs_to_add.append(os.path.join(rel_root, d))
                    for f in files:
                        rf = os.path.join(root, f)
                        items_to_add.append((rf, os.path.join(rel_root, f)))
            elif os.path.isfile(p):
                bname = os.path.basename(p)
                items_to_add.append((p, bname))

    seen_dirs = set()
    clean_dirs = []
    for d in dirs_to_add:
        norm_d = d.replace("\\", "/").strip("/")
        if norm_d and norm_d not in seen_dirs:
            parts = norm_d.split("/")
            for i in range(1, len(parts) + 1):
                sub = "/".join(parts[:i])
                if sub not in seen_dirs:
                    seen_dirs.add(sub)
                    clean_dirs.append(sub)

    clean_dirs.sort(key=lambda x: (x.count("/"), x))
    total_files = len(items_to_add)

    if on_progress:
        on_progress({
            "file": t("status_iso_creating"),
            "processed": 0,
            "total": max(1, total_files),
            "percentage": 0.0,
            "elapsed": time.time() - start_time,
        })

    iso = pycdlib.PyCdlib()
    iso.new(udf="2.60")

    try:
        for idx, d in enumerate(clean_dirs, 1):
            if is_cancelled and is_cancelled():
                raise RuntimeError(t("err_cancelled"))
            iso_d = f"/D{idx:07d}"
            udf_d = "/" + d
            iso.add_directory(iso_d, udf_path=udf_d)

        for idx, (real_path, rel_udf) in enumerate(items_to_add, 1):
            if is_cancelled and is_cancelled():
                raise RuntimeError(t("err_cancelled"))

            norm_rel = rel_udf.replace("\\", "/").strip("/")
            udf_p = "/" + norm_rel
            iso_f = f"/F{idx:07d}.DAT;1"

            iso.add_file(real_path, iso_path=iso_f, udf_path=udf_p)

            if on_progress:
                pct = (idx / total_files) * 85.0 if total_files > 0 else 50.0
                on_progress({
                    "file": os.path.basename(real_path),
                    "processed": idx,
                    "total": total_files,
                    "percentage": pct,
                    "elapsed": time.time() - start_time,
                })

        if is_cancelled and is_cancelled():
            raise RuntimeError(t("err_cancelled"))

        if on_progress:
            on_progress({
                "file": t("status_iso_writing"),
                "processed": total_files,
                "total": max(1, total_files),
                "percentage": 90.0,
                "elapsed": time.time() - start_time,
            })

        iso.write(abs_output_path)

        if on_progress:
            on_progress({
                "file": t("status_worker_done"),
                "processed": total_files,
                "total": max(1, total_files),
                "percentage": 100.0,
                "elapsed": time.time() - start_time,
            })

    finally:
        iso.close()
