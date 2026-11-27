"""
압축 해제 중단/취소 시 불완전 파일 및 잔여 디렉터리 자동 롤백 클린업 단위 테스트
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from zipper9_ui.bridge.worker import CompressionWorker, list_archive_entries


class TestCancelCleanup(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="zipper9_test_cleanup_")
        self.archive_path = os.path.join(self.test_dir, "sample.zip")
        self.extract_dir = os.path.join(self.test_dir, "extracted")
        os.makedirs(self.extract_dir, exist_ok=True)

        # 1. 테스트용 zip 아카이브 생성 (2개 파일 포함)
        with zipfile.ZipFile(self.archive_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("large_game_data.wbfs", b"WII_GAME_DATA_" * 100000) # 약 1.4MB
            zf.writestr("manual.txt", b"Game manual instructions.")

    def tearDown(self):
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_cleanup_removes_non_zero_incomplete_files(self):
        """압축 해제 도중 중단되어 생성된 0바이트 초과 불완전 대용량 파일이 자동 삭제되는지 검증"""
        worker = CompressionWorker()

        # 해제 디렉터리에 45% 지점 쓰이다 만 상태를 시뮬레이션 (1MB 크기의 불완전 파일 생성)
        target_file = os.path.join(self.extract_dir, "large_game_data.wbfs")
        with open(target_file, "wb") as f:
            f.write(b"INCOMPLETE_CHUNKS_" * 50000) # 0바이트가 아닌 약 900KB

        self.assertTrue(os.path.exists(target_file), "시뮬레이션 파일이 생성되어야 함")
        self.assertGreater(os.path.getsize(target_file), 0, "파일 크기가 0보다 커야 함")

        # 클린업 실행 (신규 생성된 빈 해제 폴더 대상이므로 preexisting_top_names=set() 전달)
        worker._cleanup_corrupted_extractions(
            self.extract_dir,
            self.archive_path,
            preexisting_top_names=set(),
        )

        # 검증: 크기가 0이 아니었음에도 불완전 파일이 완전히 삭제되어야 함!
        self.assertFalse(os.path.exists(target_file), "중단된 불완전 파일은 크기와 무관하게 자동 삭제되어야 합니다!")

        # 검증: 내부가 비워진 extract_dir 폴더 자체도 삭제되어야 함!
        self.assertFalse(os.path.exists(self.extract_dir), "비어있는 해제 폴더도 디스크에 남지 않고 자동 삭제되어야 합니다!")

    def test_cleanup_fallback_when_entries_unknown(self):
        """아카이브 정보를 읽을 수 없는 극단적 상황에서도 신규 생성 output_dir 내 잔여 불완전 파일 정리 검증"""
        worker = CompressionWorker()

        sub_folder = os.path.join(self.extract_dir, "sub")
        os.makedirs(sub_folder, exist_ok=True)
        dummy_file = os.path.join(sub_folder, "corrupted.bin")
        with open(dummy_file, "wb") as f:
            f.write(b"DUMMY_CORRUPTED_BYTES" * 1000)

        # 잘못된 아카이브 경로 전달 (시작 전 빈 폴더였던 상태)
        invalid_archive = os.path.join(self.test_dir, "non_existent.zip")
        worker._cleanup_corrupted_extractions(
            self.extract_dir,
            invalid_archive,
            preexisting_top_names=set(),
        )

        self.assertFalse(os.path.exists(dummy_file), "폴더 내 불완전 파일이 삭제되어야 합니다.")
        self.assertFalse(os.path.exists(self.extract_dir), "잔여 폴더도 자동 삭제되어야 합니다.")

    def test_cleanup_refuses_blind_wipe_when_preexisting_unknown(self):
        """preexisting_top_names가 None일 때 아카이브 목록이 없으면 기존 사용자 파일을 절대 전수 삭제하지 않아야 함 (#1)"""
        worker = CompressionWorker()
        important_doc = os.path.join(self.extract_dir, "important_user_doc.txt")
        with open(important_doc, "w", encoding="utf-8") as f:
            f.write("must never be deleted")

        invalid_archive = os.path.join(self.test_dir, "non_existent.zip")
        worker._cleanup_corrupted_extractions(self.extract_dir, invalid_archive, preexisting_top_names=None)

        self.assertTrue(os.path.isfile(important_doc), "기존 사용자 문서가 blind wipe로 삭제되면 안 됩니다!")

    def test_cleanup_and_extract_block_zip_slip_traversal(self):
        """Zip-Slip 경로 탈출 엔트리가 있는 악성 아카이브는 해제 전 차단되고 롤백도 경계 밖 파일을 건드리지 않음 (#2)"""
        worker = CompressionWorker()
        outside_victim = os.path.join(self.test_dir, "outside_victim.txt")
        with open(outside_victim, "w", encoding="utf-8") as f:
            f.write("safe outside file")

        evil_zip = os.path.join(self.test_dir, "evil_slip.zip")
        with zipfile.ZipFile(evil_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("../outside_victim.txt", b"OVERWRITTEN")

        # 1. 클린업 경계 검증: 경계 밖 파일이 절대 삭제되지 않아야 함
        worker._cleanup_corrupted_extractions(
            self.extract_dir,
            evil_zip,
            preexisting_top_names=set(),
        )
        self.assertTrue(os.path.isfile(outside_victim), "Zip-Slip 엔트리로 경계 밖 파일이 삭제되면 안 됩니다!")

        # 2. 해제 사전 차단 검증: extract_sync가 즉시 ValueError(UNSAFE_ARCHIVE_PATH)로 차단해야 함
        with self.assertRaises(ValueError) as ctx:
            worker.extract_sync(evil_zip, self.extract_dir)
        self.assertIn("UNSAFE_ARCHIVE_PATH", str(ctx.exception))
        with open(outside_victim, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "safe outside file")

    def test_cleanup_preserves_preexisting_files_when_extract_fails(self):
        """기존 파일이 있는 폴더(바탕화면 등)에서 해제 실패 시 기존 파일이 절대 삭제되지 않는지 검증"""
        worker = CompressionWorker()
        existing_file = os.path.join(self.extract_dir, "important_existing.txt")
        existing_sub = os.path.join(self.extract_dir, "existing_folder")
        os.makedirs(existing_sub, exist_ok=True)
        existing_nested = os.path.join(existing_sub, "notes.md")

        with open(existing_file, "w", encoding="utf-8") as f:
            f.write("keep me safe")
        with open(existing_nested, "w", encoding="utf-8") as f:
            f.write("keep nested safe")

        bad_archive = os.path.join(self.test_dir, "corrupted_bad.zip")
        with open(bad_archive, "wb") as f:
            f.write(b"NOT_A_VALID_ARCHIVE_CONTENT")

        with self.assertRaises(Exception):
            worker.extract_sync(bad_archive, self.extract_dir)

        self.assertTrue(os.path.isfile(existing_file), "기존 파일이 롤백 중 삭제되면 안 됩니다!")
        self.assertTrue(os.path.isfile(existing_nested), "기존 하위 폴더 파일이 삭제되면 안 됩니다!")

    def test_cleanup_called_only_once_on_extract_failure(self):
        """7z 해제 실패 시 롤백 클린업이 1회만 호출되는지 검증"""
        worker = CompressionWorker()
        bad_archive = os.path.join(self.test_dir, "corrupted_once.zip")
        with open(bad_archive, "wb") as f:
            f.write(b"BROKEN_ZIP_BYTES")

        with patch.object(worker, "_cleanup_corrupted_extractions", wraps=worker._cleanup_corrupted_extractions) as spy_cleanup:
            with self.assertRaises(Exception):
                worker.extract_sync(bad_archive, self.extract_dir)
            self.assertEqual(spy_cleanup.call_count, 1)


if __name__ == "__main__":
    unittest.main()
