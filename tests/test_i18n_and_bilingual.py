"""tests/test_i18n_and_bilingual.py: 한국어(KO) / 영어(EN) 다국어 정합성 및 미번역/누수 감시 테스트."""

import os
import re
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

import customtkinter as ctk

from zipper9_ui.about_dialog import AboutLicenseDialog
from zipper9_ui.app import APP_VERSION, Zipper9App
from zipper9_ui.bridge.i18n import (
    SUPPORTED_LANGUAGES,
    TRANSLATIONS,
    get_language,
    set_language,
    t,
)
from zipper9_ui.bridge.instant_ops import InstantProgressDialog
from zipper9_ui.bridge.worker import CompressionWorker

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PLACEHOLDER_RE = re.compile(r"\{(\w+)(?::[^}]*)?\}")
_HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")
_MULTI_WORD_EN_RE = re.compile(r"[A-Za-z]+\s+[A-Za-z]+")

# KO/EN 표기가 의도적으로 동일한 알고리즘 고유명사/용량 단위 허용 목록
_SAME_TRANSLATION_ALLOWLIST = {
    "algo_zstd_title",
    "algo_7z_title",
    "algo_lz4_title",
    "algo_extra_tarbz2",
    "split_preset_100mb",
    "split_preset_500mb",
    "split_preset_1gb",
}

# 한국어 UI 화면에서 의도적으로 노출되는 영문 고유명사/브랜드/배지 텍스트 허용 목록
_KO_MULTIWORD_ENGLISH_ALLOWLIST = {
    "ZIP (Zstandard)",
    "LZ4 Ultra",
    "Gzip (.tar.gz)",
    "Apple (DMG · PKG)",
    "zipper9 (Source-Available Freeware)",
    "LGPL v2.1+*",
    "Igor Pavlov, A. Roshal",
    "Yann Collet",
    "Meta Platforms, Inc.",
    "Tom Schimansky",
    "Rust Crates",
    "Rust Contributors",
}


def _collect_all_widget_strings(widget) -> list[str]:
    """CTk 위젯 트리에서 텍스트/플레이스홀더/콤보·세그먼트 값을 재귀 수집합니다."""
    texts: list[str] = []
    for attr in ("text", "placeholder_text", "values"):
        try:
            val = widget.cget(attr)
            if isinstance(val, (list, tuple)):
                texts.extend(str(v) for v in val if str(v).strip())
            elif isinstance(val, str) and val.strip():
                texts.append(val)
        except Exception:
            pass
    cls_name = widget.__class__.__name__
    if hasattr(widget, "get") and cls_name in ("CTkComboBox", "CTkSegmentedButton"):
        try:
            cur = str(widget.get())
            if cur.strip():
                texts.append(cur)
        except Exception:
            pass
    for child in widget.winfo_children():
        texts.extend(_collect_all_widget_strings(child))
    return texts


def _collect_descendant_texts(widget) -> list[str]:
    return _collect_all_widget_strings(widget)


