"""2026-11-27 QA 감사 발견 결함(#1~#5) 재현 및 방어용 회귀 테스트 모음."""

import inspect
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from zipper9_ui import app as app_mod
from zipper9_ui.bridge import archive_utils
from zipper9_ui.bridge import instant_ops
from zipper9_ui.bridge.archive_lister import list_archive_entries
from zipper9_ui.bridge.worker import CompressionWorker


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestQaFindings20261127(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="zipper9_qa27_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_cli_compress_instant_forwards_all_selected_targets(self):
        """#1: --compress-instant 다중 선택 인자 전달 시 모든 항목이 run_instant_compress로 전달되어야 함"""
        targets = []
        for idx in range(3):
            p = os.path.join(self.temp_dir, f"multi_{idx}.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write(f"payload {idx}")
            targets.append(p)

        captured = []

        def fake_instant_compress(arg, *extra_args):
            if isinstance(arg, (list, tuple)):
                captured.extend(arg)
            else:
                captured.append(arg)
            for item in extra_args:
                if isinstance(item, (list, tuple)):
                    captured.extend(item)
                else:
                    captured.append(item)
            return True

        with patch.object(
            sys, "argv", ["main.py", "--compress-instant", *targets]
        ), patch.object(
            app_mod, "run_instant_compress", side_effect=fake_instant_compress
        ), patch.object(
            sys, "exit", side_effect=SystemExit
        ):
            with self.assertRaises(SystemExit):
                app_mod.main()

        self.assertEqual(
            [os.path.abspath(p) for p in captured],
            [os.path.abspath(p) for p in targets],
            "탐색기 다중 선택 --compress-instant 호출 시 2번째 이후 파일이 누락되면 안 됩니다.",
        )

    def test_dot_prefixed_tar_entries_not_misclassified_as_single_root(self):
        """#2: './' 접두사가 붙은 TAR 평면/단일폴더 엔트리가 '.' 단일 루트로 오판되지 않아야 함"""
        flat_entries = [
            {"name": "./", "is_dir": True},
            {"name": "./loose1.txt", "is_dir": False},
            {"name": "./loose2.txt", "is_dir": False},
        ]
        self.assertEqual(
            archive_utils.check_archive_has_single_root_folder(flat_entries),
            (False, None),
            "'./loose1.txt' 등 평면 파일들을 단일 루트 '.'로 오판하면 안 됩니다.",
        )

        nested_single_entries = [
            {"name": ".", "is_dir": True},
            {"name": "./myfolder/", "is_dir": True},
            {"name": "./myfolder/inside.txt", "is_dir": False},
        ]
        self.assertEqual(
            archive_utils.check_archive_has_single_root_folder(nested_single_entries),
            (True, "myfolder"),
            "'./myfolder/inside.txt' 구조의 단일 루트명은 '.'가 아니라 'myfolder'여야 합니다.",
        )

        # 실제 tar 파일 목록 파싱 연동 검증
        tar_path = os.path.join(self.temp_dir, "dot_loose.tar")
        with tarfile.open(tar_path, "w") as tf:
            for fname in ("loose1.txt", "loose2.txt"):
                payload = fname.encode("utf-8")
                ti = tarfile.TarInfo(f"./{fname}")
                ti.size = len(payload)
                tf.addfile(ti, io.BytesIO(payload))

        listed = list_archive_entries(tar_path)
        self.assertEqual(
            archive_utils.check_archive_has_single_root_folder(listed),
            (False, None),
        )

    def test_instant_extract_cancel_does_not_double_cleanup(self):
        """#3: 즉시 해제 취소 시 extract_sync 롤백과 on_cancel_cleanup이 중복/경합 호출되지 않아야 함"""
        archive_path = os.path.join(self.temp_dir, "cancel_target.zip")
        with zipfile.ZipFile(archive_path, "w") as zf:
            zf.writestr("sample/file.txt", b"hello cancel")

        orig_extract_sync = CompressionWorker.extract_sync

        def simulated_cancelled_extract(worker_self, *args, **kwargs):
            # 실제 extract_sync가 cancel 후 예외 복구에서 _cleanup_corrupted_extractions를 호출하는 경로와 동일하게 검증
            import time

            def fake_7z(*_a, **_kw):
                deadline = time.time() + 2.0
                while not worker_self._cancelled and time.time() < deadline:
                    time.sleep(0.01)
                raise RuntimeError("Operation cancelled by user.")

            with patch.object(worker_self, "_extract_via_7z", side_effect=fake_7z):
                return orig_extract_sync(worker_self, *args, **kwargs)

        orig_init = instant_ops.InstantProgressDialog.__init__

        def auto_cancel_init(dialog_self, *args, **kwargs):
            orig_init(dialog_self, *args, **kwargs)
            dialog_self.withdraw()
            dialog_self.after(30, dialog_self.on_cancel)

        with patch.object(
            CompressionWorker, "extract_sync", simulated_cancelled_extract
        ), patch.object(
            CompressionWorker,
            "_cleanup_corrupted_extractions",
            autospec=True,
        ) as spy_cleanup, patch.object(
            instant_ops.InstantProgressDialog, "__init__", auto_cancel_init
        ), patch(
            "zipper9_ui.bridge.instant_ops.show_native_notification"
        ):
            res = instant_ops.run_instant_extract(archive_path)

        self.assertEqual(res, "CANCEL")
        self.assertEqual(
            spy_cleanup.call_count,
            1,
            f"즉시 해제 취소 시 _cleanup_corrupted_extractions가 1회만 실행되어야 합니다 (실제: {spy_cleanup.call_count}회).",
        )

    @unittest.skipUnless(
        os.path.isfile(os.path.join(PROJECT_ROOT, "crates", "zipper9_shell", "src", "lib.rs")),
        "crates/는 .gitignore 대상이라 공개 CI에는 없음 — 로컬 전용 검증",
    )
    def test_rust_shell_has_no_hardcoded_local_path_and_supports_txz_tbz2(self):
        """#4: Rust 셸 확장에 개발자 로컬 경로 하드코딩이 없고 .txz/.tbz2/.dmg/.pkg/.z01을 지원해야 함"""
        rust_lib = os.path.join(PROJECT_ROOT, "crates", "zipper9_shell", "src", "lib.rs")
        with open(rust_lib, "r", encoding="utf-8") as f:
            src = f.read()

        self.assertNotIn(
            r"D:\mirror",
            src,
            "crates/zipper9_shell/src/lib.rs에 개발자 로컬 하드코딩 경로가 남아 있으면 안 됩니다.",
        )

        m = re.search(r"fn is_archive_file\b.*?^\}", src, flags=re.MULTILINE | re.DOTALL)
        assert m is not None, "is_archive_file 함수를 찾을 수 없습니다."
        fn_body = m.group(0)
        for ext in (".txz", ".tbz2", ".dmg", ".pkg", ".z01"):
            with self.subTest(ext=ext):
                self.assertIn(
                    f'"{ext}"',
                    fn_body,
                    f"Rust is_archive_file()에 확장자 {ext} 지원이 누락되어 있습니다.",
                )

    def test_app_background_toggles_use_safe_after_instead_of_raw_after(self):
        """#5: _toggle_context_menu / _toggle_archive_icon 워커 스레드는 self.after 대신 _safe_after를 사용해야 함"""
        for method_name in ("_toggle_context_menu", "_toggle_archive_icon"):
            with self.subTest(method=method_name):
                src = inspect.getsource(getattr(app_mod.Zipper9App, method_name))
                self.assertNotIn(
                    "self.after(",
                    src,
                    f"{method_name} 백그라운드 스레드에서 self.after() 직접 호출 대신 self._safe_after()를 사용해야 합니다.",
                )
                self.assertIn("_safe_after(", src)

    def test_run_instant_compress_packages_all_multiple_targets(self):
        """#1 보강: run_instant_compress 다중 경로 리스트 입력 시 모든 파일이 하나의 .zip에 포함되는지 검증"""
        files = []
        for idx in range(3):
            p = os.path.join(self.temp_dir, f"batch_{idx}.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write(f"batch item {idx}")
            files.append(p)

        with patch("zipper9_ui.bridge.instant_ops.show_native_notification"), patch(
            "zipper9_ui.bridge.instant_ops.load_settings", return_value={"lang": "EN"}
        ):
            ok = instant_ops.run_instant_compress(files)

        self.assertTrue(ok)
        expected_zip = os.path.join(self.temp_dir, "batch_0_and_2_more.zip")
        self.assertTrue(os.path.isfile(expected_zip))
        names = [e["name"] for e in list_archive_entries(expected_zip)]
        self.assertEqual(sorted(names), ["batch_0.txt", "batch_1.txt", "batch_2.txt"])

    def test_single_non_tar_lz4_extraction(self):
        """#6: 단일(비-TAR) .lz4 파일 해제 시 원본 파일명으로 정상 추출되는지 검증"""
        from zipper9_ui.bridge.worker import find_lz4_binary

        lz4_exe = find_lz4_binary()
        if not lz4_exe:
            self.skipTest("lz4 바이너리 미설치")

        raw_src = os.path.join(self.temp_dir, "hello_single.txt")
        lz4_file = os.path.join(self.temp_dir, "hello_single.txt.lz4")
        with open(raw_src, "w", encoding="utf-8") as f:
            f.write("single non-tar lz4 data")
        subprocess.run([lz4_exe, "-f", raw_src, lz4_file], check=True, capture_output=True)

        out_dir = os.path.join(self.temp_dir, "single_lz4_out")
        os.makedirs(out_dir, exist_ok=True)
        CompressionWorker().extract_sync(lz4_file, out_dir)
        extracted = os.path.join(out_dir, "hello_single.txt")
        self.assertTrue(os.path.isfile(extracted))
        with open(extracted, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "single non-tar lz4 data")


if __name__ == "__main__":
    unittest.main(verbosity=2)
