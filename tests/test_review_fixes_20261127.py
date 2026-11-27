"""2026-11-27 코드 리뷰 개선 사항(#1~#15) 회귀 테스트 모음."""

import gzip
import inspect
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zipfile

from zipper9_ui import app as app_mod
from zipper9_ui.bridge import archive_utils
from zipper9_ui.bridge import context_menu
from zipper9_ui.bridge import instant_ops
from zipper9_ui.bridge import settings as settings_mod
from zipper9_ui.bridge.archive_lister import list_archive_entries
from zipper9_ui.bridge.worker import CompressionWorker, find_lz4_binary


class TestReviewFixes20261127(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="zipper9_rev27_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_instant_extract_cancel_preserves_preexisting_files(self):
        """#1: run_instant_extract 취소 시 기존 폴더 내 사용자 파일이 보존되는지 검증"""
        archive_path = os.path.join(self.temp_dir, "single.zip")
        with zipfile.ZipFile(archive_path, "w") as zf:
            zf.writestr("single_root/payload.txt", b"hello")

        keep_file = os.path.join(self.temp_dir, "important_keep.txt")
        with open(keep_file, "w", encoding="utf-8") as f:
            f.write("must survive cancel")

        captured = {}

        class FakeDialog:
            def __init__(self, **kwargs):
                captured["worker_task_fn"] = kwargs["worker_task_fn"]
                captured["cleanup"] = kwargs.get("on_cancel_cleanup")
                self.result_status = "CANCEL"
                self.error_message = ""

            def mainloop(self):
                # extract_sync 내부 롤백 실행 시에도 기존 폴더 파일이 보존되는지 검증
                w = CompressionWorker()
                with patch.object(w, "_extract_via_7z", side_effect=RuntimeError("Operation cancelled")):
                    try:
                        captured["worker_task_fn"](w, lambda _info: None)
                    except RuntimeError:
                        pass
                if captured["cleanup"] is not None:
                    captured["cleanup"]()

        with patch("zipper9_ui.bridge.instant_ops.InstantProgressDialog", FakeDialog), patch(
            "zipper9_ui.bridge.instant_ops.show_native_notification"
        ):
            res = instant_ops.run_instant_extract(archive_path)

        self.assertEqual(res, "CANCEL")
        self.assertTrue(os.path.isfile(keep_file), "즉시 해제 취소 후 기존 사용자 파일이 남아 있어야 합니다.")

    def test_02_archive_utils_zip_slip_boundaries(self):
        """#2: archive_utils 경계 검증 및 충돌 파일 필터링 검증"""
        self.assertTrue(archive_utils.is_safe_archive_member(self.temp_dir, "folder/a.txt"))
        self.assertFalse(archive_utils.is_safe_archive_member(self.temp_dir, "../escape.txt"))
        self.assertFalse(archive_utils.is_safe_archive_member(self.temp_dir, "/etc/passwd"))
        self.assertFalse(archive_utils.is_safe_archive_member(self.temp_dir, r"C:\Windows\win.ini"))

        with self.assertRaises(ValueError):
            archive_utils.validate_archive_entries_safe(
                [{"name": "../../evil.txt", "is_dir": False}],
                self.temp_dir,
            )

        outside_file = os.path.join(os.path.dirname(self.temp_dir), "outside_canary.txt")
        conflicts = archive_utils.get_conflicting_extracted_files(
            [{"name": "../outside_canary.txt", "is_dir": False}],
            self.temp_dir,
        )
        self.assertNotIn(outside_file, conflicts)

    def test_03_worker_rejects_unsupported_password_and_split(self):
        """#3: 지원되지 않는 포맷에 암호/분할 옵션 전달 시 ValueError 발생 검증"""
        src = os.path.join(self.temp_dir, "data.txt")
        with open(src, "w", encoding="utf-8") as f:
            f.write("sample")

        worker = CompressionWorker()
        for fmt in ("tar", "tar.gz", "tar.xz", "tar.bz2", "tar.lz4", "iso"):
            with self.subTest(fmt=fmt):
                with self.assertRaises(ValueError):
                    worker.compress_sync(
                        [src],
                        os.path.join(self.temp_dir, f"out.{fmt}"),
                        format_type=fmt,
                        password="secret",
                    )

        for fmt in ("tar.lz4", "iso"):
            with self.subTest(split_fmt=fmt):
                with self.assertRaises(ValueError):
                    worker.compress_sync(
                        [src],
                        os.path.join(self.temp_dir, f"split.{fmt}"),
                        format_type=fmt,
                        split_size="10m",
                    )

    def test_04_cli_folder_argument_uses_selected_sources(self):
        """#4: CLI 인자로 일반 폴더 전달 시 selected_sources에 정상 추가되고 crash가 없는지 검증"""
        folder_arg = os.path.join(self.temp_dir, "drop_folder")
        os.makedirs(folder_arg, exist_ok=True)
        seen = {}

        def fake_mainloop(self_app):
            seen["sources"] = list(self_app.selected_sources)
            self_app.destroy()

        with patch.object(sys, "argv", ["main.py", folder_arg]), patch.object(
            app_mod.Zipper9App, "mainloop", fake_mainloop
        ):
            app_mod.main()

        self.assertEqual(seen.get("sources"), [os.path.abspath(folder_arg)])

    def test_05_non_win32_settings_path_uses_xdg(self):
        """#5: Linux/macOS에서 설정 파일 경로가 XDG/홈 디렉터리 규격을 따르는지 검증"""
        fake_xdg = os.path.join(self.temp_dir, "xdg_cfg")
        with patch.object(sys, "platform", "linux"), patch.dict(
            os.environ, {"XDG_CONFIG_HOME": fake_xdg}, clear=False
        ):
            cfg_path = settings_mod.get_settings_file_path()
        self.assertTrue(cfg_path.startswith(os.path.join(fake_xdg, "zipper9")))
        self.assertTrue(cfg_path.endswith("settings.json"))

    def test_07_tar_lz4_streaming_listing(self):
        """#7: .tar.lz4 목록 조회가 임시 디스크 추출 없이 파이프 스트리밍으로 동작하는지 검증"""
        if not find_lz4_binary():
            self.skipTest("lz4 바이너리 미설치")

        src = os.path.join(self.temp_dir, "stream_hello.txt")
        with open(src, "w", encoding="utf-8") as f:
            f.write("streaming tar.lz4 content")

        out_lz4 = os.path.join(self.temp_dir, "stream_test.tar.lz4")
        worker = CompressionWorker()
        worker.compress_sync([src], out_lz4, format_type="tar.lz4")

        entries = list_archive_entries(out_lz4)
        names = [e["name"] for e in entries]
        self.assertIn("stream_hello.txt", names)

    def test_08_busy_ui_lock_and_cancel_toggle(self):
        """#8: 작업 진행 중 실행 버튼 잠금 및 중단 버튼 표출 제어 검증"""
        app = app_mod.Zipper9App()
        try:
            app.withdraw()
            app._set_busy_ui(True)
            self.assertEqual(app.btn_compress_start.cget("state"), "disabled")
            self.assertEqual(app.btn_extract_start.cget("state"), "disabled")
            self.assertTrue(app.btn_cancel_op.winfo_manager())

            # worker.is_busy() == True면 _start_compression / _start_extraction 즉시 반환
            with patch.object(app.worker, "is_busy", return_value=True), patch.object(
                app.worker, "compress_async"
            ) as mock_comp:
                app.selected_sources = [__file__]
                app._start_compression()
                mock_comp.assert_not_called()

            app._set_busy_ui(False)
            self.assertEqual(app.btn_compress_start.cget("state"), "normal")
            self.assertEqual(app.btn_extract_start.cget("state"), "normal")
            self.assertFalse(app.btn_cancel_op.winfo_manager())
        finally:
            app.destroy()

    def test_09_overwrite_compression_does_not_append_old_entries(self):
        """#9: 동일 경로 덮어쓰기 압축 시 이전 아카이브 엔트리가 병합(append)되지 않는지 검증"""
        old_file = os.path.join(self.temp_dir, "old.txt")
        new_file = os.path.join(self.temp_dir, "new.txt")
        with open(old_file, "w", encoding="utf-8") as f:
            f.write("old data")
        with open(new_file, "w", encoding="utf-8") as f:
            f.write("new data")

        worker = CompressionWorker()
        for fmt in ("zip", "7z"):
            target = os.path.join(self.temp_dir, f"overwrite.{fmt}")
            worker.compress_sync([old_file], target, format_type=fmt)
            worker.compress_sync([new_file], target, format_type=fmt)
            names = [e["name"] for e in list_archive_entries(target)]
            self.assertNotIn("old.txt", names, f"{fmt}: 덮어쓰기 후 기존 파일이 남아 있으면 안 됩니다.")
            self.assertIn("new.txt", names)

    def test_10_context_menu_avoids_duplicate_check_and_hardcoded_path(self):
        """#10: register_context_menu가 모던 활성 시 재호출 없이 1회만 확인하고 하드코딩 경로가 없는지 검증"""
        src = inspect.getsource(context_menu.find_modern_msix_path)
        self.assertNotIn(r"D:\mirror", src)

        with patch("zipper9_ui.bridge.context_menu.is_modern_package_registered", return_value=True) as mock_chk, patch(
            "zipper9_ui.bridge.context_menu.register_modern_package"
        ) as mock_reg, patch("zipper9_ui.bridge.context_menu._cleanup_legacy_registry_keys"), patch(
            "zipper9_ui.bridge.context_menu.refresh_shell"
        ):
            ok = context_menu.register_context_menu()
            self.assertTrue(ok)
            self.assertEqual(mock_chk.call_count, 1)
            mock_reg.assert_not_called()

    def test_12_ssot_shared_helpers(self):
        """#12: app.py와 instant_ops.py가 archive_utils의 동일 함수를 공유하는지 검증"""
        for fn_name in (
            "get_archive_folder_name",
            "get_unique_filepath",
            "check_archive_has_single_root_folder",
            "get_conflicting_extracted_files",
        ):
            shared_fn = getattr(archive_utils, fn_name)
            self.assertIs(getattr(app_mod, fn_name), shared_fn)
            self.assertIs(getattr(instant_ops, fn_name), shared_fn)

    def test_13_instant_dialog_icon_uses_assets_zipper9(self):
        """#13: InstantProgressDialog가 tools/icon.ico 대신 assets/zipper9.ico를 참조하는지 검증"""
        src = inspect.getsource(instant_ops.InstantProgressDialog)
        self.assertIn("zipper9.ico", src)
        self.assertNotIn("icon.ico", src)

    def test_14_empty_zip_archive_renders_cleanly(self):
        """#14: 빈 아카이브(entries=[]) 로드 및 언어 전환 시 예외 없이 메트릭이 표출되는지 검증"""
        empty_zip = os.path.join(self.temp_dir, "empty.zip")
        with zipfile.ZipFile(empty_zip, "w"):
            pass

        app = app_mod.Zipper9App()
        try:
            app.withdraw()
            app._on_language_change("한글")
            app._load_archive_for_extract(empty_zip)
            self.assertEqual(app.archive_entries, [])
            self.assertEqual(app.card_files["value"].cget("text"), "0 개")
            app._on_language_change("EN")
            self.assertEqual(app.card_files["value"].cget("text"), "0 items")
        finally:
            app.destroy()

    def test_round2_01_tar_root_dot_entries_extract_safely(self):
        """2차 #1: '.' / './' 루트 자기 참조 엔트리가 포함된 표준 .tar 및 .tar.lz4 정상 해제 검증"""
        tar_path = os.path.join(self.temp_dir, "dot_root.tar")
        with tarfile.open(tar_path, "w") as tf:
            for dname in (".", "./"):
                di = tarfile.TarInfo(dname)
                di.type = tarfile.DIRTYPE
                di.mode = 0o755
                tf.addfile(di)
            payload = b"hello dot root"
            fi = tarfile.TarInfo("./nested/ok.txt")
            fi.size = len(payload)
            tf.addfile(fi, io.BytesIO(payload))

        # archive_utils 직접 검증 (. 및 ./ 허용, output_dir 자체 삭제 검사는 여전히 False)
        archive_utils.validate_archive_entries_safe(
            [{"name": "."}, {"name": "./"}, {"name": "./nested/ok.txt"}],
            self.temp_dir,
        )
        self.assertFalse(archive_utils.is_safe_archive_member(self.temp_dir, "."))

        out_tar_dir = os.path.join(self.temp_dir, "out_tar")
        os.makedirs(out_tar_dir, exist_ok=True)
        worker = CompressionWorker()
        worker.extract_sync(tar_path, out_tar_dir)
        self.assertTrue(os.path.isfile(os.path.join(out_tar_dir, "nested", "ok.txt")))

        lz4_exe = find_lz4_binary()
        if lz4_exe:
            tar_lz4_path = os.path.join(self.temp_dir, "dot_root.tar.lz4")
            subprocess.run([lz4_exe, "-f", tar_path, tar_lz4_path], check=True, capture_output=True)
            out_lz4_dir = os.path.join(self.temp_dir, "out_lz4")
            os.makedirs(out_lz4_dir, exist_ok=True)
            worker.extract_sync(tar_lz4_path, out_lz4_dir)
            self.assertTrue(os.path.isfile(os.path.join(out_lz4_dir, "nested", "ok.txt")))

    def test_round2_02_corrupt_lz4_raises_unsupported(self):
        """2차 #2: 손상된 .lz4 / .tar.lz4 파일이 가짜 1개 파일 목록으로 오판되지 않는지 검증"""
        if not find_lz4_binary():
            self.skipTest("lz4 바이너리 미설치")

        corrupt_single = os.path.join(self.temp_dir, "corrupt.txt.lz4")
        corrupt_tar_lz4 = os.path.join(self.temp_dir, "corrupt.tar.lz4")
        for p in (corrupt_single, corrupt_tar_lz4):
            with open(p, "wb") as f:
                f.write(b"NOT A VALID LZ4 FILE")
            with self.assertRaises(ValueError) as ctx:
                list_archive_entries(p)
            self.assertIn("UNSUPPORTED_ARCHIVE", str(ctx.exception))

        # 유효한 단일(non-tar) .lz4 스트림은 정상 1건 메타 반환
        raw_txt = os.path.join(self.temp_dir, "plain.txt")
        valid_single = os.path.join(self.temp_dir, "plain.txt.lz4")
        with open(raw_txt, "w", encoding="utf-8") as f:
            f.write("valid single lz4 payload")
        subprocess.run([find_lz4_binary(), "-f", raw_txt, valid_single], check=True, capture_output=True)
        entries = list_archive_entries(valid_single)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["name"], "plain.txt")

    def test_round2_03_tar_lz4_single_pass_and_compound_tar_zip_slip(self):
        """2차 #3: .tar.lz4 1회 검증 및 복합 TAR(.tar.gz) Zip-Slip 차단 검증"""
        lz4_exe = find_lz4_binary()
        worker = CompressionWorker()

        if lz4_exe:
            src = os.path.join(self.temp_dir, "onepass.txt")
            with open(src, "w", encoding="utf-8") as f:
                f.write("single pass payload")
            out_lz4 = os.path.join(self.temp_dir, "onepass.tar.lz4")
            worker.compress_sync([src], out_lz4, format_type="tar.lz4")

            out_dir = os.path.join(self.temp_dir, "onepass_out")
            os.makedirs(out_dir, exist_ok=True)
            with patch(
                "zipper9_ui.bridge.worker.list_archive_entries",
                wraps=list_archive_entries,
            ) as spy_list:
                worker.extract_sync(out_lz4, out_dir)
                self.assertEqual(spy_list.call_count, 1)
                self.assertTrue(spy_list.call_args[0][0].endswith(".tar"))

        # 복합 TAR (.tar.gz) 내부 ../outside_tar_victim.txt 사전 차단 검증
        victim = os.path.join(self.temp_dir, "outside_tar_victim.txt")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("untouched")
        evil_tgz = os.path.join(self.temp_dir, "evil.tar.gz")
        with tarfile.open(evil_tgz, "w:gz") as tf:
            payload = b"EVIL"
            ti = tarfile.TarInfo("../outside_tar_victim.txt")
            ti.size = len(payload)
            tf.addfile(ti, io.BytesIO(payload))

        extract_sub = os.path.join(self.temp_dir, "tgz_out")
        os.makedirs(extract_sub, exist_ok=True)
        with self.assertRaises(ValueError) as ctx:
            worker.extract_sync(evil_tgz, extract_sub)
        self.assertIn("UNSAFE_ARCHIVE_PATH", str(ctx.exception))
        with open(victim, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "untouched")

    def test_round2_04_async_archive_inspection_updates_ui(self):
        """2차 #4: 드롭/열기 비동기 목록 조회가 워커 스레드에서 실행되고 UI를 갱신하는지 검증"""
        valid_zip = os.path.join(self.temp_dir, "async_test.zip")
        with zipfile.ZipFile(valid_zip, "w") as zf:
            zf.writestr("folder/inside.txt", b"async ok")

        app = app_mod.Zipper9App()
        try:
            app.withdraw()
            main_tid = threading.get_ident()
            worker_tids = []
            orig_list = list_archive_entries

            def spy_list(path, password=None):
                worker_tids.append(threading.get_ident())
                return orig_list(path, password=password)

            with patch("zipper9_ui.app.list_archive_entries", side_effect=spy_list):
                app._handle_drop_files_safe([valid_zip], async_inspect=True)
                deadline = time.time() + 5.0
                while time.time() < deadline and app.selected_archive_for_extract != valid_zip:
                    app.update()
                    time.sleep(0.02)

            self.assertEqual(app.active_tab, "extract")
            self.assertEqual(app.selected_archive_for_extract, valid_zip)
            self.assertTrue(worker_tids)
            self.assertNotEqual(worker_tids[0], main_tid)
        finally:
            app.destroy()

    def test_round2_05_unsupported_password_or_split_aborts_compress(self):
        """2차 #5: 암호/분할 미지원 포맷 선택 시 안내 후 압축을 진행하지 않고 중단하는지 검증"""
        src = os.path.join(self.temp_dir, "abort_src.txt")
        with open(src, "w", encoding="utf-8") as f:
            f.write("data")

        app = app_mod.Zipper9App()
        try:
            app.withdraw()
            app.selected_sources = [src]
            app.selected_algo = "targz"
            app.entry_password.delete(0, "end")
            app.entry_password.insert(0, "secret123")

            with patch("tkinter.messagebox.showinfo") as mock_info, patch.object(
                app.worker, "compress_async"
            ) as mock_comp:
                app._start_compression()
                mock_info.assert_called_once()
                mock_comp.assert_not_called()
                self.assertEqual(app.entry_password.get(), "")

            app.selected_algo = "lz4"
            app.combo_split.set("10 MB (이메일 첨부)")
            with patch("tkinter.messagebox.showinfo") as mock_info, patch.object(
                app.worker, "compress_async"
            ) as mock_comp:
                app._start_compression()
                mock_info.assert_called_once()
                mock_comp.assert_not_called()
        finally:
            app.destroy()

    def test_round3_01_concurrent_settings_save_and_load(self):
        """3차 #1: 다중 스레드 동시 save_settings/load_settings 호출 시 WinError/파일손실이 없는지 검증"""
        cfg_file = os.path.join(self.temp_dir, "concurrent_settings.json")
        errors = []
        results = []

        def worker_fn(tid: int):
            try:
                for step in range(20):
                    ok = settings_mod.save_settings({"tid": tid, "step": step, "theme": "Dark"})
                    results.append(ok)
                    loaded = settings_mod.load_settings()
                    if "theme" not in loaded:
                        errors.append(f"invalid loaded data: {loaded}")
            except Exception as exc:
                errors.append(str(exc))

        with patch("zipper9_ui.bridge.settings.get_settings_file_path", return_value=cfg_file):
            threads = [threading.Thread(target=worker_fn, args=(i,)) for i in range(8)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 160)
        self.assertTrue(all(results), "동시 설정 저장 중 실패한 호출이 없어야 합니다.")
        leftover_tmps = [fn for fn in os.listdir(self.temp_dir) if fn.endswith(".tmp")]
        self.assertEqual(leftover_tmps, [])

    def test_round3_02_unsupported_option_abort_keeps_status_ready(self):
        """3차 #2: 암호/분할 미지원 포맷 조기 중단 후 상태바가 '압축 중...'으로 남지 않는지 검증"""
        src = os.path.join(self.temp_dir, "status_src.txt")
        with open(src, "w", encoding="utf-8") as f:
            f.write("data")

        app = app_mod.Zipper9App()
        try:
            app.withdraw()
            app._on_language_change("한글")
            ready_text = app.lbl_status.cget("text")
            app.selected_sources = [src]
            app.selected_algo = "targz"
            app.entry_password.delete(0, "end")
            app.entry_password.insert(0, "pw1234")

            with patch("tkinter.messagebox.showinfo"), patch.object(
                app.worker, "compress_async"
            ) as mock_comp:
                app._start_compression()
                mock_comp.assert_not_called()

            self.assertEqual(app.lbl_status.cget("text"), ready_text)
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
