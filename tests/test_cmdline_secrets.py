"""커맨드라인 비밀번호 인자 처리 회귀 테스트 (CWE-214 완화).

배경: 7z/unalz는 stdin/환경변수로 비밀번호를 받지 못하므로 `-p<password>` 형태로
전달해야 한다. 이 모듈은 인자 생성·마스킹·비밀 취급 지점을 단일 모듈로 강제하고,
소스 코드에 raw `-p{...}` 인라인 생성이 재유입되는 것을 정적 검사로 차단한다.
"""

import os
import re
import unittest

from zipper9_ui.bridge import cmdline_secrets as cs

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN_FILES = [
    os.path.join(PROJECT_ROOT, "zipper9_ui", "bridge", name)
    for name in ("worker.py", "archive_lister.py", "alz_engine.py")
]


class TestP7zPasswordArg(unittest.TestCase):
    def test_password_present(self):
        self.assertEqual(cs.p7z_password_arg("s3cret"), "-ps3cret")

    def test_empty_marker(self):
        self.assertEqual(cs.p7z_password_arg(None, empty_marker=True), "-p-")
        self.assertEqual(cs.p7z_password_arg("", empty_marker=True), "-p-")

    def test_missing_password_without_empty_marker_raises(self):
        with self.assertRaises(ValueError):
            cs.p7z_password_arg(None)
        with self.assertRaises(ValueError):
            cs.p7z_password_arg("")

    def test_unalz_args(self):
        self.assertEqual(cs.unalz_password_args("pw"), ["-pwd", "pw"])
        self.assertEqual(cs.unalz_password_args(None), [])
        self.assertEqual(cs.unalz_password_args(""), [])


class TestMasking(unittest.TestCase):
    def test_mask_list(self):
        masked = cs.mask_command(["7z.exe", "t", "-pTopSecret!42", "--", "a.7z"])
        self.assertEqual(masked, ["7z.exe", "t", "-p[REDACTED]", "--", "a.7z"])
        self.assertNotIn("TopSecret!42", " ".join(masked))

    def test_mask_unalz_pair(self):
        masked = cs.mask_command(["unalz", "-pwd", "hunter2", "-l", "a.alz"])
        self.assertEqual(masked, ["unalz", "-pwd", "[REDACTED]", "-l", "a.alz"])

    def test_mask_dash_p_marker_preserved(self):
        # "-p-"는 비밀이 아니므로 마스킹 대상이 아니어야 한다
        masked = cs.mask_command(["7z", "t", "-p-"])
        self.assertEqual(masked, ["7z", "t", "-p-"])

    def test_mask_string_form(self):
        masked = cs.mask_command("7z t -pSecret123 -- a.7z")
        self.assertNotIn("Secret123", masked)

    def test_redact_secrets(self):
        text = "error: bad password 'myPW123' at offset 3 (myPW123)"
        out = cs.redact_secrets(text, ["myPW123", None, ""])
        self.assertNotIn("myPW123", out)
        self.assertEqual(out.count("[REDACTED]"), 2)

    def test_contains_password_flag(self):
        self.assertTrue(cs.contains_password_flag(["7z", "-pab12"]))
        self.assertTrue(cs.contains_password_flag(["unalz", "-pwd", "x"]))
        self.assertFalse(cs.contains_password_flag(["7z", "-p-"]))
        self.assertFalse(cs.contains_password_flag(["7z", "t", "a.7z"]))


class TestNoInlinePasswordConstruction(unittest.TestCase):
    """브릿지 코드에 raw `f\"-p{...}\"` / `\"-p\" +` 인라인 생성이 재유입되지 않아야 한다."""

    RAW_PATTERNS = [
        re.compile(r'f"-p\{'),
        re.compile(r"f'-p\{"),
        re.compile(r'"-p"\s*\+'),
        re.compile(r"'-p'\s*\+"),
        re.compile(r'\["-pwd",\s*password\]'),
    ]

    def test_no_raw_password_construction(self):
        offenders = []
        for path in SCAN_FILES:
            with open(path, encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, 1):
                    for pat in self.RAW_PATTERNS:
                        if pat.search(line):
                            offenders.append(f"{os.path.basename(path)}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [], "raw 비밀번호 인자 생성 발견:\n" + "\n".join(offenders))


if __name__ == "__main__":
    unittest.main()