class TestI18nDictionaryParity(unittest.TestCase):
    """i18n.py 번역 사전의 KO/EN 완전성, 미번역 및 한글 유출 검증."""

    def test_all_keys_have_non_empty_ko_and_en(self):
        self.assertGreater(len(TRANSLATIONS), 100)
        for key, entry in TRANSLATIONS.items():
            for lang in SUPPORTED_LANGUAGES:
                with self.subTest(key=key, lang=lang):
                    self.assertIn(lang, entry)
                    self.assertIsInstance(entry[lang], str)
                    self.assertTrue(entry[lang].strip(), f"Empty translation for {key}.{lang}")

    def test_no_hangul_in_english_and_no_untranslated_pairs(self):
        """EN 문자열에 한글이 섞여 있거나, 허용 목록 외 KO==EN 미번역 항목이 없는지 검증."""
        for key, entry in TRANSLATIONS.items():
            ko_val = entry["KO"]
            en_val = entry["EN"]
            with self.subTest(key=key):
                self.assertFalse(
                    _HANGUL_RE.search(en_val),
                    f"Hangul leaked into EN translation for '{key}': {en_val!r}",
                )
                if key not in _SAME_TRANSLATION_ALLOWLIST:
                    self.assertNotEqual(
                        ko_val,
                        en_val,
                        f"Untranslated identical KO/EN string for '{key}': {ko_val!r}",
                    )
                    self.assertTrue(
                        _HANGUL_RE.search(ko_val),
                        f"KO translation has no Hangul characters for '{key}': {ko_val!r}",
                    )

    def test_placeholder_parity_and_formatting(self):
        sample_values = {
            "cores": 8,
            "count": 3,
            "size": "1.2 MB",
            "elapsed": 1.25,
            "detail": "ok",
            "err": "err",
            "path": "/tmp/a.zip",
            "name": "test",
            "ver": "v1.0.1",
            "pct": 50,
            "file": "sample.txt",
            "ext": ".zip",
            "fmt": "ZIP",
            "method": "Zstd",
            "split": "10MB",
            "n": 2,
            "code": 1,
            "dest": "/tmp/out",
            "folder": "/tmp/out",
            "msg": "done",
            "proc": "1.0 KB",
            "tot": "2.0 KB",
            "percent": 50.0,
        }
        for key, entry in TRANSLATIONS.items():
            ko_ph = set(_PLACEHOLDER_RE.findall(entry["KO"]))
            en_ph = set(_PLACEHOLDER_RE.findall(entry["EN"]))
            with self.subTest(key=key):
                self.assertEqual(
                    ko_ph,
                    en_ph,
                    f"Placeholder mismatch for '{key}': KO={ko_ph}, EN={en_ph}",
                )
                kwargs = {name: sample_values.get(name, f"val_{name}") for name in ko_ph}
                for lang in SUPPORTED_LANGUAGES:
                    rendered = t(key, lang=lang, **kwargs)
                    self.assertNotEqual(rendered, key)


