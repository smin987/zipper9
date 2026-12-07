# Security Notes — zipper9

## 비밀번호 커맨드라인 노출 (CWE-214) — 현황 및 근거

7-Zip(`7z.exe`)과 `unalz`는 비밀번호를 **stdin/환경변수로 받는 경로를 제공하지 않는다.**
따라서 비밀번호는 불가피하게 `-p<password>` / `-pwd <password>` 형태의 커맨드라인 인자로
전달되며, 동일 세션의 다른 프로세스(Win32_Process.CommandLine, /proc/\<pid\>/cmdline)나
프로세스 생성 감사 로그(Windows Event ID 4688)에서 관찰될 수 있다.

현재 완화 조치:

1. **단일 집중 관리** — 비밀번호 인자 생성·마스킹은 `zipper9_ui/bridge/cmdline_secrets.py`만
   거친다. `tests/test_cmdline_secrets.py`가 소스 전역의 raw `f"-p{...}"` 재유입을 정적으로 차단한다.
2. **로그 비노출** — 애플리케이션은 커맨드라인 전체를 로그에 기록하지 않으며,
   오류 메시지에는 7z의 stderr(비밀번호 미포함)만 포함된다. 임의 텍스트 마스킹이 필요하면
   `cmdline_secrets.mask_command()` / `redact_secrets()`를 사용한다.
3. **무프롬프트 강제** — 비밀번호가 없는 경로에도 `-p-`를 명시해 암호화 아카이브 열람 시
   stdin 대기로 hang 되는 것을 방지한다.

근본적 제거가 불가능한 이유 (2026-12-06 기준):

- py7zr(순수 파이썬 7z 구현) 전환을 검토했으나, 런타임(Python 3.15)용 `inflate64`/`pybcj`
  바이너리 휠이 없어 MSVC Build Tools 없이 설치 불가.
- 7z.dll(C++ COM 인터페이스)을 ctypes로 직접 호출하는 방식은 구현·검증 비용이 크고
  제품 안정성 리스크가 커서 보류.
- 대안 도입 시에는 반드시 본 문서와 `SECURITY_AUDIT` 기록을 갱신할 것.

잔여 리스크 수용 범위: **단일 사용자 Windows 데스크톱**. 다중 사용자/공유 PC 또는
프로세스 생성 감사(4688)가 활성화된 엔터프라이즈 환경에서는 비밀번호가 감사 로그에
남을 수 있으므로, 해당 환경에서는 민감 아카이브를 피하거나 OS 수준 통제를 적용할 것.

## 아카이브 해제 샌드박스 (2026-12-07)

비밀번호 암호화(헤더 암호) 아카이브는 해제 전에 엔트리 목록을 검증할 수 없다.
이에 따라 **사전 검증이 불가능한 경로(ALZ 포함)는 출력 폴더 내 임시 샌드박스(`.zipper9_extract_*`)에 먼저 해제하고, 모든 항목(심볼릭 링크 포함)이 샌드박스 내부에 머무는지 검증한 뒤에만 출력 폴더로 이동**한다(`worker.py::_extract_sandboxed` / `_verify_tree_within` / `_merge_sandbox_into`). 검증 실패 또는 해제 실패 시 샌드박스는 삭제된다.

## 바이너리 출처 (Provenance)

`tools/modern_shell/tiny.exe`·`zipper9_shell.dll`의 SHA-256 및 서명 상태는 `tools/modern_shell/PROVENANCE.md` 참조. 서드파티 도구(7z, zstd, lz4, unalz)는 미서명이므로 릴리스 전 해시 대조 필요.

## 대칭키 암호화와 양자 위협

본 제품의 암호화는 7z AES-256(대칭키)이며, NIST ML-KEM 등 격자 기반 PQC는 구현되어 있지 않다.
AES-256은 Grover 알고리즘으로도 128bit 안전성을 유지하므로 현행 유지가 타당하다.
`_private/` 내 ML-KEM/Kyber 관련 다이어그램·계획 문서는 **미구현 설계안**이며 코드와 일치하지 않는다.
PQC 도입을 검토할 경우 ML-KEM 단독이 아닌 X25519+ML-KEM 하이브리드를 고려해야 하며,
비밀번호 기반 암호화의 실효 강도는 KEM이 아니라 KDF(7z의 SHA-256 기반 KDF)와 비밀번호 강도에 좌우됨에 유의.

## 기타

- `unalz`(ALZ 전용, 2009년 최종 릴리스)는 읽기 전용으로만 사용. ALZ 암호화는 레거시이며 강도를 보증할 수 없다.
- Python zipfile 폴백 무결성 검사는 AES-ZIP을 검증할 수 없다(7z 부재 환경에서만 해당).
- 7z 헤더 암호화(파일명 은닉)는 사용자가 명시적으로 활성화한 경우에만 적용된다(`-mhe=on`).
