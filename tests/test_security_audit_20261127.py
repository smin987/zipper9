"""2026-11-27 독립 보안 감사 보고서(SECURITY_AUDIT_2026-11-27.md, #1~#9) 회귀 테스트 모음."""

import io
import os
import re
import shutil
import tarfile
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import zipfile

from zipper9_ui.bridge import archive_utils
from zipper9_ui.bridge import context_menu
from zipper9_ui.bridge.archive_lister import list_archive_entries, list_alz_entries
from zipper9_ui.bridge.worker import CompressionWorker, find_lz4_binary


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestSecurityAudit20261127(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="zipper9_sec27_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_packaging_excludes_pfx_and_scripts_uses_env_pass(self):
        """#1: zipper9.spec이 .pfx/.ps1을 번들링하지 않고 빌드 스크립트가 환경변수 암호를 사용하는지 검증"""
        spec_path = os.path.join(PROJECT_ROOT, "zipper9.spec")
        with open(spec_path, "r", encoding="utf-8") as f:
            spec_src = f.read()

        self.assertNotIn("datas.append((tools_dir, 'tools'))", spec_src)
        for sub in ("'7z'", "'lz4'", "'zstd'", "'unalz'"):
            self.assertIn(sub, spec_src)
        self.assertIn("zipper9_shell.msix", spec_src)

        for ps1_rel in ("tools/build_msix.ps1", "tools/create_cert_official.ps1"):
            ps1_path = os.path.join(PROJECT_ROOT, ps1_rel)
            with open(ps1_path, "r", encoding="utf-8") as f:
                ps1_src = f.read()
            self.assertNotIn("zipper9pass", ps1_src)
            self.assertIn("ZIPPER9_PFX_PASS", ps1_src)

    def test_02_ads_reserved_names_and_symlink_hardlink_blocked(self):
        """#2: NTFS ADS(':'), Windows 예약 디바이스명, 끝 점/공백, 심볼릭/하드링크 및 체이닝 차단 검증"""
        unsafe_names = [
            "docs/readme.txt:Zone.Identifier",
            "foo.",
            "nul.txt ",
            "CON",
            "NUL.txt",
            "sub/COM1.log",
            "LPT9",
        ]
        for bad in unsafe_names:
            with self.subTest(bad=bad):
                self.assertFalse(archive_utils.is_safe_archive_member(self.temp_dir, bad))
                with self.assertRaises(ValueError):
                    archive_utils.validate_archive_entries_safe([{"name": bad}], self.temp_dir)

        # 심볼릭 링크 외부 탈출 차단
        with self.assertRaises(ValueError):
            archive_utils.validate_archive_entries_safe(
                [{"name": "sub/sym", "is_link": True, "link_target": "../../outside"}],
                self.temp_dir,
            )

        # 하드링크 외부 탈출 차단
        with self.assertRaises(ValueError):
            archive_utils.validate_archive_entries_safe(
                [{"name": "hl.txt", "is_hardlink": True, "link_target": "../outside.txt"}],
                self.temp_dir,
            )

        # 심볼릭 링크 경유 체이닝 차단
        with self.assertRaises(ValueError):
            archive_utils.validate_archive_entries_safe(
                [
                    {"name": "sub/sym", "is_link": True, "link_target": "other"},
                    {"name": "sub/sym/evil.txt", "is_dir": False},
                ],
                self.temp_dir,
            )

        # 실제 심볼릭 링크 탈출이 담긴 .tar.gz 생성 및 extract_sync 사전 차단 검증
        sym_tgz = os.path.join(self.temp_dir, "sym_escape.tar.gz")
        with tarfile.open(sym_tgz, "w:gz") as tf:
            ti = tarfile.TarInfo("sub/link")
            ti.type = tarfile.SYMTYPE
            ti.linkname = "../../outside_target"
            tf.addfile(ti)

        entries = list_archive_entries(sym_tgz)
        self.assertTrue(any(e.get("is_link") for e in entries))
        out_dir = os.path.join(self.temp_dir, "out_sym")
        os.makedirs(out_dir, exist_ok=True)
        with self.assertRaises(ValueError) as ctx:
            CompressionWorker().extract_sync(sym_tgz, out_dir)
        self.assertIn("UNSAFE_ARCHIVE_PATH", str(ctx.exception))

        # ALZ unalz -l 테이블 파싱 불일치 시 무음 빈 리스트 통과 방지
        fake_stdout = (
            "---- ------------ ------------  ------------------- ------------\n"
            "UNPARSABLE CORRUPT ROW WITHOUT MATCH\n"
            "---- ------------ ------------  ------------------- ------------\n"
        ).encode("utf-8")
        mock_res = MagicMock(returncode=0, stdout=fake_stdout, stderr=b"")
        with patch("zipper9_ui.bridge.archive_lister.UNALZ_PATH", "fake_unalz"), patch(
            "subprocess.run", return_value=mock_res
        ):
            with self.assertRaises(ValueError):
                list_alz_entries(os.path.join(self.temp_dir, "bad.alz"))

    @unittest.skipUnless(
        os.path.isfile(os.path.join(PROJECT_ROOT, "crates", "zipper9_shell", "src", "lib.rs")),
        "crates/는 .gitignore 대상이라 공개 CI에는 없음 — 로컬 전용 검증",
    )
    def test_03_05_rust_shell_null_deref_fixed_and_release_log_guarded(self):
        """#3/#5: Rust 셸 확장에 null vtable Release가 없고 log_debug가 debug_assertions 가드됨을 검증"""
        rust_lib = os.path.join(PROJECT_ROOT, "crates", "zipper9_shell", "src", "lib.rs")
        with open(rust_lib, "r", encoding="utf-8") as f:
            src = f.read()

        m_items = re.search(r"fn get_all_item_paths\b.*?^\}", src, flags=re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m_items)
        # Release 호출은 !item_vtbl.is_null() 블록 내 1회만 존재해야 함
        self.assertEqual(m_items.group(0).count("(*item_vtbl).Release"), 1)
        self.assertIn("#[cfg(debug_assertions)]", src)
        self.assertIn("#[cfg(not(debug_assertions))]", src)

    def test_04_compound_tar_listing_detects_inner_conflicts_and_single_root(self):
        """#4: 복합 .tar.gz 목록 조회가 내부 엔트리를 반환해 충돌 및 단일 루트 판별이 정확히 동작하는지 검증"""
        tgz_path = os.path.join(self.temp_dir, "inner_pkg.tar.gz")
        with tarfile.open(tgz_path, "w:gz") as tf:
            for rel, content in (("app_root/a.txt", b"AAA"), ("app_root/b.txt", b"BBB")):
                fi = tarfile.TarInfo(rel)
                fi.size = len(content)
                tf.addfile(fi, io.BytesIO(content))

        entries = list_archive_entries(tgz_path)
        names = [e["name"] for e in entries]
        self.assertEqual(names, ["app_root/a.txt", "app_root/b.txt"])
        self.assertEqual(archive_utils.check_archive_has_single_root_folder(entries), (True, "app_root"))

        existing_dir = os.path.join(self.temp_dir, "dest")
        os.makedirs(os.path.join(existing_dir, "app_root"), exist_ok=True)
        conflict_file = os.path.join(existing_dir, "app_root", "a.txt")
        with open(conflict_file, "wb") as f:
            f.write(b"old")
        conflicts = archive_utils.get_conflicting_extracted_files(entries, existing_dir)
        self.assertEqual(conflicts, [conflict_file])

    def test_06_release_workflow_linux_includes_windowed_and_pycdlib(self):
        """#6: release.yml Linux 빌드에 --windowed 및 --collect-all="pycdlib"이 포함되었는지 검증"""
        rel_yml = os.path.join(PROJECT_ROOT, ".github", "workflows", "release.yml")
        with open(rel_yml, "r", encoding="utf-8") as f:
            yml = f.read()
        m_linux = re.search(r"Build Standalone Linux Binary.*?main\.py", yml, flags=re.DOTALL)
        self.assertIsNotNone(m_linux)
        block = m_linux.group(0)
        self.assertIn("--windowed", block)
        self.assertIn('--collect-all="pycdlib"', block)

    @unittest.skipUnless(os.name == "nt", "Windows 레지스트리 전용 테스트")
    def test_07_context_menu_source_mode_does_not_write_python_exe_to_exepath(self):
        """#7: dist/zipper9.exe가 없는 소스 실행 시 HKCU\\Software\\zipper9\\ExePath에 python.exe를 기록하지 않는지 검증"""
        with patch("zipper9_ui.bridge.context_menu.get_base_dir", return_value=self.temp_dir), patch(
            "zipper9_ui.bridge.context_menu.is_modern_package_registered", return_value=True
        ), patch("zipper9_ui.bridge.context_menu._cleanup_legacy_registry_keys"), patch(
            "zipper9_ui.bridge.context_menu.refresh_shell"
        ), patch("winreg.SetValueEx") as mock_set, patch("winreg.DeleteValue") as mock_del, patch(
            "winreg.OpenKey"
        ) as mock_open:
            mock_open.return_value.__enter__.return_value = MagicMock()
            ok = context_menu.register_context_menu()
            self.assertTrue(ok)
            mock_set.assert_not_called()
            mock_del.assert_called()

    def test_08_dash_prefixed_archive_filename_handled_safely_with_separator(self):
        """#8: '-'로 시작하는 아카이브 파일명도 CLI 옵션으로 오인되지 않고 정상 목록/무결성/해제되는지 검증"""
        dash_zip = os.path.join(self.temp_dir, "-strange-name.zip")
        with zipfile.ZipFile(dash_zip, "w") as zf:
            zf.writestr("ok.txt", b"dash ok")

        entries = list_archive_entries(dash_zip)
        self.assertEqual([e["name"] for e in entries], ["ok.txt"])

        worker = CompressionWorker()
        self.assertTrue(worker.verify_archive_integrity(dash_zip))
        out_dir = os.path.join(self.temp_dir, "out_dash")
        os.makedirs(out_dir, exist_ok=True)
        worker.extract_sync(dash_zip, out_dir)
        self.assertTrue(os.path.isfile(os.path.join(out_dir, "ok.txt")))

        if find_lz4_binary():
            dash_src = os.path.join(self.temp_dir, "-in.txt")
            with open(dash_src, "w", encoding="utf-8") as f:
                f.write("lz4 dash")
            dash_lz4 = os.path.join(self.temp_dir, "-in.tar.lz4")
            worker.compress_sync([dash_src], dash_lz4, format_type="tar.lz4")
            self.assertTrue(worker.verify_archive_integrity(dash_lz4))

    def test_09_workflows_pinned_by_sha_and_requirements_pinned(self):
        """#9: GitHub Actions 커밋 SHA 40자리 핀닝 및 requirements.txt 버전 고정 검증"""
        for wf_rel in (".github/workflows/ci.yml", ".github/workflows/release.yml"):
            with open(os.path.join(PROJECT_ROOT, wf_rel), "r", encoding="utf-8") as f:
                content = f.read()
            uses_refs = re.findall(r"uses:\s*([^\s#]+)", content)
            self.assertTrue(uses_refs)
            for ref in uses_refs:
                self.assertRegex(ref, r"^[^@]+@[0-9a-f]{40}$", f"{wf_rel} 내 미고정 action: {ref}")

        with open(os.path.join(PROJECT_ROOT, "requirements.txt"), "r", encoding="utf-8") as f:
            reqs = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
        self.assertTrue(reqs)
        for req in reqs:
            self.assertIn("==", req, f"버전이 고정되지 않은 의존성: {req}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
