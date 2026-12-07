"""암호화 아카이브용 샌드박스 해제 경로 테스트 (Zip-Slip 방어)."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from zipper9_ui.bridge.worker import CompressionWorker
from zipper9_ui.bridge.binaries import SEVEN_ZIP_PATH


class TestSandboxExtract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="zipper9_sbx_")
        self.src_dir = os.path.join(self.tmp, "src")
        os.makedirs(self.src_dir)
        with open(os.path.join(self.src_dir, "hello.txt"), "wb") as f:
            f.write(b"sandbox-extract-roundtrip\n" * 10)
        os.makedirs(os.path.join(self.src_dir, "sub"))
        with open(os.path.join(self.src_dir, "sub", "nested.txt"), "wb") as f:
            f.write(b"nested")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @unittest.skipUnless(SEVEN_ZIP_PATH, "7-Zip not available")
    def test_encrypted_extract_roundtrip_and_no_sandbox_residue(self):
        # AES-256 암호화 ZIP 생성 (비밀번호 비ASCII 불가 제약 회피: ASCII만 사용)
        enc = os.path.join(self.tmp, "enc.zip")
        assert SEVEN_ZIP_PATH is not None
        subprocess.check_call(
            [SEVEN_ZIP_PATH, "a", "-tzip", "-mem=AES256", "-psecret123", "-y", enc, self.src_dir],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        out_dir = os.path.join(self.tmp, "out")
        worker = CompressionWorker()
        worker.extract_sync(archive_path=enc, output_dir=out_dir, password="secret123")

        hits = []
        for root, _, files in os.walk(out_dir):
            for n in files:
                hits.append(os.path.join(root, n))
        names = sorted(os.path.relpath(p, out_dir).replace(os.sep, "/") for p in hits)
        self.assertTrue(any(n.endswith("hello.txt") for n in names), names)
        self.assertTrue(any(n.endswith("nested.txt") for n in names), names)
        # 샌드박스 잔여물이 출력 폴더에 남지 않아야 함
        leftovers = [d for d in os.listdir(out_dir) if d.startswith(".zipper9_extract_")]
        self.assertEqual(leftovers, [])

    def test_verify_tree_within_allows_normal_tree(self):
        sb = os.path.join(self.tmp, "ok")
        os.makedirs(os.path.join(sb, "a", "b"))
        with open(os.path.join(sb, "a", "b", "f.txt"), "w") as f:
            f.write("x")
        CompressionWorker._verify_tree_within(sb)  # 예외 없이 통과해야 함

    def test_verify_tree_within_rejects_symlink_escape(self):
        outside = os.path.join(self.tmp, "outside_secret.txt")
        with open(outside, "w") as f:
            f.write("secret")
        sb = os.path.join(self.tmp, "sb")
        os.makedirs(sb)
        try:
            os.symlink(outside, os.path.join(sb, "link_out.txt"))
        except (OSError, NotImplementedError):
            self.skipTest("심볼릭 링크 생성 불가 (권한/개발자 모드)")
        with self.assertRaises(ValueError):
            CompressionWorker._verify_tree_within(sb)

    def test_merge_sandbox_into_overwrites_and_merges(self):
        out = os.path.join(self.tmp, "dst")
        sb = os.path.join(self.tmp, "sb2")
        os.makedirs(os.path.join(out, "sub"))
        os.makedirs(os.path.join(sb, "sub"))
        with open(os.path.join(out, "keep.txt"), "w") as f:
            f.write("old")
        with open(os.path.join(sb, "keep.txt"), "w") as f:
            f.write("new")
        with open(os.path.join(out, "sub", "old_keep.txt"), "w") as f:
            f.write("keep-me")
        with open(os.path.join(sb, "sub", "new_file.txt"), "w") as f:
            f.write("new-file")
        CompressionWorker._merge_sandbox_into(sb, out)
        with open(os.path.join(out, "keep.txt")) as f:
            self.assertEqual(f.read(), "new")
        with open(os.path.join(out, "sub", "old_keep.txt")) as f:
            self.assertEqual(f.read(), "keep-me")
        with open(os.path.join(out, "sub", "new_file.txt")) as f:
            self.assertEqual(f.read(), "new-file")


if __name__ == "__main__":
    unittest.main()
