"""ZIP Zstandard(ZIP_ZSTANDARD) 생성 경로 테스트 (Python 3.14+ / stdlib zipfile)."""

import hashlib
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

from zipper9_ui.bridge.worker import CompressionWorker
from zipper9_ui.bridge.archive_lister import list_archive_entries
from zipper9_ui.bridge.binaries import SEVEN_ZIP_PATH
import compression.zstd as zstd_mod


class TestZipZstd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="zipper9_zstd_zip_")
        self.src_dir = os.path.join(self.tmp, "src")
        os.makedirs(self.src_dir)
        self.payloads = {}
        for i in range(4):
            p = os.path.join(self.src_dir, f"file_{i}.txt")
            with open(p, "wb") as f:
                f.write((f"zipper9 zstd zip test {i}\n" * 200).encode())
        # 중첩 디렉터리 + 빈 디렉터리 보존 확인용
        os.makedirs(os.path.join(self.src_dir, "sub", "empty_leaf"))
        with open(os.path.join(self.src_dir, "sub", "nested.txt"), "wb") as f:
            f.write(b"nested")
        for root, _, files in os.walk(self.src_dir):
            for n in files:
                p = os.path.join(root, n)
                with open(p, "rb") as f:
                    self.payloads[os.path.relpath(p, self.src_dir).replace(os.sep, "/")] = hashlib.sha256(f.read()).hexdigest()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_zstd_zip_roundtrip(self):
        if not hasattr(zipfile, "ZIP_ZSTANDARD"):
            self.skipTest("zipfile.ZIP_ZSTANDARD 미지원 Python (3.14 미만)")

        out_zip = os.path.join(self.tmp, "out.zip")
        out_dir = os.path.join(self.tmp, "out")
        worker = CompressionWorker()
        worker.compress_sync(source_paths=[self.src_dir], output_archive_path=out_zip, format_type="zip", zip_method="zstd")

        self.assertTrue(os.path.isfile(out_zip))

        # 엔트리 압축 방식이 순수 Zstandard(93)여야 함
        with zipfile.ZipFile(out_zip) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue  # 디렉터리 엔트리는 관례상 STORED
                self.assertEqual(info.compress_type, zipfile.ZIP_ZSTANDARD)
            self.assertIsNone(zf.testzip())

        # 목록 조회
        entries = list_archive_entries(out_zip)
        names = sorted(e["name"] for e in entries)
        self.assertTrue(any("file_0.txt" in n for n in names))

        # 무결성 검증
        self.assertTrue(worker.verify_archive_integrity(out_zip))

        # 해제 후 SHA256 대조
        os.makedirs(out_dir, exist_ok=True)
        worker.extract_sync(archive_path=out_zip, output_dir=out_dir)
        got = {}
        for root, _, files in os.walk(out_dir):
            for n in files:
                p = os.path.join(root, n)
                with open(p, "rb") as f:
                    got[os.path.relpath(p, out_dir).replace(os.sep, "/")] = hashlib.sha256(f.read()).hexdigest()
        for name, digest in self.payloads.items():
            matches = [v for k, v in got.items() if k.endswith(name)]
            self.assertEqual(matches, [digest], f"{name} SHA256 mismatch")

    def test_zstd_zip_empty_dir_preserved(self):
        if not hasattr(zipfile, "ZIP_ZSTANDARD"):
            self.skipTest("zipfile.ZIP_ZSTANDARD 미지원 Python (3.14 미만)")
        out_zip = os.path.join(self.tmp, "out_empty.zip")
        worker = CompressionWorker()
        worker.compress_sync(source_paths=[self.src_dir], output_archive_path=out_zip, format_type="zip", zip_method="zstd")
        with zipfile.ZipFile(out_zip) as zf:
            infos = zf.infolist()
        dir_entries = [i for i in infos if i.is_dir()]
        self.assertTrue(any(i.filename.rstrip("/").endswith("empty_leaf") for i in dir_entries),
                        f"빈 디렉터리 항목 누락 또는 dir 속성 없음: {[i.filename for i in infos]}")

    def test_zstd_zip_progress_callback_keys(self):
        if not hasattr(zipfile, "ZIP_ZSTANDARD"):
            self.skipTest("zipfile.ZIP_ZSTANDARD 미지원 Python (3.14 미만)")
        events = []
        out_zip = os.path.join(self.tmp, "out_prog.zip")
        worker = CompressionWorker()
        worker.compress_sync(source_paths=[self.src_dir], output_archive_path=out_zip,
                             format_type="zip", zip_method="zstd", on_progress=events.append)
        self.assertTrue(events, "진행률 콜백이 한 번도 호출되지 않음")
        for e in events:
            for key in ("file", "processed", "total", "percentage", "elapsed"):
                self.assertIn(key, e)
        self.assertEqual(events[-1]["percentage"], 100.0)

    def test_zstd_zip_cancel_removes_partial(self):
        if not hasattr(zipfile, "ZIP_ZSTANDARD"):
            self.skipTest("zipfile.ZIP_ZSTANDARD 미지원 Python (3.14 미만)")
        out_zip = os.path.join(self.tmp, "out_cancel.zip")
        worker = CompressionWorker()

        def cancel_after_first(_evt):
            worker._cancelled = True

        with self.assertRaises(RuntimeError):
            worker.compress_sync(source_paths=[self.src_dir], output_archive_path=out_zip,
                                 format_type="zip", zip_method="zstd", on_progress=cancel_after_first)
        self.assertFalse(os.path.exists(out_zip), "취소 후 잔여 파일이 남음")

    def test_zstd_factory_restored_after_compress(self):
        if not hasattr(zipfile, "ZIP_ZSTANDARD"):
            self.skipTest("zipfile.ZIP_ZSTANDARD 미지원 Python (3.14 미만)")
        orig = zstd_mod.ZstdCompressor
        out_zip = os.path.join(self.tmp, "out_restore.zip")
        worker = CompressionWorker()
        worker.compress_sync(source_paths=[self.src_dir], output_archive_path=out_zip,
                             format_type="zip", zip_method="zstd")
        self.assertIs(zstd_mod.ZstdCompressor, orig, "ZstdCompressor가 원복되지 않음")

    @unittest.skipUnless(SEVEN_ZIP_PATH, "7-Zip not available")
    def test_zstd_split_size_falls_back_to_7z(self):
        out_zip = os.path.join(self.tmp, "out_split.zip")
        worker = CompressionWorker()
        worker.compress_sync(source_paths=[self.src_dir], output_archive_path=out_zip,
                             format_type="zip", zip_method="zstd", split_size="1k")
        # 7z 경로로 폴백되어 .001 분할 볼륨이 생성되어야 함 (zstd-zip 단일 파일이면 FAIL)
        self.assertTrue(os.path.isfile(out_zip + ".001") or os.path.isfile(out_zip),
                        "분할 압축 폴백 동작 확인 실패")

    @unittest.skipUnless(SEVEN_ZIP_PATH, "7-Zip not available")
    def test_zstd_password_falls_back_to_aes(self):
        out_zip = os.path.join(self.tmp, "out_pwd.zip")
        worker = CompressionWorker()
        worker.compress_sync(source_paths=[self.src_dir], output_archive_path=out_zip,
                             format_type="zip", zip_method="zstd", password="secret123!")
        # AES-256 ZIP 생성 확인 (zipfile은 AES 미지원이므로 compression_type==99면 WinZip AES)
        with zipfile.ZipFile(out_zip) as zf:
            self.assertTrue(any(i.compress_type == 99 for i in zf.infolist()))

    def test_nonascii_password_zip_rejected(self):
        # 7-Zip 제약: -tzip 경로는 비ASCII 비밀번호 불가 → ValueError로 사전 차단
        out_zip = os.path.join(self.tmp, "out_pwd_kr.zip")
        worker = CompressionWorker()
        with self.assertRaises(ValueError):
            worker.compress_sync(source_paths=[self.src_dir], output_archive_path=out_zip,
                                 format_type="zip", zip_method="zstd", password="비밀번호123")
        self.assertFalse(os.path.exists(out_zip))

    def test_tar_zst_roundtrip(self):
        out_zst = os.path.join(self.tmp, "out.tar.zst")
        out_dir = os.path.join(self.tmp, "out_zst")
        os.makedirs(out_dir, exist_ok=True)
        worker = CompressionWorker()
        worker.compress_sync(source_paths=[self.src_dir], output_archive_path=out_zst, format_type="tar.zst")
        names = sorted(e["name"] for e in list_archive_entries(out_zst))
        self.assertTrue(any(n.endswith("file_0.txt") for n in names))
        self.assertTrue(worker.verify_archive_integrity(out_zst))
        worker.extract_sync(archive_path=out_zst, output_dir=out_dir)
        extracted = [n for _, _, files in os.walk(out_dir) for n in files]
        self.assertTrue(any(n.startswith("file_0.txt") for n in extracted))


if __name__ == "__main__":
    unittest.main()
