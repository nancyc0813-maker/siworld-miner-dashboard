"""Locale table parity and browser language detection for zh / zh-CN / en."""
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
I18N = os.path.join(ROOT, "siwdash", "web", "i18n.js")
APP = os.path.join(ROOT, "siwdash", "web", "app.js")


def _keys(block: str):
    return re.findall(r'(?:^|(?<=\{)|(?<=,))\s*([A-Za-z_]\w*):"', block)


def _block(src: str, name: str) -> str:
    if name == "zh-CN":
        start = src.index("'zh-CN': {") + len("'zh-CN': {")
    else:
        start = src.index("\n  %s: {" % name) + len("\n  %s: {" % name)
    end = src.find("\n  },\n", start)
    if end < 0:
        end = src.find("\n  }\n", start)
    return src[start:end]


def detect_lang(saved, languages, fallback="zh"):
    """Mirror of detectLang() in app.js (Python)."""
    catalog = {"zh", "zh-CN", "en"}
    if saved and saved in catalog:
        return saved
    for raw in list(languages or []):
        l = str(raw or "").lower().replace("_", "-")
        if l in ("zh-cn", "zh-sg", "zh-hans") or l.startswith("zh-hans-"):
            return "zh-CN"
        if l in ("zh-tw", "zh-hk", "zh-mo", "zh-hant") or l.startswith("zh-hant-"):
            return "zh"
    return fallback


class I18nTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(I18N, encoding="utf-8") as f:
            cls.src = f.read()
        cls.blocks = {n: _block(cls.src, n) for n in ("zh", "zh-CN", "en")}
        cls.keys = {n: _keys(b) for n, b in cls.blocks.items()}

    def test_same_keys(self):
        z, c, e = (set(self.keys[n]) for n in ("zh", "zh-CN", "en"))
        self.assertEqual(z, c, "zh-CN missing/extra: %s / %s" % (z - c, c - z))
        self.assertEqual(z, e, "en missing/extra: %s / %s" % (z - e, e - z))
        self.assertGreater(len(z), 200)

    def test_new_keys_present(self):
        for k in ("collecting", "this_run", "blocks_later", "target", "target_interval"):
            for n in ("zh", "zh-CN", "en"):
                self.assertIn(k, self.keys[n], k + " missing in " + n)

    def test_zh_cn_simplified_only(self):
        # A handful of Traditional-only characters must not appear in zh-CN values.
        trad = "誌體網執線記憶體檔東語訊裡並於後將麼麼臺訂進螢關開啟條"
        # Use distinctive TW forms that OpenCC converts.
        distinctive = "體網記憶體檔語訊裡並於後將麼臺螢關"
        for ch in "體訊裡臺螢":
            self.assertNotIn(ch, self.blocks["zh-CN"], "Traditional %r leaked into zh-CN" % ch)
        self.assertIn("助记词", self.blocks["zh-CN"])
        self.assertIn("测试网", self.blocks["zh-CN"])
        self.assertIn("向导", self.blocks["zh-CN"])
        self.assertNotIn("精靈", self.blocks["zh-CN"])
        self.assertNotIn("精灵", self.blocks["zh-CN"])  # wizard should be 向导
        self.assertIn("内存", self.blocks["zh-CN"])
        self.assertNotIn("記憶體", self.blocks["zh-CN"])

    def test_zh_tw_keeps_traditional(self):
        self.assertIn("恢復字詞", self.blocks["zh"])
        self.assertIn("測試網", self.blocks["zh"])
        self.assertIn("記憶體", self.blocks["zh"])

    def test_detect_lang(self):
        self.assertEqual(detect_lang("en", ["zh-CN"]), "en")  # saved wins
        self.assertEqual(detect_lang(None, ["zh-CN"]), "zh-CN")
        self.assertEqual(detect_lang(None, ["zh-SG"]), "zh-CN")
        self.assertEqual(detect_lang(None, ["zh-Hans"]), "zh-CN")
        self.assertEqual(detect_lang(None, ["zh-Hans-CN"]), "zh-CN")
        self.assertEqual(detect_lang(None, ["zh-TW"]), "zh")
        self.assertEqual(detect_lang(None, ["zh-HK"]), "zh")
        self.assertEqual(detect_lang(None, ["zh-Hant-TW"]), "zh")
        self.assertEqual(detect_lang(None, ["en-US", "zh-CN"]), "zh-CN")  # first matching in list... wait, en-US is skipped
        self.assertEqual(detect_lang(None, ["fr-FR"]), "zh")
        self.assertEqual(detect_lang(None, ["zh"]), "zh")  # bare zh stays default TW
        self.assertEqual(detect_lang("zh", ["zh-CN"]), "zh")
        self.assertEqual(detect_lang(None, []), "zh")

    def test_app_js_has_three_way_switch(self):
        with open(APP, encoding="utf-8") as f:
            app = f.read()
        self.assertIn("function detectLang()", app)
        self.assertIn("'zh-CN'", app)
        self.assertIn("LANGS[(i + 1) % LANGS.length]", app)
        self.assertNotIn("S.lang === 'zh' ? 'en' : 'zh'", app)


if __name__ == "__main__":
    unittest.main()


class ThrottleLabels(unittest.TestCase):
    """Every reason/action the throttle can emit has a label in all three languages (no raw keys on screen)."""

    def test_all_reasons_translated(self):
        src = open(I18N, encoding="utf-8").read()
        th = open(os.path.join(ROOT, "siwdash", "throttle.py"), encoding="utf-8").read()
        reasons = set(re.findall(r'(?:raw\.append|reason, = |release)\("([a-z_]+)"\)', th))
        reasons |= set(re.findall(r'\["([a-z_]+)"\]', th)) & {"schedule_pause", "full_power", "cap", "others_busy",
                                                             "verify_boost", "miner_stopped"}
        reasons |= set(re.findall(r'mode, reason = "\w+", "([a-z_]+)"', th))
        reasons |= {"others_busy", "verify_boost", "disabled"}
        actions = set(re.findall(r'self\.log\("([a-z_]+)"', th)) | {"config"}
        for lang in ("zh", "zh-CN", "en"):
            keys = set(_keys(_block(src, lang)))
            for r in sorted(reasons):
                self.assertIn("rs_" + r, keys, (lang, r))
            for a in sorted(actions):
                self.assertIn("a_" + a, keys, (lang, a))
            for p in ("smart", "max", "balanced", "eco", "custom", "pause"):
                self.assertIn("p_" + p, keys, (lang, p))
