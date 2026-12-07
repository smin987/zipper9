# ⚡ zipper9 Release Notes / 릴리즈 노트

[English (영어)](#english) | [한국어 (Korean)](#korean)

---

## 🚧 zipper9 v1.0.2 (Unreleased / 미출시 — 2026-12-07 작업 중)
> ⚠️ **이 항목은 아직 릴리스되지 않았습니다.** 바이너리/인스톨러는 v1.0.1이 최신이며, 아래 변경 사항은 다음 릴리스(v1.0.2)에 포함될 예정입니다. 버전 번호·스크린샷은 릴리스 확정 후 갱신 예정입니다.

### English (Unreleased)

**New**
- **ZIP Zstandard (ZIP method 93) support** — `zipfile.ZIP_ZSTANDARD` (PEP 784, Python 3.14+). Zstandard compression for `.zip` archives (level 3, multi-threaded via `nb_workers`). 7-Zip cannot create zstd-ZIPs, so creation is handled by the stdlib; extraction is fully supported by 7-Zip ≥ 26.x. Default ZIP method from v1.0.2.
- **`.tar.zst` creation** — TAR pipeline + `zstd -3 -T0` (multi-threaded). `.tar.zst` listing/extraction/integrity (`zstd -t`) supported.
- **Multi-threaded `.tar.lz4`** (`-T0`, lz4 CLI default behavior made explicit).

**Security**
- **Sandboxed extraction for pre-validation-impossible archives** (password/ALZ): decrypt/extract into a temp sandbox → verify all entries (incl. symlinks) stay inside → merge into target. Mitigates Zip-Slip on header-encrypted archives.
- **ZIP + non-ASCII password guard** — 7-Zip cannot process non-ASCII (e.g., Korean) passwords for `-tzip` (rc=2). zipper9 now blocks ZIP+non-ASCII passwords up front with a clear message; use `.7z` instead.
- AES-256 fallback for ZIP when Zstandard+password is requested (stdlib cannot encrypt).
- Centralized `-p` password handling with masking (`cmdline_secrets.py`) + regression tests.
- Integrity check no longer silently passes on missing `zstd` binary (now errors).

**Fixed**
- `split_size` with `zip_method=zstd` silently ignored → falls back to 7z path.
- Cancel during `.tar.zst` no longer leaves partial files; partial outputs cleaned on failure.
- Progress callbacks throttled; empty directories preserved in zstd ZIPs; drive-letter / duplicate arcname collisions handled in `_collect_archive_entries()`.

**Build / Docs**
- Python **3.14+** required for source builds (binary ships 3.15). CI/release workflows pinned to 3.15.
- README (EN/KO): `.tar.zst` two-step extraction note, Python 3.14+ requirement, ZIP Zstandard naming correction.
- Tests: 108 passing.

### 한국어 (미출시)

**신규**
- **ZIP Zstandard 지원** (ZIP method 93) — `zipfile.ZIP_ZSTANDARD`(Python 3.14+) 사용. `.zip`에 Zstandard(레벨 3, 멀티스레드 `nb_workers`) 적용. 7-Zip은 zstd ZIP을 생성할 수 없어 생성은 표준 라이브러리, 해제는 7z(≥26.x)로 처리. v1.0.2부터 기본 ZIP 방식.
- **`.tar.zst` 생성 지원** — TAR 생성 + `zstd -3 -T0`(멀티스레드). `.tar.zst` 목록/해제/무결성(`zstd -t`) 지원.
- **`.tar.lz4` 멀티스레드 명시** (`-T0`).

**보안**
- **헤더 암호화 아카이브용 샌드박스 해제** (ALZ 포함): 임시 샌드박스에 먼저 해제 → 전체 경로(심볼릭 링크 포함)가 샌드박스 내에 머무는지 검증 → 통과 시에만 출력 폴더로 이동 (Zip-Slip 방어).
- **ZIP + 비ASCII(한글 등) 비밀번호 사전 차단** — 7-Zip의 `-tzip` 제약(Korean password rc=2). `.7z` 사용 안내.
- Zstandard ZIP + 비밀번호 요청 시 AES-256(Deflate) 폴백 (stdlib 미지원).
- 커맨드라인 비밀번호 처리 단일화(`cmdline_secrets.py`) + 마스킹 + 정적 회귀 테스트.
- `zstd` 미설치 시 무결성 검사가 무음 성공하던 동작 → 오류 발생으로 수정.

**수정**
- `zip_method=zstd` + 분할 압축 시 분할 옵션이 무시되던 문제 → 7z 경로로 폴백.
- `.tar.zst` 취소/실패 시 잔여 파일 방치 → 정리 로직 추가.
- 진행률 콜백 스로틀링, zstd ZIP 내 빈 디렉터리 보존, 드라이브 문자/중복 arcname 처리.

**빌드/문서**
- 소스 빌드 **Python 3.14+ 필요** (바이너리는 3.15 동봉). CI/Release 워크플로우 3.15로 통일.
- README(EN/KO): `.tar.zst` 2단계 해제 안내, Python 3.14+ 요구사항 명시, ZIP/Zstandard 표기 정정.
- 테스트 **108건 통과**.

---

<a id="english" name="english"></a>
# ⚡ zipper9 v1.0.1 Release (English) — previous release

Ultra-lightweight, blazing-fast multi-format archiver with modern Fluent UI, full Windows 11 context menu integration, and enterprise-grade format compliance.

---

## 📦 Download Assets & OS Installation Guide

### 1. Download Packages & Assets
| Operating System | Architecture | Package / Asset Name | Description |
| :--- | :--- | :--- | :--- |
| **🪟 Windows 11 / 10** | x86_64 (64-bit) | [`zipper9-windows-x64.exe`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-windows-x64.exe) | Single standalone portable executable (Recommended) |
| **🪟 Windows 11 / 10** | x86_64 (64-bit) | [`zipper9-v1.0.1-windows-x64.zip`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-windows-x64.zip) | Portable ZIP archive with binaries & docs |
| **🍎 macOS** | Universal (Intel & Apple Silicon) | [`zipper9-v1.0.1-macos.dmg`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-macos.dmg) | Apple Disk Image installer (.app bundle) |
| **🐧 Linux (Debian / Ubuntu / Mint)** | x86_64 (amd64) | [`zipper9_1.0.1_amd64.deb`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9_1.0.1_amd64.deb) | Native Debian package installer |
| **🐧 Linux (Raspberry Pi 4/5 / ARM)** | aarch64 (arm64) | [`zipper9_1.0.1_arm64.deb`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9_1.0.1_arm64.deb) | Native Debian package for 64-bit ARM Linux |
| **🐧 Linux (Generic Standalone)** | x86_64 | [`zipper9-v1.0.1-linux-x86_64.tar.gz`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-linux-x86_64.tar.gz) | Standalone portable tarball binary |
| **🐧 Linux (Generic ARM SBCs)** | aarch64 | [`zipper9-v1.0.1-linux-aarch64.tar.gz`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-linux-aarch64.tar.gz) | Standalone portable tarball for ARM64 |

---

### 2. OS-Specific Installation Instructions

#### 🪟 Windows 11 / 10
- **Standalone Portable Execution (No installation required)**:
  1. Download [`zipper9-windows-x64.exe`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-windows-x64.exe).
  2. Move it to your preferred folder (e.g., `C:\Tools\zipper9\` or Desktop) and double-click to launch.
- **Windows Explorer Context Menu Auto-Sync**:
  - Running `zipper9-windows-x64.exe` automatically registers and syncs both Windows 11 Modern and Classic Explorer right-click context menus (`Compress with zipper9`, `Extract with zipper9`).
  - To update, simply overwrite the old executable with the new version or run the new executable once.

#### 🍎 macOS (Apple Silicon & Intel)
- **Installing via DMG Package**:
  1. Download [`zipper9-v1.0.1-macos.dmg`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-macos.dmg).
  2. Double-click to open the DMG, then drag `zipper9.app` into your **Applications** folder.
  3. **First-launch Gatekeeper Notice**:
     - If macOS displays an *"unidentified developer"* prompt on first launch, open **Finder** ➔ navigate to **Applications** ➔ right-click `zipper9.app` ➔ select **Open**, and click **Open** in the confirmation dialog.

#### 🐧 Linux (Ubuntu / Debian / Raspberry Pi OS / Generic Linux)
- **Debian / Ubuntu / Mint / Pop!_OS (`.deb` package)**:
  ```bash
  # For x86_64 (Intel/AMD 64-bit)
  sudo apt install ./zipper9_1.0.1_amd64.deb

  # For ARM64 (Raspberry Pi 4/5, Apple Silicon VMs, Cloud ARM)
  sudo apt install ./zipper9_1.0.1_arm64.deb
  ```
- **Generic Linux Standalone Tarball (Run anywhere without root privileges)**:
  ```bash
  # Extract tarball
  tar -xzf zipper9-v1.0.1-linux-x86_64.tar.gz
  cd zipper9
  ./zipper9
  ```

---

## 🚀 Key New Features (v1.0.1)

- **Extensive Expansion of Protected DefaultIcon & File Associations to 36 Formats**:
  - Toggling **[Display Archive File Icon]** now applies zipper9's brand icon across **36 pure archive and package formats** (`CAB`, `WIM`, `LHA`, `LZH`, `ARJ`, `DEB`, `RPM`, `TBZ2`, `TXZ`, `IMG`, `BIN`, `UDF`, `PKG`, etc.).
  - Preserves Windows native virtual disk mounting (`.iso`) and installers/virtual disks (`.msi`, `.vhd`, `.vhdx`, `.vmdk`, `.sfx.exe`).
- **Comprehensive Decompression Support for 46 Archive, Disk Image & Package Formats**:
  - Full support registered in `SUPPORTED_EXTRACT_EXTS` across 46 total extensions including standard archives (`ZIP`, `7Z`, `RAR`), Linux packages (`DEB`, `RPM`, `TAR.GZ`, `TAR.XZ`), and modern streaming formats (`LZ4`, `ZSTD`).
  - *Note: EGG format is permanently excluded due to proprietary commercial redistribution restrictions.*
- **UDF ISO Optical Disk Image Creation & Triple-Standard (ISO 9660, Joliet, UDF) Extraction**:
  - **Creation**: Supports standard **UDF 2.60** preserving large files (>4GB) and Unicode filenames without loss.
  - **Extraction**: Supports ISO 9660, Joliet, and UDF standards directly through 7-Zip native engine without virtual drive mounting.
- **Default Preference Overhaul**:
  - Explorer right-click context menu integration is now enabled (**ON**) by default on fresh installations.
  - Initial interface language standardized to global **English (`EN`)** (one-click toggleable to Korean).
- **Slim Single-Line 3-Metric Decompression Cards**:
  - Re-engineered dashboard cards into a slim, single-line horizontal layout (height reduced from 108px to ~38px), expanding the file preview listbox (`extract_preview`) for comfortable scroll-free inspection.
- **Intelligent Packaging (Batch Compress Regular Files + Existing Archives)**:
  - Dropping regular files and existing archives together packages all items into a unified archive instead of switching to decompression.
- **Accordion Settings Panel with Dynamic Window Resizing (Plan B)**:
  - Collapsible **[▼/▶ Settings]** panel smoothly adjusts window height (820px ➔ 580px) while maintaining full view of active settings via summary badges.
- **Real-Time Context Menu Progress Dialog (`InstantProgressDialog`)**:
  - Lightweight popup showing real-time percentage (%), currently processed filename (`Cascadia Mono`), elapsed time, and safe cancellation with auto-rollback.
- **Official ALZ (`.alz`, `.a00`) Archive Decompression Support**:
  - Powered 100% by the permissive open-source engine (`unalz`, zlib/libpng License), guaranteeing **zero license audit risk for enterprise environments**.
- **Official Linux ARM64 (aarch64) Standalone Binary & Package Support**:
  - Full native support for Raspberry Pi 4/5, Apple Silicon VMs, and AWS Graviton servers.
- **Standardized Windows Standalone Portable Binary Naming (`zipper9-windows-x64.exe`)**.
- **Modern In-App `[ℹ️ About / Licenses]` Dialog**:
  - Fluent dialog with freeware guarantees, ALZ unalz audit safety, and third-party OSS license tables.
- **Smart Version Badge with Non-Blocking 24-Hour GitHub Update Check**.

---

## 🛡️ Fixes & Improvements

- **Zip-Slip, Symlink/Hardlink & Windows Path Security Defense**:
  - Added pre-extraction boundary validation (`archive_utils.py`, `archive_lister.py`) blocking `../`, absolute paths, drive escapes, NTFS ADS (`:`), trailing dots/spaces, Windows reserved device names (`CON`, `NUL`, etc.), external/chained symbolic & hard links, and ALZ table parse failures while safely allowing standard `.` / `./` root entries.
  - Added `os.path.abspath()` normalization and `--` option delimiters to `7z` / `lz4` CLI invocations to safely handle `-`-prefixed filenames.
- **Data-Safe Extraction Rollback & Cancellation Concurrency Fix**:
  - Removed blind fallback directory wipes during failed/cancelled extractions (`preexisting_top_names`) and eliminated duplicate rollback races between `InstantProgressDialog` and `extract_sync`.
- **Multi-Selection Instant Compression, Accurate `./` TAR & Standalone `.lz4` Support**:
  - Extended `--compress-instant` and CLI startup arguments to archive all selected items together, fixed `./`-prefixed TAR root-folder misclassification, and added direct extraction for single non-TAR `.lz4` files.
- **Compound TAR Inner Streaming & `.tar.lz4` Verification**:
  - Streamed inner TAR entries for `.tar.gz`, `.tar.xz`, and `.tar.bz2` archives so preview, single-root detection, and overwrite conflict checks operate on actual archive files; streamed `.tar.lz4` listings via `lz4 -dc` pipe and validated standalone `.lz4` integrity with `lz4 -t`.
- **Rust Windows Shell Extension Hardening (`zipper9_shell.dll`)**:
  - Eliminated a null `IShellItem_Vtbl` dereference crash, disabled `%TEMP%` debug logging in Release builds (`#[cfg(debug_assertions)]`), removed hardcoded developer paths, expanded supported archive extensions (`.txz`, `.tbz2`, `.dmg`, `.pkg`, `.z01`, etc.), and fixed source-mode `ExePath` registry handling.
- **Packaging, Artifact & Supply-Chain Security (`zipper9.spec`, CI/CD)**:
  - Restricted PyInstaller bundles to runtime binaries and signed `.msix` (excluding signing `.pfx`/`.cer`/`.ps1` files), moved PFX passwords to `ZIPPER9_PFX_PASS`, added Linux `--windowed` + `pycdlib` bundling, pinned GitHub Actions to 40-char commit SHAs, and pinned `requirements.txt` versions.
- **Strict Format Option Enforcement & Clean Overwrite Compression**:
  - Prevents accidental plaintext/unsplit compression when unsupported password or split options are set on TAR/LZ4/ISO formats (aborting cleanly before changing status) and removes prior archive/split volumes beforehand to stop `7z a` append merging.
- **Thread-Safe Atomic Settings Persistence**:
  - Serialized `settings.json` I/O with a module lock, `tempfile.mkstemp`, and `os.replace` to eliminate concurrent `[WinError 32]` save failures.
- **Responsive Async Archive Loading, Busy Lock, Cancel Control & Callback Guards**:
  - Moved archive inspection to background threads with a thread-safe UI queue, added execution button locking with a live **Cancel** button, guarded async/dialog callbacks against window destruction, and cleaned up pending `after()` timers on exit.
- **Cross-Platform & CI/Release Hardening**:
  - Added Linux/macOS XDG config paths (`~/.config/zipper9`), OS-native folder opening (`xdg-open`, `open`), eliminated duplicate PowerShell calls in context-menu sync, and expanded CI/security/QA regression test coverage (**84 tests passing**).
- **100% Automatic Rollback & Cleanup of Incomplete Files on Cancellation**.
- **Pre-Validation & Safe UX for Non-Standard / Corrupted Archives (Wii/GameCube ROMs, etc.)**.
- **Full Localization for English (EN) Mode Dashboard & File Previews**.
- **Automatic 0-Byte Phantom File Cleanup on Password / CRC Errors**.
- **Enhanced Archive File List Readability (Cascadia Mono 11pt)**.

---

## 📄 License & Fair-Code Terms

Distributed under the **[zipper9 Fair-Code License Agreement](https://github.com/smin987/zipper9/blob/main/LICENSE)**:
- **Compiled Binaries**: 100% completely FREE forever for personal, educational, non-profit, and **commercial / enterprise use**.
- **Source Code**: Public for study, security auditing, and upstream contributions (CLA applies). Modifying source code for commercial use or developing competing utilities is strictly prohibited.

---

## 💖 Support & Sponsorship

If zipper9 brings value to your daily workflow, please consider sponsoring the developer. Your support directly funds performance optimizations, multi-platform releases, and new features! ☕✨

<div align="center">

[![GitHub Sponsors](https://img.shields.io/badge/GitHub-Sponsors-ea4aaa?style=for-the-badge&logo=github&logoColor=white)](https://github.com/sponsors/smin987) &nbsp; [![Buy Me A Coffee](https://img.shields.io/badge/Buy_Me_A_Coffee-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://www.buymeacoffee.com/smin987) &nbsp; [![Ko-Fi](https://img.shields.io/badge/Ko--fi-F16061?style=for-the-badge&logo=ko-fi&logoColor=white)](https://ko-fi.com/smin987)

</div>

---
---

<a id="korean" name="korean"></a>
# ⚡ zipper9 v1.0.1 릴리즈 (Korean) — 이전 릴리스

모던 Fluent UI, Windows 11 탐색기 우클릭 메뉴 완벽 연동, 기업 환경 100% 무료 보증 라이선스를 탑재한 초경량·초고속 멀티 포맷 아카이버 zipper9입니다.

---

## 📦 다운로드 에셋 및 OS별 설치 안내

### 1. 다운로드 패키지 및 에셋 목록
| 운영체제 | 아키텍처 | 파일명 / 에셋 링크 | 설명 |
| :--- | :--- | :--- | :--- |
| **🪟 Windows 11 / 10** | x86_64 (64비트) | [`zipper9-windows-x64.exe`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-windows-x64.exe) | 단독 포터블 무설치 실행 파일 (권장) |
| **🪟 Windows 11 / 10** | x86_64 (64비트) | [`zipper9-v1.0.1-windows-x64.zip`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-windows-x64.zip) | 실행 파일 및 라이선스 문서 포함 압축본 |
| **🍎 macOS** | Universal (인텔 & 애플 실리콘) | [`zipper9-v1.0.1-macos.dmg`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-macos.dmg) | macOS 전용 DMG 디스크 이미지 패키지 |
| **🐧 Linux (Debian / Ubuntu / Mint)** | x86_64 (amd64) | [`zipper9_1.0.1_amd64.deb`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9_1.0.1_amd64.deb) | 데비안/우분투 계열 설치용 .deb 패키지 |
| **🐧 Linux (라즈베리 파이 4/5 / ARM)** | aarch64 (arm64) | [`zipper9_1.0.1_arm64.deb`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9_1.0.1_arm64.deb) | 64비트 ARM 리눅스 전용 .deb 패키지 |
| **🐧 Linux (범용 무설치 타르볼)** | x86_64 | [`zipper9-v1.0.1-linux-x86_64.tar.gz`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-linux-x86_64.tar.gz) | 설치 없이 바로 실행하는 x86_64 바이너리 |
| **🐧 Linux (범용 ARM SBCs)** | aarch64 | [`zipper9-v1.0.1-linux-aarch64.tar.gz`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-linux-aarch64.tar.gz) | 설치 없이 바로 실행하는 ARM64 바이너리 |

---

### 2. 운영체제별 설치 및 실행 가이드

#### 🪟 Windows 11 / 10
- **단독 포터블 실행 (별도 인스톨러 불필요)**:
  1. [`zipper9-windows-x64.exe`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-windows-x64.exe) 파일을 다운로드합니다.
  2. 원하는 폴더(예: `C:\Tools\zipper9\` 또는 바탕화면)로 이동한 뒤 더블클릭하여 바로 실행합니다.
- **Windows 탐색기 우클릭 메뉴 자동 동기화**:
  - `zipper9-windows-x64.exe`를 최초 1회 실행하면 Windows 11 모던 1단계 메뉴 및 클래식 우클릭 메뉴(`zipper9으로 압축하기`, `zipper9으로 풀기`)가 자동으로 레지스트리에 등록 및 경로 동기화됩니다.
  - 새 버전으로 업데이트할 때는 기존 파일 위치에 그대로 덮어쓰기하거나, 새 위치에서 한 번만 더블클릭해 주시면 됩니다.

#### 🍎 macOS (Apple Silicon & Intel)
- **DMG 패키지 설치 방법**:
  1. [`zipper9-v1.0.1-macos.dmg`](https://github.com/smin987/zipper9/releases/download/v1.0.1/zipper9-v1.0.1-macos.dmg) 파일을 다운로드합니다.
  2. DMG 파일을 더블클릭하여 연 후, `zipper9.app`을 **Applications(응용 프로그램)** 폴더로 드래그합니다.
  3. **최초 실행 시 게이트키퍼(Gatekeeper) 안내**:
     - 최초 실행 시 *"확인되지 않은 개발자가 배포했기 때문에..."* 경고창이 나타날 경우, **Finder** ➔ **응용 프로그램** 폴더에서 `zipper9.app`을 마우스 우클릭 ➔ **열기**를 선택하고 확인 창에서 **열기**를 눌러주시면 이후 정상 실행됩니다.

#### 🐧 Linux (우분투 / 데비안 / 라즈베리 파이 OS / 기타 리눅스)
- **데비안 / 우분투 계열 (`.deb` 패키지)**:
  ```bash
  # x86_64 (인텔/AMD 64비트)
  sudo apt install ./zipper9_1.0.1_amd64.deb

  # ARM64 (라즈베리 파이 4/5, 애플 실리콘 가상머신, 클라우드 ARM 서버)
  sudo apt install ./zipper9_1.0.1_arm64.deb
  ```
- **범용 무설치 타르볼 (루트 권한 없이 바로 실행)**:
  ```bash
  # 압축 해제 및 실행
  tar -xzf zipper9-v1.0.1-linux-x86_64.tar.gz
  cd zipper9
  ./zipper9
  ```

---

## 🚀 주요 신규 기능 (v1.0.1)

- **시스템 보호형 압축 파일 아이콘(DefaultIcon) 및 파일 연결 36종 대폭 확장**:
  - 상단 헤더의 **[압축 아이콘 파일 표시]** 스위치를 켰을 때 전용 아이콘(`archive_icon.ico`)이 적용되는 포맷을 **순수 아카이브 36종으로 대폭 확장**했습니다.
  - Windows 기본 가상 드라이브 마운트 보존을 위해 `.iso`는 안전하게 제외되었으며, 인스톨러/가상디스크(`.msi`, `.vhd`, `.vhdx`, `.vmdk`, `.sfx.exe`) 역시 고유 동작을 보존하도록 원천 분리했습니다.
- **광범위한 아카이브·디스크 이미지·시스템 패키지 압축 해제 46종 확장자 전면 등록 지원**:
  - 표준 압축 포맷(`ZIP`, `7Z`, `RAR`), 리눅스 패키지(`DEB`, `RPM`, `TAR.GZ`, `TAR.XZ`), 최신 초고속 아카이브(`LZ4`, `ZSTD`) 등 총 46종 지원. (*EGG 포맷은 이스트소프트의 상업적 재배포 제한 및 독점 라이선스 문제로 영구 제외*)
- **ISO 광학 디스크 이미지 UDF 압축 생성 및 3대 규격(ISO 9660, Joliet, UDF) 압축 해제 공식 지원**:
  - **생성**: 대용량 파일(4GB 초과) 및 유니코드를 무손실 보존하는 **UDF 2.60** 규격 지원.
  - **해제**: 가상 드라이브 마운트 없이 ISO 내부 파일 목록 즉시 탐색 및 원클릭 추출 지원.
- **기본 환경설정 개편**:
  - 신규 설치 시 탐색기 우클릭 메뉴가 기본적으로 **활성화(ON)** 상태로 등록되어 무마찰 즉시 압축/해제 사용 가능.
  - 초기 기본 언어를 글로벌 표준인 **영어(`EN`)**로 지정 (원클릭으로 한국어 전환 가능).
- **압축 해제 3단 메트릭 카드 슬림화 및 하단 파일 목록 뷰 대폭 확장**:
  - 카드 높이를 108px에서 ~38px로 슬림화하여 하단 파일 목록 프리뷰 공간을 대폭 확장.
- **지능형 아카이브 패키징**:
  - 일반 파일과 압축 파일이 함께 드롭되면 모든 대상을 단일 아카이브로 패키징 압축.
- **설정 아코디언 패널 및 GUI 창 하단 동적 축소/확장(Plan B) 탑재**:
  - `[▼/▶ 설정]` 패널 토글 시 윈도우 높이가 부드럽게 축소(820px ➔ 580px)/확장.
- **우클릭 즉시 압축/해제 실시간 진행창 (`InstantProgressDialog`) 탑재**:
  - 실시간 진행률(%), 처리 중인 파일명, 경과 시간 표시 및 불완전 파일 자동 롤백 지원.
- **ALZ (`.alz`, `.a00`) 아카이브 압축 해제 공식 지원**:
  - 순수 오픈소스 엔진(`unalz`, zlib/libpng 라이선스) 기반으로 작동하여 **기업 환경에서도 라이선스 단속 위험 없이 완전 무료**로 안전하게 사용 가능.
- **Linux ARM64 (aarch64) 정식 빌드 및 패키지 지원** (라즈베리 파이 4/5, 애플 실리콘 VM).
- **Windows 단독 포터블 실행 파일 공식 명칭 표준화 (`zipper9-windows-x64.exe`)**.
- **앱 내 모던 `[ℹ️ 정보 / 라이선스]` 다이얼로그 탑재**.
- **스마트 버전 뱃지 및 24시간 논블로킹 GitHub 업데이트 체크 탑재**.

---

## 🛡️ 안정성 및 품질 개선

- **Zip-Slip, 심볼릭/하드링크 및 Windows 경로 보안 방어**:
  - 공용 경로 검증 모듈(`archive_utils.py`, `archive_lister.py`)을 통해 `../`·절대경로·드라이브 문자, NTFS ADS(`:`), 끝 점/공백, Windows 예약 디바이스명(`CON`, `NUL`, `COM1` 등), 경계 탈출 심볼릭·하드링크 및 링크 체이닝, ALZ 테이블 파싱 실패를 사전 차단합니다. (표준 `.` / `./` 루트 마커는 안전하게 허용)
  - `7z` / `lz4` CLI 호출에 `os.path.abspath()` 정규화 및 `--` 옵션 종결자를 적용해 `-`로 시작하는 파일명의 옵션 오인을 차단합니다.
- **롤백 시 기존 사용자 파일 보호 및 취소 동시성 race 해소**:
  - 해제 취소/오류 시 기존 파일 목록이 불명확한 폴더를 통째로 지우는 fallback을 제거(`preexisting_top_names`)했고, `InstantProgressDialog`와 `extract_sync` 간의 이중 정리 레이스 컨디션을 제거했습니다.
- **다중 선택 즉시 압축, `./` TAR 루트 판별 및 단일 `.lz4` 해제 지원**:
  - 탐색기 다중 선택 `--compress-instant` 및 CLI 다중 인자를 모두 통합 압축하도록 개선하고, `./` 접두사가 포함된 TAR의 루트 폴더 오판을 수정했으며, 단일(비-TAR) `.lz4` 파일 직접 해제를 지원합니다.
- **복합 TAR 내부 목록 스트리밍 조회 및 `.tar.lz4` 검증**:
  - `.tar.gz`, `.tar.xz`, `.tar.bz2` 아카이브를 `7z e -so` + `tarfile` 파이프로 직접 스트리밍해 실제 내부 파일 목록 기준으로 미리보기·단일 루트·덮어쓰기 충돌을 검사하며, `.tar.lz4` 파이프 스트리밍 및 `lz4 -t` 손상 `.lz4` 차단도 적용했습니다.
- **Rust Windows 셸 확장 보안 및 호환성 강화 (`zipper9_shell.dll`)**:
  - `IShellItem_Vtbl` Null 포인터 역참조 크래시 수정, Release 빌드 `%TEMP%\zipper9_shell.log` 로깅 비활성화(`#[cfg(debug_assertions)]`), 개발자 고정 경로 제거, 아카이브 확장자(`.txz`, `.tbz2`, `.dmg`, `.pkg`, `.z01` 등) 보강 및 소스 실행 시 `ExePath` 레지스트리 오등록을 방지했습니다.
- **패키징 아티팩트 및 공급망 보안 강화 (`zipper9.spec`, CI/CD)**:
  - PyInstaller 번들에서 코드 서명 `.pfx`/`.cer` 및 빌드 스크립트를 제외(`TOC Leaks 0건`)하고 `.ps1` 비밀번호를 `ZIPPER9_PFX_PASS` 환경변수로 전환했으며, Linux 빌드 `--windowed`·`pycdlib` 추가, GitHub Actions 40자리 SHA 핀닝 및 `requirements.txt` 버전 고정을 적용했습니다.
- **포맷별 암호/분할 옵션 검증 및 덮어쓰기 병합(append) 방지**:
  - TAR/LZ4/ISO 등 미지원 포맷에 암호·분할 옵션이 지정된 경우 안내창 표시 후 상태바 변경 전에 안전 중단하며, 동일 경로 재압축 시 기존 아카이브 및 분할 볼륨을 사전 삭제해 `7z a` 병합을 방지합니다.
- **스레드 안전 원자적 설정 저장 (`settings.py`)**:
  - 전역 스레드 락(`threading.Lock`), 고유 임시 파일(`tempfile.mkstemp`), `os.replace` 원자적 교체를 적용해 백그라운드 작업과 동시 저장 시 발생하던 `[WinError 32]` 충돌을 해소했습니다.
- **비동기 아카이브 목록 조회, 작업 중 버튼 잠금, 중단 버튼 및 파괴 가드**:
  - 대용량 아카이브 목록 조회를 백그라운드 스레드 + 스레드 안전 UI 큐(`queue.SimpleQueue`)로 분리하고, 작업 중 실행 버튼 잠금과 하단 **⏹ 중단(Cancel)** 버튼, 콜백 창 파괴 가드(`_is_destroyed`) 및 종료 시 `after()` 타이머 정리를 추가했습니다.
- **크로스플랫폼 호환 및 보안·QA 회귀 테스트 확대**:
  - Linux/macOS XDG 설정 경로(`~/.config/zipper9`), OS별 폴더 열기(`xdg-open`, `open`), 컨텍스트 메뉴 중복 PowerShell 호출 제거, Debian/macOS 패키징 보강 및 전 영역 회귀 테스트(**84건 전체 통과**)를 확보했습니다.
- **압축 해제 중단/취소 시 불완전 파일 및 잔여 폴더 100% 자동 롤백 클린업**.
- **비표준/콘솔 롬(Wii/GameCube FST 등) 및 손상된 아카이브 사전 유효성 검증 및 방어 UX 탑재**.
- **영문 모드(EN) 압축 해제 대시보드 및 파일 목록 완전 다국어화**.
- **암호 불일치/CRC 오류 시 0-Byte 유령 파일 자동 롤백 및 청소**.
- **아카이브 파일 목록 가독성 개선 (Cascadia Mono 11pt 최적화)**.

---

## 📄 라이선스 정책 (Fair-Code)

본 소프트웨어는 **[zipper9 Fair-Code License Agreement](https://github.com/smin987/zipper9/blob/main/LICENSE)**에 따라 배포됩니다:
- **컴파일 바이너리**: 개인, 교육기관, 공공기관 및 **일반 기업(상업적 업무 환경) 모두 완전 무료**로 영구 사용하실 수 있습니다.
- **소스코드**: 학습, 연구, 보안 감사 및 공식 기여(CLA 적용) 목적으로 공개되어 있으며, 영리 기업의 소스코드 수정 및 경쟁 제품 출시는 엄격히 금지됩니다.

---

## 💖 후원 안내 (Sponsorship)

zipper9이 유용하셨다면 개발자를 응원해 주세요! 여러분의 소중한 후원은 성능 최적화, 멀티플랫폼 지원 및 새로운 혁신 기능을 지속적으로 개발하는 데 큰 힘이 됩니다. ☕✨

<div align="center">

[![GitHub Sponsors](https://img.shields.io/badge/GitHub-Sponsors-ea4aaa?style=for-the-badge&logo=github&logoColor=white)](https://github.com/sponsors/smin987) &nbsp; [![Buy Me A Coffee](https://img.shields.io/badge/Buy_Me_A_Coffee-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://www.buymeacoffee.com/smin987) &nbsp; [![Ko-Fi](https://img.shields.io/badge/Ko--fi-F16061?style=for-the-badge&logo=ko-fi&logoColor=white)](https://ko-fi.com/smin987)

</div>
