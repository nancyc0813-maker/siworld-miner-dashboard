import base64
import hashlib
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from siwdash import wallet
from siwdash.miner import validate_address

GOOD = "sivf1" + ("abcdefg234567" * 157)[:2037]


class AddressTests(unittest.TestCase):
    def test_valid_shape(self):
        self.assertEqual(validate_address(GOOD), (True, "ok"))
        self.assertEqual(validate_address("  " + GOOD + "\n"), (True, "ok"))

    def test_rejects(self):
        self.assertEqual(validate_address(""), (False, "empty"))
        self.assertEqual(validate_address("si1pexample"), (False, "prefix"))
        self.assertEqual(validate_address(GOOD[:-1]), (False, "length"))
        self.assertEqual(validate_address(GOOD + "a"), (False, "length"))
        self.assertEqual(validate_address(GOOD.upper()), (False, "chars"))
        self.assertEqual(validate_address(GOOD[:-1] + "1"), (False, "chars"))
        self.assertEqual(validate_address("word " * 24), (False, "chars"))   # recovery words must never be accepted
        self.assertEqual(validate_address(GOOD[:50] + " " + GOOD[51:]), (False, "chars"))


def _sri(b):
    return "sha384-" + base64.b64encode(hashlib.sha384(b).digest()).decode()


class FakeSite:
    """Offline stand-in for siworld.io: a wallet page whose SRI hashes we control."""

    def __init__(self, tamper=None):
        bundle = b'const ENGINE_INTEGRITY="%s"; fetch("assets/wallet-engine.js"); fetch("assets/wallet-online-engine.js");' % b"@E@"
        engine = b"engine-bytes"
        self.files = {"assets/wallet-engine.js": engine, "assets/wallet-online-engine.js": b"X" * 100, "assets/wallet.css": b"body{background:url('f.woff2')}",
                      "assets/f.woff2": b"font"}
        bundle = bundle.replace(b"@E@", _sri(engine).encode())
        self.files["assets/wallet-bundle.js"] = bundle
        css_sri = _sri(self.files["assets/wallet.css"])
        self.html = ('<link rel="stylesheet" href="assets/wallet.css" integrity="%s"><script defer src="assets/wallet-bundle.js" integrity="%s"></script>'
                     % (css_sri, _sri(bundle))).encode()
        if tamper:
            self.files[tamper] = self.files[tamper] + b"!"

    def __call__(self, url, timeout=30):
        path = url.replace(wallet.ORIGIN + "/", "")
        if path == wallet.PAGE:
            return self.html
        return self.files[path]


class WalletTests(unittest.TestCase):
    def test_fetch_verifies_and_skips_online_engines(self):
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "w")
            meta = wallet.fetch_official(dest, fetch=FakeSite())
            self.assertTrue(wallet.available(dest))
            self.assertIn("assets/wallet-engine.js", meta["files"])
            self.assertIn("assets/f.woff2", meta["files"])
            self.assertNotIn("assets/wallet-online-engine.js", meta["files"])  # no network/payment engine

    def test_tampered_files_refused(self):
        for bad in ("assets/wallet-bundle.js", "assets/wallet.css"):
            with tempfile.TemporaryDirectory() as d:
                site = FakeSite()
                site.files[bad] = site.files[bad] + b"x"
                with self.assertRaises(ValueError):
                    wallet.fetch_official(os.path.join(d, "w"), fetch=site)
                self.assertFalse(os.path.exists(os.path.join(d, "w")))

    def test_engine_hash_pinned_in_bundle(self):
        with tempfile.TemporaryDirectory() as d:
            site = FakeSite()
            site.files["assets/wallet-engine.js"] += b"!"
            with self.assertRaises(ValueError):
                wallet.fetch_official(os.path.join(d, "w"), fetch=site)

    def test_server_csp_blocks_network_and_is_loopback_only(self):
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "w")
            wallet.fetch_official(dest, fetch=FakeSite())
            ws = wallet.WalletServer({"wallet_port": 18788}, dest)
            self.assertTrue(ws.ensure())
            try:
                r = urllib.request.urlopen("http://127.0.0.1:18788/")
                csp = r.headers["Content-Security-Policy"]
                self.assertIn("connect-src 'self'", csp)
                self.assertNotIn("https:", csp)
                self.assertNotIn("siworld.io", csp)
                self.assertEqual(r.headers["Cache-Control"], "no-store")
                self.assertEqual(ws.httpd.server_address[0], "127.0.0.1")
                # path traversal and foreign hosts are refused
                for path in ("/../etc/passwd", "/assets/../SOURCE.json", "/SOURCE.json"):
                    with self.assertRaises(urllib.error.HTTPError):
                        urllib.request.urlopen("http://127.0.0.1:18788" + path)
                req = urllib.request.Request("http://127.0.0.1:18788/", headers={"Host": "evil.example"})
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(req)
                self.assertEqual(cm.exception.code, 403)
            finally:
                ws.httpd.shutdown(); ws.httpd.server_close()

    def test_no_wallet_code_paths_in_dashboard_python(self):
        """The dashboard backend must contain no key/seed/sign/transfer functionality."""
        import glob
        root = os.path.dirname(wallet.__file__)
        banned = ("import bip39", "mnemonic(", "generate_seed", "sign_transaction", "send_transaction", "private_key", "hdwallet")
        for f in glob.glob(os.path.join(root, "*.py")):
            txt = open(f, encoding="utf-8").read().lower()
            for b in banned:
                self.assertNotIn(b, txt, f)

if __name__ == "__main__":
    unittest.main()