class TestAppAndDialogBilingual(unittest.TestCase):
    """메인 GUI, 다이얼로그, 즉시 작업창, 워커 예외의 KO/EN 전환 및 누수 검증."""

    def setUp(self):
        self._orig_lang = get_language()

    def tearDown(self):
        set_language(self._orig_lang)

    @patch("zipper9_ui.app.save_settings")
    def test_app_live_language_toggle_ko_and_en(self, _mock_save):
        app = Zipper9App()
        try:
            app._on_language_change("EN")
            app.update()
            self.assertEqual(app.title(), t("app_title", lang="EN"))
            self.assertEqual(app.theme_switch.cget("text"), t("dark_mode", lang="EN"))
            if sys.platform == "win32":
                self.assertEqual(app.context_menu_switch.cget("text"), t("context_menu_toggle", lang="EN"))
                self.assertEqual(app.archive_icon_switch.cget("text"), t("archive_icon_toggle", lang="EN"))
            self.assertEqual(app.btn_sponsor.cget("text"), t("btn_sponsor", lang="EN"))
            self.assertEqual(app.btn_about.cget("text"), t("btn_about_license", lang="EN"))
            self.assertEqual(app.btn_add_file.cget("text"), t("btn_add_files", lang="EN"))
            self.assertEqual(app.btn_add_dir.cget("text"), t("btn_add_folder", lang="EN"))
            self.assertEqual(app.btn_clear.cget("text"), t("btn_clear_all", lang="EN"))
            self.assertEqual(app.btn_compress_start.cget("text"), t("btn_compress_start", lang="EN"))
            self.assertEqual(app.lbl_algo_preset_title.cget("text"), "Compression Presets")
            self.assertEqual(app.chk_encrypt_header.cget("text"), t("chk_encrypt_filenames", lang="EN"))

            app._on_language_change("한글")
            app.update()
            self.assertEqual(app.title(), t("app_title", lang="KO"))
            self.assertEqual(app.theme_switch.cget("text"), t("dark_mode", lang="KO"))
            if sys.platform == "win32":
                self.assertEqual(app.context_menu_switch.cget("text"), t("context_menu_toggle", lang="KO"))
                self.assertEqual(app.archive_icon_switch.cget("text"), t("archive_icon_toggle", lang="KO"))
            self.assertEqual(app.btn_sponsor.cget("text"), t("btn_sponsor", lang="KO"))
            self.assertEqual(app.btn_about.cget("text"), t("btn_about_license", lang="KO"))
            self.assertEqual(app.btn_add_file.cget("text"), t("btn_add_files", lang="KO"))
            self.assertEqual(app.btn_add_dir.cget("text"), t("btn_add_folder", lang="KO"))
            self.assertEqual(app.btn_clear.cget("text"), t("btn_clear_all", lang="KO"))
            self.assertEqual(app.btn_compress_start.cget("text"), t("btn_compress_start", lang="KO"))
            self.assertEqual(app.lbl_algo_preset_title.cget("text"), "압축 알고리즘 프리셋")
            self.assertEqual(app.chk_encrypt_header.cget("text"), t("chk_encrypt_filenames", lang="KO"))
        finally:
            app.destroy()

    @patch("tkinter.messagebox.showinfo")
    @patch("zipper9_ui.app.save_settings")
    def test_app_widget_tree_no_untranslated_leaks(self, _mock_save, _mock_msg):
        """압축/해제(로드 포함) 전체 위젯 트리 크롤링: EN 모드 한글 누수 및 KO 모드 미번역 영어 검출."""
        with tempfile.TemporaryDirectory() as td:
            zp = os.path.join(td, "sample.zip")
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("hello.txt", "world")

            app = Zipper9App()
            try:
                # 1. EN 모드 (압축 탭 + 해제 탭 로드 상태)
                app._on_language_change("EN")
                app._on_nav_change(app.nav_segmented.cget("values")[1])
                app._load_archive_for_extract(zp)
                app.update()

                en_strings = _collect_all_widget_strings(app)
                en_leaks = [s for s in en_strings if _HANGUL_RE.search(s) and s != "한글"]
                self.assertEqual(en_leaks, [], f"Hangul leaked in EN widget tree: {en_leaks}")

                # 2. KO 모드 (해제 탭 로드 상태 -> 압축 탭 전환)
                app._on_language_change("한글")
                app.update()
                ko_extract_strings = _collect_all_widget_strings(app)
                app._on_nav_change(app.nav_segmented.cget("values")[0])
                app.update()
                ko_compress_strings = _collect_all_widget_strings(app)

                for s in ko_extract_strings + ko_compress_strings:
                    if not _HANGUL_RE.search(s) and _MULTI_WORD_EN_RE.search(s):
                        self.assertTrue(
                            any(allowed in s for allowed in _KO_MULTIWORD_ENGLISH_ALLOWLIST),
                            f"Untranslated English phrase leaked in KO widget tree: {s!r}",
                        )
            finally:
                app.destroy()

    def test_about_license_dialog_ko_and_en_content_and_no_leaks(self):
        root = ctk.CTk()
        root.withdraw()
        try:
            with patch.object(AboutLicenseDialog, "grab_set", return_value=None):
                set_language("EN")
                dlg_en = AboutLicenseDialog(root, APP_VERSION)
                try:
                    dlg_en.update()
                    self.assertEqual(dlg_en.title(), t("dialog_about_title", lang="EN"))
                    en_texts = _collect_descendant_texts(dlg_en)
                    en_leaks = [s for s in en_texts if _HANGUL_RE.search(s)]
                    self.assertEqual(en_leaks, [], f"Hangul leaked in EN AboutDialog: {en_leaks}")
                    joined_en = "\n".join(en_texts)
                    self.assertIn("1. Software License Policy", joined_en)
                    self.assertIn("2. Format Legal Compliance", joined_en)
                    self.assertIn("Close", joined_en)
                    self.assertIn("Open License File", joined_en)
                finally:
                    dlg_en.destroy()

                set_language("KO")
                dlg_ko = AboutLicenseDialog(root, APP_VERSION)
                try:
                    dlg_ko.update()
                    self.assertEqual(dlg_ko.title(), t("dialog_about_title", lang="KO"))
                    ko_texts = _collect_descendant_texts(dlg_ko)
                    for s in ko_texts:
                        if not _HANGUL_RE.search(s) and _MULTI_WORD_EN_RE.search(s):
                            self.assertTrue(
                                any(allowed in s for allowed in _KO_MULTIWORD_ENGLISH_ALLOWLIST),
                                f"Untranslated English phrase in KO AboutDialog: {s!r}",
                            )
                    joined_ko = "\n".join(ko_texts)
                    self.assertIn("1. 소프트웨어 라이선스 정책", joined_ko)
                    self.assertIn("2. 주요 포맷 컴플라이언스 (법적 안전성)", joined_ko)
                    self.assertIn("닫기", joined_ko)
                    self.assertIn("라이선스 문서 열기", joined_ko)
                finally:
                    dlg_ko.destroy()
        finally:
            root.destroy()

    def test_instant_progress_dialog_bilingual(self):
        """InstantProgressDialog가 KO/EN 설정에 따라 UI 문자열을 알맞게 표시하는지 검증."""
        def _noop_task(_worker, _cb):
            return None

        with patch.object(InstantProgressDialog, "_run_task", lambda self: None):
            set_language("EN")
            dlg_en = InstantProgressDialog(
                title=t("instant_title_compress"),
                operation_name=t("status_compressing"),
                target_name="sample.txt",
                worker_task_fn=_noop_task,
            )
            try:
                dlg_en.update()
                en_texts = _collect_all_widget_strings(dlg_en)
                en_leaks = [s for s in en_texts if _HANGUL_RE.search(s)]
                self.assertEqual(en_leaks, [], f"Hangul leaked in EN InstantProgressDialog: {en_leaks}")
                self.assertEqual(dlg_en.btn_cancel.cget("text"), "Cancel")
                self.assertEqual(dlg_en.lbl_file.cget("text"), "Preparing...")
            finally:
                dlg_en.destroy()

            set_language("KO")
            dlg_ko = InstantProgressDialog(
                title=t("instant_title_compress"),
                operation_name=t("status_compressing"),
                target_name="sample.txt",
                worker_task_fn=_noop_task,
            )
            try:
                dlg_ko.update()
                self.assertEqual(dlg_ko.btn_cancel.cget("text"), "취소")
                self.assertEqual(dlg_ko.lbl_file.cget("text"), "준비 중...")
            finally:
                dlg_ko.destroy()

    def test_instant_ops_reads_lang_setting_key(self):
        """run_instant_compress / run_instant_extract가 settings.json의 'lang' 키(EN)를 정상 반영하는지 검증."""
        from zipper9_ui.bridge import instant_ops

        with patch.object(instant_ops, "load_settings", return_value={"lang": "EN"}):
            with patch.object(instant_ops, "show_native_notification") as mock_notify:
                set_language("KO")
                res_comp = instant_ops.run_instant_compress("missing_instant_target_12345.txt")
                self.assertFalse(res_comp)
                self.assertEqual(get_language(), "EN")
                title, msg = mock_notify.call_args.args[:2]
                self.assertEqual(title, "Error")
                self.assertIn("Target not found", msg)
                self.assertFalse(_HANGUL_RE.search(msg))

            mock_notify_2_calls = []
            with patch.object(instant_ops, "show_native_notification", side_effect=lambda *a, **kw: mock_notify_2_calls.append((a, kw))):
                set_language("KO")
                res_ext = instant_ops.run_instant_extract("missing_instant_archive_12345.zip")
                self.assertEqual(res_ext, "ERROR")
                self.assertEqual(get_language(), "EN")
                title2, msg2 = mock_notify_2_calls[0][0][:2]
                self.assertEqual(title2, "Error")
                self.assertIn("Archive file not found", msg2)
                self.assertFalse(_HANGUL_RE.search(msg2))

    def test_worker_errors_follow_active_language(self):
        """CompressionWorker 예외/상태 메시지가 현재 언어(KO/EN)를 따르는지 검증."""
        worker = CompressionWorker()

        set_language("EN")
        with self.assertRaises(FileNotFoundError) as ctx_en:
            worker.verify_archive_integrity("nonexistent_zipper9_test.zip")
        self.assertFalse(_HANGUL_RE.search(str(ctx_en.exception)))

        set_language("KO")
        with self.assertRaises(FileNotFoundError) as ctx_ko:
            worker.verify_archive_integrity("nonexistent_zipper9_test.zip")
        self.assertTrue(_HANGUL_RE.search(str(ctx_ko.exception)))


