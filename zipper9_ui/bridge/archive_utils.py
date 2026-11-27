"""공용 아카이브 경로·구조·경계 검증 유틸리티 모듈.

GUI(app.py), 즉시 실행(instant_ops.py), 롤백 정리(runner.py)가 동일한 경로 규칙과
Zip-Slip 방어 경계를 공유하도록 단일 진실 공급원(SSOT)을 제공합니다.
"""

import os
import re
from typing import List, Optional, Tuple


def is_safe_archive_member(output_dir: str, member_name: str) -> bool:
    """아카이브 엔트리 경로가 output_dir 경계 내부에만 머무는지(Zip-Slip 방어) 검증합니다."""
    if not output_dir or not member_name:
        return False

    cleaned = member_name.strip().replace("\\", "/")
    if not cleaned:
        return False

    # 절대 경로 또는 Windows 드라이브 문자 포함 차단
    if cleaned.startswith("/") or (len(cleaned) >= 2 and cleaned[1] == ":"):
        return False
    if os.path.isabs(member_name):
        return False

    parts = [p for p in cleaned.split("/") if p]
    if ".." in parts:
        return False

    abs_out = os.path.abspath(output_dir)
    abs_target = os.path.abspath(os.path.join(abs_out, *parts)) if parts else abs_out
    try:
        common = os.path.commonpath([abs_out, abs_target])
    except ValueError:
        return False
    return common == abs_out and abs_target != abs_out


def validate_archive_entries_safe(entries: list, output_dir: str) -> None:
    """엔트리 목록에 디렉터리 탈출(Zip-Slip)이나 절대경로가 있으면 ValueError를 발생시킵니다."""
    for entry in entries:
        name = entry.get("name", "")
        if not name:
            continue
        # 표준 tar 루트 자기 참조 엔트리('.', './')는 안전한 루트 마커로 허용
        if name.strip().replace("\\", "/") in (".", "./"):
            continue
        if not is_safe_archive_member(output_dir, name):
            raise ValueError(f"UNSAFE_ARCHIVE_PATH: 허용되지 않는 아카이브 경로가 감지되었습니다: {name}")


def get_archive_folder_name(archive_path: str) -> str:
    """압축 파일명에서 분할 확장자 및 복합 확장자를 제거하여 해제 대상 기본 폴더명 반환."""
    base = os.path.basename(archive_path)

    base = re.sub(r"\.(?:7z|zip|tar|rar|gz|xz|bz2|lz4|zst)\.\d{3}$", "", base, flags=re.IGNORECASE)
    base = re.sub(r"\.part\d+\.rar$", "", base, flags=re.IGNORECASE)
    base = re.sub(r"\.vol\d+(?:\+\d+)?\.egg$", "", base, flags=re.IGNORECASE)
    base = re.sub(r"\.\d{3}$", "", base)
    base = re.sub(r"\.[za]\d{2,}$", "", base, flags=re.IGNORECASE)
    base = re.sub(r"\.r\d{2,}$", "", base, flags=re.IGNORECASE)

    lower = base.lower()
    double_exts = (
        ".tar.gz",
        ".tar.xz",
        ".tar.bz2",
        ".tar.lz4",
        ".tar.zst",
        ".tgz",
        ".txz",
        ".tbz2",
    )
    for de in double_exts:
        if lower.endswith(de):
            return base[: -len(de)]
    return os.path.splitext(base)[0]


def get_unique_filepath(target_dir: str, base_name: str, ext: str) -> str:
    """파일명 중복 시 (1), (2) 넘버링을 붙여 고유한 파일 경로 반환."""
    candidate = os.path.join(target_dir, f"{base_name}{ext}")
    if not os.path.exists(candidate):
        return candidate
    idx = 1
    while True:
        candidate = os.path.join(target_dir, f"{base_name} ({idx}){ext}")
        if not os.path.exists(candidate):
            return candidate
        idx += 1


def check_archive_has_single_root_folder(entries: list) -> Tuple[bool, Optional[str]]:
    """아카이브 내부가 '단일 최상위 폴더 1개'에 통으로 묶여있는지 판별."""
    if not entries:
        return False, None

    root_items = set()
    has_root_file = False

    for e in entries:
        name = e.get("name", "").replace("\\", "/").strip("/")
        if not name:
            continue
        parts = [p for p in name.split("/") if p]
        while parts and parts[0] == ".":
            parts.pop(0)
        if not parts or parts[0] in ("__MACOSX", ".DS_Store"):
            continue

        root_name = parts[0]
        root_items.add(root_name)

        if len(parts) == 1 and not e.get("is_dir", False):
            has_root_file = True

    if len(root_items) == 1 and not has_root_file:
        return True, list(root_items)[0]

    return False, None


def get_conflicting_extracted_files(entries: list, output_dir: str) -> List[str]:
    """해제 대상 디렉터리 내 경계가 검증된 기존 충돌 파일 목록 반환."""
    conflicts: List[str] = []
    if not entries or not output_dir:
        return conflicts

    for e in entries:
        if e.get("is_dir", False):
            continue
        name = e.get("name", "").strip()
        if not name or not is_safe_archive_member(output_dir, name):
            continue

        rel_path = name.replace("/", os.sep).replace("\\", os.sep)
        full_path = os.path.join(output_dir, rel_path)
        if os.path.isfile(full_path):
            conflicts.append(full_path)

    return conflicts
