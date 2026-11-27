"""zipper9 설정 저장 및 로드 관리 모듈.

사용자가 변경한 마지막 세팅값(테마, 알고리즘, 분할 압축, 파일명 암호화, 창 크기 등)을
JSON 파일로 영구 저장하여 다음 실행 시 완벽히 복원합니다.
"""

import json
import os
import sys
import tempfile
import threading
from typing import Any, Dict

_SETTINGS_LOCK = threading.Lock()

DEFAULT_SETTINGS: Dict[str, Any] = {
    "theme": "Dark",
    "lang": "EN",
    "selected_algo": "zstd",
    "extra_algo": "Choose other compression algorithms...",
    "split_preset": "No Splitting (Default)",
    "encrypt_filenames": False,
    "settings_expanded": False,
    "window_geometry": "760x580",
    "context_menu": True,
    "last_update_check": 0.0,
    "latest_known_version": "",
}


def get_settings_file_path() -> str:
    """설정 파일 경로 반환 (포터블 우선 -> %APPDATA%\\zipper9 폴백)"""
    # 1. 실행 파일과 같은 위치에 'zipper9_settings.json'이 존재하면 포터블 우선 사용
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)
    else:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    portable_path = os.path.join(base_dir, "zipper9_settings.json")
    if os.path.isfile(portable_path):
        return portable_path

    # 2. OS 표준 사용자 설정 경로 폴백
    if sys.platform == "win32":
        conf_root = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        conf_root = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    conf_dir = os.path.join(conf_root, "zipper9")
    try:
        os.makedirs(conf_dir, exist_ok=True)
        return os.path.join(conf_dir, "settings.json")
    except Exception:
        return portable_path


def load_settings() -> Dict[str, Any]:
    """저장된 설정을 로드합니다. 파일이 없거나 오류 발생 시 기본값을 반환합니다."""
    settings = dict(DEFAULT_SETTINGS)
    with _SETTINGS_LOCK:
        path = get_settings_file_path()
        if not os.path.isfile(path):
            return settings

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    # 구버전의 지나치게 큰 900x700 기본값 마이그레이션
                    if data.get("window_geometry") == "900x700":
                        data["window_geometry"] = "780x560"
                    settings.update(data)
        except Exception as e:
            print(f"[설정 로드 경고] {e}")

    return settings


def save_settings(settings: Dict[str, Any]) -> bool:
    """설정을 JSON 파일로 스레드 안전하게 원자적으로 저장합니다."""
    with _SETTINGS_LOCK:
        path = os.path.abspath(get_settings_file_path())
        target_dir = os.path.dirname(path)
        tmp_path = None
        try:
            os.makedirs(target_dir, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(prefix=".zipper9_settings_", suffix=".tmp", dir=target_dir)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(settings, f, ensure_ascii=False, indent=2)
                f.flush()
            os.replace(tmp_path, path)
            tmp_path = None
            return True
        except Exception as e:
            print(f"[설정 저장 실패] {e}")
            return False
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