class TestBilingualDocsIntegrity(unittest.TestCase):
    """라이선스, 기여 가이드, PR 템플릿, 서드파티, 릴리즈 노트의 영/한 공용 구성 검증."""

    def _read_repo_file(self, rel_path: str) -> str:
        full_path = os.path.join(REPO_ROOT, rel_path)
        self.assertTrue(os.path.isfile(full_path), f"Missing repository document: {rel_path}")
        with open(full_path, "r", encoding="utf-8") as f:
            return f.read()

    def test_license_bilingual_structure(self):
        content = self._read_repo_file("LICENSE")
        normalized = re.sub(r"\s+", " ", content)
        self.assertIn("zipper9 Fair-Code License Agreement", normalized)
        self.assertIn("1. DEFINITIONS", normalized)
        self.assertIn("2. SOURCE CODE TERMS", normalized)
        self.assertIn("Contributor License Agreement (CLA)", normalized)
        self.assertIn("한국어 번역 및 이용 안내 (KOREAN TRANSLATION & REFERENCE NOTICE)", normalized)
        self.assertIn("영문 정본(English Original Text)을 우선합니다", normalized)
        self.assertIn("기여자 라이선스 계약(CLA)", normalized)

    def test_contributing_bilingual_and_cla(self):
        content = self._read_repo_file("CONTRIBUTING.md")
        self.assertIn("[ENGLISH](#english) | [한국어](#korean)", content)
        self.assertIn('<a id="english"></a>', content)
        self.assertIn('<a id="korean"></a>', content)
        self.assertIn("Grant of License & Commercial Re-licensing Authorization", content)
        self.assertIn("라이선스 부여 및 상용 재라이선싱 동의", content)

    def test_pr_template_bilingual_and_valid_contributing_link(self):
        content = self._read_repo_file(os.path.join(".github", "PULL_REQUEST_TEMPLATE.md"))
        self.assertIn("[ENGLISH](#english) | [한국어](#korean)", content)
        self.assertIn('<a id="english"></a>', content)
        self.assertIn('<a id="korean"></a>', content)
        self.assertIn("https://github.com/smin987/zipper9/blob/main/CONTRIBUTING.md", content)
        self.assertNotIn("(CONTRIBUTING.md)", content)

    def test_third_party_licenses_bilingual_and_clean_links(self):
        content = self._read_repo_file("THIRD_PARTY_LICENSES.md")
        self.assertIn("[ENGLISH](#english) | [한국어](#korean)", content)
        self.assertIn('<a id="english"></a>', content)
        self.assertIn('<a id="korean"></a>', content)
        self.assertIn("Third-Party Open Source Software Notices", content)
        self.assertIn("제3자 오픈소스 소프트웨어 라이선스 고지문", content)
        for dep in ("7-Zip", "unalz", "LZ4", "Zstandard"):
            self.assertIn(dep, content)

    def test_release_notes_bilingual_and_os_guides(self):
        content = self._read_repo_file("RELEASE_NOTES.md")
        self.assertIn("[English (영어)](#english) | [한국어 (Korean)](#korean)", content)
        self.assertIn('<a id="english" name="english"></a>', content)
        self.assertIn('<a id="korean" name="korean"></a>', content)
        for marker in ("Windows 11 / 10", "macOS", "Linux"):
            self.assertEqual(content.count(marker) >= 2, True, f"Missing bilingual guide for {marker}")

    def test_readme_pair_symmetry(self):
        readme_en = self._read_repo_file("README.md")
        readme_ko = self._read_repo_file("README.ko.md")
        self.assertIn("README.ko.md", readme_en)
        self.assertIn("README.md", readme_ko)
        self.assertIn("Fair-Code", readme_en)
        self.assertIn("Fair-Code", readme_ko)
        self.assertIn("THIRD_PARTY_LICENSES.md", readme_en)
        self.assertIn("THIRD_PARTY_LICENSES.md", readme_ko)


if __name__ == "__main__":
    unittest.main()
