"""1.1.6 hot update: a signed manifest replaces dashboard files in minutes, with no installer build.

Covers the pure-Python Ed25519 check (RFC 8032 vectors, the app's real key, random keys against the
`cryptography` library), the manifest rules, the file swap, and the boot guard that rolls a bad patch back."""
import base64
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from siwdash import ed25519, hotguard, hotfix

RFC = [  # RFC 8032 section 7.1, TEST 1-3 (public key, message, signature)
    ("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]
APP_SIG = "4p9Lc/nxMXtbgZ1i9YHaS4xVmqAYafPvZAXDtEXDe5AZFs4yGboddobwh8SPZIz4+XfYG12jHzPa7Tqvpmx7Bw=="  # of b"abc  test\n"


class Ed25519Verify(unittest.TestCase):
    def test_rfc_vectors(self):
        for pub, msg, sig in RFC:
            self.assertTrue(ed25519.verify(bytes.fromhex(pub), bytes.fromhex(msg), bytes.fromhex(sig)))

    def test_rfc_vectors_reject_changes(self):
        for pub, msg, sig in RFC:
            m = bytes.fromhex(msg) + b"x"
            self.assertFalse(ed25519.verify(bytes.fromhex(pub), m, bytes.fromhex(sig)))
            s = bytearray(bytes.fromhex(sig))
            s[5] ^= 1
            self.assertFalse(ed25519.verify(bytes.fromhex(pub), bytes.fromhex(msg), bytes(s)))

    def test_app_key(self):
        pub = base64.b64decode(hotfix.PUBKEY_B64)
        self.assertTrue(ed25519.verify(pub, b"abc  test\n", base64.b64decode(APP_SIG)))
        self.assertFalse(ed25519.verify(pub, b"abc  test2\n", base64.b64decode(APP_SIG)))

    def test_same_key_as_desktop_app(self):
        rs = open(os.path.join(os.path.dirname(__file__), "..", "desktop", "src-tauri", "src", "common.rs")).read()
        self.assertIn('"%s"' % hotfix.PUBKEY_B64, rs)

    def test_bad_lengths_and_high_s(self):
        pub = base64.b64decode(hotfix.PUBKEY_B64)
        sig = base64.b64decode(APP_SIG)
        self.assertFalse(ed25519.verify(pub[:31], b"abc  test\n", sig))
        self.assertFalse(ed25519.verify(pub, b"abc  test\n", sig[:63]))
        s = int.from_bytes(sig[32:], "little") + ed25519.q   # malleated S >= q must be refused
        if s < 2 ** 256:
            self.assertFalse(ed25519.verify(pub, b"abc  test\n", sig[:32] + s.to_bytes(32, "little")))

    def test_against_cryptography(self):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives import serialization as ser
        except ImportError:
            self.skipTest("cryptography not installed")
        for i in range(12):
            k = Ed25519PrivateKey.generate()
            pub = k.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
            msg = os.urandom(i * 37)
            sig = k.sign(msg)
            self.assertTrue(ed25519.verify(pub, msg, sig))
            self.assertFalse(ed25519.verify(pub, msg + b"!", sig))


def _keypair():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization as ser
    k = Ed25519PrivateKey.generate()
    return k, base64.b64encode(k.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)).decode()


class Fixture(unittest.TestCase):
    """An installed app dir (app/siwdash/...) and a fake remote that serves a signed manifest and files."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = os.path.join(self.tmp, "app")
        os.makedirs(os.path.join(self.app, "siwdash", "web"))
        self.write("siwdash/__init__.py", '__version__ = "1.1.6"\n')
        self.write("siwdash/collector.py", "OLD = 1\n")
        self.write("siwdash/web/app.js", "old js\n")
        self.key, self.pub = _keypair()
        self.remote = {}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, rel, text):
        p = os.path.join(self.app, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(text)

    def read(self, rel):
        return open(os.path.join(self.app, rel)).read()

    def publish(self, patch, files, base="1.1.6", commit="c" * 40, sign_with=None, tamper=None, extra=None):
        self.install_id = getattr(self, "install_id", "pc-main")
        man = {"base": base, "patch": patch, "commit": commit,
               "files": {rel: hashlib.sha256(data.encode()).hexdigest() for rel, data in files.items()},
               "notes": {"zh": ["測試修正"], "zh-CN": ["测试修正"], "en": ["test fix"]}}
        man.update(extra or {})
        raw = json.dumps(man).encode()
        sig = base64.b64encode((sign_with or self.key).sign(raw)).decode()
        self.remote = {hotfix.MANIFEST_URL: raw, hotfix.MANIFEST_URL + ".sig": sig.encode()}
        for rel, data in files.items():
            self.remote[hotfix.FILE_URL % {"commit": commit, "path": rel}] = (tamper or {}).get(rel, data).encode()

    def fetch(self, url, limit):
        if url not in self.remote:
            raise OSError("404 " + url)
        return self.remote[url][:limit + 1]

    def apply(self):
        return hotfix.check_and_apply(self.app, fetch=self.fetch, pubkey_b64=self.pub, version="1.1.6",
                                      install_id=getattr(self, "install_id", "pc-main"))


class ManifestRules(Fixture):
    def test_applies_signed_patch(self):
        self.publish(1, {"siwdash/collector.py": "NEW = 2\n", "siwdash/web/app.js": "new js\n"})
        r = self.apply()
        self.assertEqual(r["applied"], 1, r)
        self.assertEqual(self.read("siwdash/collector.py"), "NEW = 2\n")
        self.assertEqual(self.read("siwdash/web/app.js"), "new js\n")
        st = hotguard.load(self.app)
        self.assertEqual((st["patch"], st["base"], st["pending"]), (1, "1.1.6", True))
        self.assertEqual(hotguard.effective_version(self.app, "1.1.6"), "1.1.6.1")

    def test_new_file_is_allowed_and_recorded(self):
        self.publish(1, {"siwdash/newmod.py": "X = 1\n"})
        self.assertEqual(self.apply()["applied"], 1)
        self.assertEqual(hotguard.load(self.app)["added"], ["siwdash/newmod.py"])

    def test_wrong_key_refused(self):
        other, _ = _keypair()
        self.publish(1, {"siwdash/collector.py": "EVIL\n"}, sign_with=other)
        r = self.apply()
        self.assertIsNone(r.get("applied"))
        self.assertIn("signature", r["skip"])
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")

    def test_tampered_file_refused_and_nothing_changed(self):
        self.publish(1, {"siwdash/collector.py": "NEW = 2\n", "siwdash/web/app.js": "new js\n"},
                     tamper={"siwdash/web/app.js": "evil js\n"})
        r = self.apply()
        self.assertIn("sha256", r["skip"])
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")   # all or nothing
        self.assertEqual(self.read("siwdash/web/app.js"), "old js\n")

    def test_other_base_version_ignored(self):
        self.publish(1, {"siwdash/collector.py": "NEW\n"}, base="1.1.5")
        self.assertIn("base", self.apply()["skip"])
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")

    def test_same_or_older_patch_ignored(self):
        self.publish(2, {"siwdash/collector.py": "P2\n"})
        self.assertEqual(self.apply()["applied"], 2)
        hotguard.confirm(self.app)
        self.publish(2, {"siwdash/collector.py": "P2b\n"})
        self.assertIn("not newer", self.apply()["skip"])
        self.publish(1, {"siwdash/collector.py": "P1\n"})
        self.assertIn("not newer", self.apply()["skip"])
        self.assertEqual(self.read("siwdash/collector.py"), "P2\n")

    def test_waits_while_previous_patch_unconfirmed(self):
        self.publish(1, {"siwdash/collector.py": "P1\n"})
        self.apply()
        self.publish(2, {"siwdash/collector.py": "P2\n"})
        self.assertIn("pending", self.apply()["skip"])

    def test_paths_outside_dashboard_or_bootstrap_refused(self):
        for bad in ("scripts/install.sh", "siwdash/../x.py", "/etc/passwd", "siwdash/__init__.py",
                    "siwdash/__main__.py", "siwdash/hotguard.py", "siwdash\\x.py", "siwdash/a b.py",
                    # reviewer 1.1.6: a package, compiled module or cache file would shadow the protected guard
                    "siwdash/hotguard/__init__.py", "siwdash/hotguard.so", "siwdash/__pycache__/hotguard.cpython-310.pyc",
                    "siwdash/__main__/x.py", "siwdash/x.so", "siwdash/web//a.js"):
            self.publish(1, {bad: "X\n"})
            r = self.apply()
            self.assertIn("path", r["skip"], bad)
        self.assertEqual(self.read("siwdash/__init__.py"), '__version__ = "1.1.6"\n')

    def test_too_many_files_refused(self):
        self.publish(1, {"siwdash/f%d.py" % i: "x\n" for i in range(hotfix.MAX_FILES + 1)})
        self.assertIn("too many", self.apply()["skip"])

    def test_patch_that_failed_before_is_not_retried(self):
        self.publish(1, {"siwdash/collector.py": "BAD\n"})
        self.apply()
        for _ in range(hotguard.MAX_BOOTS + 1):
            hotguard.on_boot(self.app)
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")
        self.assertIn("failed before", self.apply()["skip"])

    def test_no_manifest_is_quiet(self):
        self.remote = {}
        r = self.apply()
        self.assertIn("error", r)
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")


class TestPatchForOnePC(Fixture):
    def test_only_listed_pc_gets_it_then_everyone(self):
        self.publish(1, {"siwdash/collector.py": "T\n"}, extra={"only": ["pc-main"]})
        self.install_id = "pc-other"
        self.assertIn("other PCs", self.apply()["skip"])
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")
        self.install_id = "pc-main"
        self.assertEqual(self.apply()["applied"], 1)

    def test_bad_only_value_refused(self):
        self.publish(1, {"siwdash/collector.py": "T\n"}, extra={"only": "pc-main"})
        self.assertIn("other PCs", self.apply()["skip"])


class ReviewFixes(Fixture):
    def test_allowed_paths_still_work(self):
        self.publish(1, {"siwdash/web/i18n.js": "x\n", "siwdash/web/app.css": "y\n", "siwdash/sub/__init__.py": "z\n"})
        self.assertEqual(self.apply()["applied"], 1)

    def test_interrupted_swap_is_undone_at_once(self):
        self.publish(1, {"siwdash/collector.py": "HALF\n"})
        self.apply()
        st = hotguard.load(self.app)
        st["swapped"] = False                      # as if power was cut in the middle of the swap
        hotguard.save(self.app, st)
        self.assertEqual(hotguard.on_boot(self.app), "rolled_back")
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")

    def test_busy_miner_job_blocks_apply(self):
        import threading
        self.publish(1, {"siwdash/collector.py": "NEW\n"})
        u = hotfix.HotUpdater({}, None, threading.Event(), app=self.app, busy=lambda: True)
        r = u.check_once()
        self.assertIn("miner job", r["skip"])
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")

    def test_watch_confirms_in_process_without_http(self):
        self.publish(1, {"siwdash/collector.py": "NEW\n"})
        self.apply()
        self.assertTrue(hotguard.watch(lambda: True, app=self.app, wait_s=0))
        self.assertFalse(hotguard.load(self.app)["pending"])

    def test_watch_does_not_confirm_when_never_ready(self):
        self.publish(1, {"siwdash/collector.py": "NEW\n"})
        self.apply()
        import unittest.mock as m
        with m.patch.object(hotguard.time, "sleep", lambda s: None):
            self.assertFalse(hotguard.watch(lambda: False, app=self.app, wait_s=0, tries=2))
        self.assertTrue(hotguard.load(self.app)["pending"])


class ReportLog(unittest.TestCase):
    def test_miner_lines_scrubbed_and_only_when_not_mining(self):
        from siwdash import report
        line = ("Error: /home/usernancy/.x/chain.redb exists; peer 13.228.247.215:40201 "
                "sivf1ahjyuzsqqq si1pant7whzrl9x04phkaqcmhuwlhs3r0z a58323fabfb873fc70a7402dd48ff23c9cca3e88186fc859ba4b90b033ea405f")
        snap = {"status": {"phase": "stopped"}, "miner_tail": ["a", "b", line]}
        log = report.build(snap, "id", [])["diag"]["log"]
        self.assertEqual(len(log), 3)
        for secret in ("usernancy", "13.228.247.215", "sivf1", "si1pant", "a58323fa"):
            self.assertNotIn(secret, log[2])
        self.assertIn("chain.redb exists", log[2])
        snap["status"]["phase"] = "mining"
        self.assertIsNone(report.build(snap, "id", [])["diag"]["log"])


class BootGuard(Fixture):
    def test_rolls_back_after_failed_boots(self):
        self.publish(1, {"siwdash/collector.py": "BROKEN\n", "siwdash/newmod.py": "N\n"})
        self.apply()
        for _ in range(hotguard.MAX_BOOTS):
            self.assertEqual(hotguard.on_boot(self.app), "trying")
        self.assertEqual(hotguard.on_boot(self.app), "rolled_back")
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")
        self.assertFalse(os.path.exists(os.path.join(self.app, "siwdash", "newmod.py")))
        st = hotguard.load(self.app)
        self.assertEqual((st["patch"], st["pending"], st["bad"]), (0, False, [1]))
        self.assertEqual(hotguard.effective_version(self.app, "1.1.6"), "1.1.6")

    def test_confirm_keeps_patch(self):
        self.publish(1, {"siwdash/collector.py": "GOOD\n"})
        self.apply()
        hotguard.on_boot(self.app)
        hotguard.confirm(self.app)
        for _ in range(5):
            self.assertEqual(hotguard.on_boot(self.app), "ok")
        self.assertEqual(self.read("siwdash/collector.py"), "GOOD\n")

    def test_second_patch_rollback_returns_to_first(self):
        self.publish(1, {"siwdash/collector.py": "P1\n"})
        self.apply()
        hotguard.confirm(self.app)
        self.publish(2, {"siwdash/collector.py": "P2 BROKEN\n"})
        self.apply()
        for _ in range(hotguard.MAX_BOOTS + 1):
            hotguard.on_boot(self.app)
        self.assertEqual(self.read("siwdash/collector.py"), "P1\n")
        self.assertEqual(hotguard.load(self.app)["patch"], 1)

    def test_new_installer_resets_state(self):
        self.publish(1, {"siwdash/collector.py": "P1\n"})
        self.apply()
        hotguard.confirm(self.app)
        self.write("siwdash/__init__.py", '__version__ = "1.1.7"\n')   # the app installed a new full version
        self.assertEqual(hotguard.on_boot(self.app), "ok")
        self.assertEqual(hotguard.effective_version(self.app, "1.1.7"), "1.1.7")
        self.assertEqual(hotguard.load(self.app)["patch"], 0)

    def test_no_state_is_ok(self):
        self.assertEqual(hotguard.on_boot(self.app), "ok")
        self.assertEqual(hotguard.effective_version(self.app, "1.1.6"), "1.1.6")


if __name__ == "__main__":
    unittest.main()


class ArchiveBlockEvents(unittest.TestCase):
    def test_copies_new_and_grown_files_only_within_cap(self):
        from siwdash.collector import archive_block_events
        d = tempfile.mkdtemp()
        try:
            src, dst = os.path.join(d, "node"), os.path.join(d, "arch")
            os.makedirs(src)
            open(os.path.join(src, "native-block-events-1.jsonl"), "w").write("a\n")
            open(os.path.join(src, "other.json"), "w").write("x")
            self.assertEqual(archive_block_events(src, dst), 1)
            self.assertEqual(archive_block_events(src, dst), 0)          # unchanged: no copy
            open(os.path.join(src, "native-block-events-1.jsonl"), "a").write("b\n")
            self.assertEqual(archive_block_events(src, dst), 1)          # grew: copied again
            self.assertEqual(sorted(os.listdir(dst)), ["native-block-events-1.jsonl"])
            open(os.path.join(src, "native-block-events-2.jsonl"), "w").write("c" * 100)
            self.assertEqual(archive_block_events(src, dst, max_bytes=50), 0)   # over the cap: skipped
            os.remove(os.path.join(src, "native-block-events-1.jsonl"))
            self.assertTrue(os.path.exists(os.path.join(dst, "native-block-events-1.jsonl")))   # kept after the node deletes it
        finally:
            shutil.rmtree(d, ignore_errors=True)


class LocalFolderTests(Fixture):
    """1.1.7: the owner's PC is updated from a folder on her desktop first (signed the same way), then published."""

    def make_local(self, patch, files, sign_with=None, tamper=None, commit="d" * 40):
        folder = os.path.join(self.tmp, "面板更新")
        man = {"base": "1.1.6", "patch": patch, "commit": commit, "only": ["pc-main"],
               "files": {rel: hashlib.sha256(data.encode()).hexdigest() for rel, data in files.items()}}
        raw = json.dumps(man).encode()
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, "hotfix-manifest.json"), "wb").write(raw)
        open(os.path.join(folder, "hotfix-manifest.json.sig"), "w").write(base64.b64encode((sign_with or self.key).sign(raw)).decode())
        for rel, data in files.items():
            p = os.path.join(folder, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w").write((tamper or {}).get(rel, data))
        return folder

    def apply_local(self, folder):
        return hotfix.check_and_apply(self.app, pubkey_b64=self.pub, version="1.1.6", install_id="pc-main", local=folder)

    def test_signed_local_patch_is_applied(self):
        d = self.make_local(4, {"siwdash/collector.py": "LOCAL = 4\n", "siwdash/wintemp/__init__.py": "X = 1\n"})
        self.assertEqual(self.apply_local(d)["applied"], 4)
        self.assertEqual(self.read("siwdash/collector.py"), "LOCAL = 4\n")
        self.assertEqual(hotguard.effective_version(self.app, "1.1.6"), "1.1.6.4")

    def test_unsigned_or_changed_files_are_refused(self):
        other, _ = _keypair()
        d = self.make_local(4, {"siwdash/collector.py": "LOCAL = 4\n"}, sign_with=other)
        self.assertIn("signature", self.apply_local(d)["skip"])
        d = self.make_local(5, {"siwdash/collector.py": "LOCAL = 5\n"}, tamper={"siwdash/collector.py": "EVIL\n"})
        self.assertIn("sha256 mismatch", self.apply_local(d)["skip"])
        self.assertEqual(self.read("siwdash/collector.py"), "OLD = 1\n")

    def test_no_file_outside_the_folder_is_read(self):
        d = self.make_local(4, {"siwdash/collector.py": "LOCAL = 4\n"})
        fetch = hotfix._local_fetch(d)
        with self.assertRaises(OSError):
            fetch(os.path.join(d, "..", "app", "siwdash", "__init__.py"), 1000)


class LocalLoopTests(LocalFolderTests):
    def updater(self):
        import threading
        u = hotfix.HotUpdater({}, None, threading.Event(), app=self.app, install_id=lambda: "pc-main")
        return u

    def test_a_half_copied_folder_is_tried_again(self):
        # audit: the manifest arrived before the files, failed once and was never tried again
        d = self.make_local(4, {"siwdash/collector.py": "LOCAL = 4\n"})
        os.remove(os.path.join(d, "siwdash", "collector.py"))
        u = self.updater()
        calls = []
        orig = hotfix.check_and_apply

        def fake(app, **kw):
            kw["pubkey_b64"], kw["version"] = self.pub, "1.1.6"
            r = orig(app, **kw)
            calls.append(r)
            if len(calls) == 1:
                open(os.path.join(d, "siwdash", "collector.py"), "w").write("LOCAL = 4\n")   # copy finishes
            if r.get("applied"):
                u.stop_evt.set()
            return r
        with mock.patch.object(hotfix, "check_and_apply", side_effect=fake), \
             mock.patch.object(hotfix, "local_dirs", return_value=[d]), \
             mock.patch.object(hotfix, "LOCAL_POLL_S", 0.01), \
             mock.patch.object(hotfix, "restart_self", lambda: None):
            u.local_loop()
        self.assertIn("error", calls[0])
        self.assertEqual(calls[-1].get("applied"), 4)
        self.assertEqual(self.read("siwdash/collector.py"), "LOCAL = 4\n")

    def test_a_final_answer_is_not_repeated(self):
        self.assertTrue(hotfix._final({"skip": "patch 3 not newer than 3"}))
        self.assertTrue(hotfix._final({"skip": "signature does not match the owner's key"}))
        self.assertFalse(hotfix._final({"skip": "a miner job is running; checking later"}))
        self.assertFalse(hotfix._final({"skip": "patch 2 still pending confirmation"}))
        self.assertFalse(hotfix._final({"error": "download: FileNotFoundError"}))
        self.assertFalse(hotfix._final({"skip": "sha256 mismatch: siwdash/x.py"}))

    def test_percent_in_the_folder_name(self):
        folder = os.path.join(self.tmp, "a%cb")
        os.rename(self.make_local(4, {"siwdash/collector.py": "LOCAL = 4\n"}), folder)
        self.assertEqual(self.apply_local(folder)["applied"], 4)

    def test_applies_are_serialised(self):
        self.assertTrue(hasattr(hotfix.APPLY_LOCK, "acquire"))
        import inspect
        self.assertIn("with APPLY_LOCK", inspect.getsource(hotfix.HotUpdater.check_once))
