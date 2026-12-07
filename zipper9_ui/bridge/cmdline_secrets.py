"""커맨드라인 비밀(비밀번호) 처리 단일 진실 공급원 모듈.

배경
---
7-Zip(7z.exe)과 unalz는 비밀번호를 표준입력(stdin)이나 환경변수로 받는
경로를 제공하지 않는다. 따라서 비밀번호는 불가피하게 `-p<password>` /
`-pwd <password>` 형태의 커맨드라인 인자로 외부 프로세스에 전달되며,
동일 세션의 다른 프로세스(Win32_Process.CommandLine, /proc/<pid>/cmdline)나
프로세스 생성 감사 로그(Windows Event ID 4688)에서 관찰될 수 있다.

이 모듈은 다음을 제공한다:
1. `p7z_password_arg` / `unalz_password_arg` — 비밀번호 인자 생성 지점을 한 곳으로 집약
2. `mask_command` — 커맨드라인 리스트/문자열에서 비밀을 마스킹 (로그/오류 메시지용)
3. `redact_secrets` — 임의 텍스트 내 비밀 문자열을 [REDACTED]로 치환
4. `contains_password_flag` — 정적 검사/테스트용 판별자

주의: 이 모듈은 노출 "위치를 추적 가능하게" 하고 로그 유출을 방지할 뿐,
커맨드라인 자체의 노출을 원천 차단하지는 못한다. 원천 차단은 7z.dll API
직접 호출 또는 py7zr 등 순수 파이썬 구현으로의 전환이 필요하며, 현재는
cp315용 inflate64/pybcj 휠 부재(MSVC 필요)로 보류 상태이다.
자세한 위협 모델은 SECURITY.md 참조.
"""

from __future__ import annotations

import re
from typing import Iterable, List, Optional, Sequence, Union

# 7z: -p{password} 또는 -p- (프롬프트 억제)
_P7Z_RE = re.compile(r"^-p(?P<secret>.*)$", re.DOTALL)
# unalz: -pwd <password> (별도 인자) 또는 -pwd<password> 형태 모두 대응
_UNALZ_RE = re.compile(r"^-pwd(?P<sep>[= ]?)(?P<secret>.*)$", re.DOTALL | re.IGNORECASE)
_REDACT = "[REDACTED]"


def p7z_password_arg(password: Optional[str], *, empty_marker: bool = False) -> str:
    """7z 계열 비밀번호 인자를 생성한다.

    password가 있으면 ``-p<password>`` 를 반환하고,
    없고 empty_marker=True이면 7z에 "프롬프트 없이 진행"을 지시하는 ``-p-``를 반환한다.
    password가 없고 empty_marker=False이면 ValueError (호출부에서 `if password:` 가드 필수).
    """
    if password:
        return f"-p{password}"
    if empty_marker:
        return "-p-"
    raise ValueError("password가 없으면 empty_marker=True로 호출해야 합니다.")


def unalz_password_args(password: Optional[str]) -> List[str]:
    """unalz 비밀번호 인자 쌍(['-pwd', password])을 반환. 없으면 빈 리스트."""
    if password:
        return ["-pwd", password]
    return []


def mask_command(cmd: Union[Sequence[str], str]) -> Union[List[str], str]:
    """커맨드라인(리스트 또는 문자열)에서 비밀번호 인자를 마스킹한다."""
    if isinstance(cmd, str):
        parts = cmd.split(" ")
        return " ".join(_mask_token(p) for p in parts)
    masked: List[str] = []
    i = 0
    items = list(cmd)
    while i < len(items):
        token = items[i]
        if token == "-pwd" and i + 1 < len(items):
            masked.append("-pwd")
            masked.append(_REDACT)
            i += 2
            continue
        masked.append(_mask_token(token))
        i += 1
    return masked


def _mask_token(token: str) -> str:
    if token == "-p-":  # 7z "프롬프트 억제" 센티널 — 비밀 아님
        return token
    if _P7Z_RE.match(token):
        return "-p" + _REDACT
    m = _UNALZ_RE.match(token)
    if m:
        return f"-pwd{m.group('sep')}{_REDACT}" if m.group("secret") else token
    return token


def redact_secrets(text: str, secrets: Iterable[Optional[str]]) -> str:
    """텍스트 내 실제 비밀번호 문자열을 [REDACTED]로 치환한다."""
    if not text:
        return text
    out = text
    for secret in secrets:
        if secret:
            out = out.replace(secret, _REDACT)
    return out


def contains_password_flag(cmd: Sequence[str]) -> bool:
    """정적 검사/테스트용: 커맨드에 비밀번호 인자가 포함돼 있는지 판별."""
    for i, token in enumerate(cmd):
        if _P7Z_RE.match(token) and token not in ("-p", "-p-"):
            return True
        if token == "-pwd" and i + 1 < len(cmd):
            return True
        if _UNALZ_RE.match(token) and token.lower() != "-pwd":
            m = _UNALZ_RE.match(token)
            if m and m.group("secret"):
                return True
    return False
