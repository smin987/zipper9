# 바이너리 출처 및 검증 기록 — tools/modern_shell

최초 기록: 2026-12-07 (SECURITY_AUDIT_2026-12-07, L1 조치)

## 포함 바이너리 및 해시 (SHA-256)

| 파일 | SHA-256 | Authenticode | 출처 |
|---|---|---|---|
| `tiny.exe` | `fec4d497d75bde02a0df4e0921606e2c167d8d3fcb57f0f715045aead0584745` | Valid (CN=zipper9) | 자체 빌드 — MSIX 셸 확장 호스트 실행 파일. `AppxManifest.xml`의 `Application Executable="tiny.exe"`. 서명: `tools/build_msix.ps1`(SHA256, 인증서 PFX는 리포지터리에 미포함, 환경변수 `ZIPPER9_PFX_PASS` 사용) |
| `zipper9_shell.dll` | `4a4c6d42b4bd14ab35f3bb75bcf54779f5167c5cdf3e6e53d26d5ebc5f3e003c` | Valid (CN=zipper9) | 자체 빌드 — `crates/zipper9_shell` (Rust cdylib, Windows 11 모던 컨텍스트 메뉴 COM 셸 확장) |
| `zipper9_shell.msix` | (릴리스 산출물, 빌드 시 생성) | Valid (CN=zipper9) | `tools/build_msix.ps1` 산출물 (repo 루트 `tools/`에 존재, gitignore 대상 여부는 별도 확인) |

## 알려진 제약

- `tiny.exe`는 이 저장소에 빌드 스크립트/소스가 없다. 빌드 재현이 필요하면 `build_msix.ps1` 및 관련 소스 확보 필요. 릴리스 전 아래 절차로 무결성 재확인할 것:
  1. `Get-AuthenticodeSignature` → `Valid` + `CN=zipper9` 확인
  2. `sha256sum` 해시 대조 (위 표)
- 서드파티 도구(`tools/7z/7z.exe`, `tools/zstd/zstd.exe`, `tools/lz4/lz4.exe`, `tools/unalz/unalz.exe`)는 **미서명**. 배포 시 공식 배포처 해시와 정기 대조 필요.

## 기록 절차 (갱신 시)

```powershell
Get-FileHash -Algorithm SHA256 tools\modern_shell\tiny.exe, tools\modern_shell\zipper9_shell.dll
Get-AuthenticodeSignature tools\modern_shell\tiny.exe, tools\modern_shell\zipper9_shell.dll
```
