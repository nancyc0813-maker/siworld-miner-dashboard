"""Run the OFFICIAL SIWORLD web wallet locally, offline, in the user's own browser.

This module never generates keys and contains no wallet/crypto code of its own.
It only (1) downloads the unmodified static files of https://siworld.io/wallet.html
(GPL-3.0-only, (c) the SIWORLD authors) and verifies their published SRI hashes, and
(2) serves them on a SEPARATE loopback port with a CSP that forbids every network request
(connect-src 'self'), so recovery words and keys can never leave the machine.

The dashboard process never reads the wallet's storage and never sees recovery words:
generation, the 3-word paper-backup check, the password and the encrypted
`.siwallet` backup export all happen inside the official page, in the browser.
The only thing that comes back to the dashboard is the PUBLIC sivf1 address that the
user pastes into the setup wizard.
"""
import base64
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ORIGIN = "https://siworld.io"
PAGE = "wallet.html"
MAX_FILE = 8 * 1024 * 1024
# Online (network + payment-proof) engines are NOT downloaded: this dashboard has no send/sign/sync feature.
SKIP = ("assets/wallet-online-engine.js", "assets/wallet-public-chain.js")
# Same policy as the official site, minus the wallet-api hosts: nothing can leave this machine.
CSP = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data: blob:; "
       "font-src 'self'; connect-src 'self'; worker-src blob:; object-src 'none'; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")
ASSET_RE = re.compile(r"^assets/[A-Za-z0-9._-]+$")
# siworld.io now serves content-hashed names (assets/wallet-bundle.<sha256>.js); compare on the base name.
HASH_RE = re.compile(r"\.[0-9a-f]{16,64}(?=\.[A-Za-z0-9]+$)")


def base_name(p):
    return HASH_RE.sub("", p)
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml", ".woff2": "font/woff2", ".woff": "font/woff", ".png": "image/png", ".ico": "image/x-icon",
         ".json": "application/json", ".wasm": "application/wasm"}


def sri(data, alg="sha384"):
    return "%s-%s" % (alg, base64.b64encode(hashlib.new(alg, data).digest()).decode())


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "siworld-miner-dashboard/wallet-fetch"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec - fixed https origin
        data = r.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise ValueError("file too large: " + url)
    return data


def discover(html, bundle):
    """Local asset paths referenced by the page and by its bundle (no wallet logic is read, only file names)."""
    refs = set(re.findall(r'(?:href|src)="(assets/[A-Za-z0-9._-]+)"', html))
    refs |= set(re.findall(r"['\"](assets/[A-Za-z0-9._-]+\.js)['\"]", bundle or ""))
    return sorted(r for r in refs if ASSET_RE.match(r) and base_name(r) not in SKIP)


def fetch_official(dest, fetch=_get, log=lambda m: None):
    """Download + verify into `dest` (atomic swap). Raises on any hash mismatch."""
    html_b = fetch(ORIGIN + "/" + PAGE)
    html = html_b.decode("utf-8")
    want = {}  # path -> expected SRI from the page itself
    for tag in re.findall(r"<(?:link|script)\b[^>]*>", html):
        m_src = re.search(r'(?:href|src)="(assets/[A-Za-z0-9._-]+)"', tag)
        m_int = re.search(r'integrity="([^"]+)"', tag)
        if m_src and m_int:
            want[m_src.group(1)] = m_int.group(1)
    bundle_path = next((p for p in want if base_name(p) == "assets/wallet-bundle.js"), None)
    if not bundle_path:
        raise ValueError("unexpected wallet page layout (no wallet-bundle.js)")
    files = {}
    bundle = fetch(ORIGIN + "/" + bundle_path)
    if sri(bundle) != want[bundle_path]:
        raise ValueError("SRI mismatch: " + bundle_path)
    files[bundle_path] = bundle
    for p in discover(html, bundle.decode("utf-8", "replace")):
        if p in files:
            continue
        files[p] = fetch(ORIGIN + "/" + p)
        if p in want and sri(files[p]) != want[p]:
            raise ValueError("SRI mismatch: " + p)
    # the bundle pins its own engine hash and re-checks it at runtime; verify here too
    m = re.search(r'ENGINE_INTEGRITY\s*=\s*"(sha384-[A-Za-z0-9+/=]+)"', bundle.decode("utf-8", "replace"))
    eng = next((d for p, d in files.items() if base_name(p) == "assets/wallet-engine.js"), None)
    if m and eng is not None and sri(eng) != m.group(1):
        raise ValueError("SRI mismatch: assets/wallet-engine.js")
    # stylesheets may pull fonts/images via url(...)
    for p in [p for p in list(files) if p.endswith(".css")]:
        for u in re.findall(r"url\(['\"]?(?!data:)([^'\")]+)['\"]?\)", files[p].decode("utf-8", "replace")):
            rel = os.path.normpath(os.path.join(os.path.dirname(p), u.split("?")[0].split("#")[0])).replace(os.sep, "/")
            if ASSET_RE.match(rel) and rel not in files:
                files[rel] = fetch(ORIGIN + "/" + rel)
    files[PAGE] = html_b
    parent = os.path.dirname(os.path.abspath(dest))
    os.makedirs(parent, mode=0o700, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".wallet-", dir=parent)
    for p, data in files.items():
        fp = os.path.join(tmp, p)
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        with open(fp, "wb") as f:
            f.write(data)
    meta = {"source": ORIGIN + "/" + PAGE, "fetched": int(time.time()), "license": "GPL-3.0-only (SIWORLD authors)",
            "files": {p: hashlib.sha256(d).hexdigest() for p, d in sorted(files.items())}}
    with open(os.path.join(tmp, "SOURCE.json"), "w") as f:
        json.dump(meta, f, indent=2)
    old = dest + ".old"
    if os.path.exists(dest):
        os.replace(dest, old)
    os.replace(tmp, dest)
    if os.path.exists(old):
        import shutil
        shutil.rmtree(old, ignore_errors=True)
    log("official wallet files: %d" % len(files))
    return meta


def available(dest):
    adir = os.path.join(dest, "assets")
    return os.path.isfile(os.path.join(dest, PAGE)) and os.path.isdir(adir) and any(
        base_name("assets/" + n) == "assets/wallet-bundle.js" for n in os.listdir(adir))


def make_handler(root, port):
    hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    class W(BaseHTTPRequestHandler):
        server_version = "siwdash-wallet"
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code, body=b"", ctype="text/plain", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host", "") not in hosts:
                return self._send(403, b"forbidden host")
            p = urllib.parse.urlparse(self.path).path.lstrip("/")
            if p in ("", "index.html"):
                p = PAGE
            if p != PAGE and not ASSET_RE.match(p):
                # nav links of the official page (mining, explorer, ...) open the real site
                if re.match(r"^[A-Za-z0-9_-]+\.html$", p):
                    return self._send(302, b"", extra={"Location": ORIGIN + "/" + p})
                return self._send(404, b"not found")
            fp = os.path.join(root, p)
            if not os.path.isfile(fp):
                return self._send(404, b"not found")
            with open(fp, "rb") as f:
                body = f.read()
            self._send(200, body, TYPES.get(os.path.splitext(p)[1], "application/octet-stream"))

        def do_POST(self):
            self._send(405, b"read-only")
    return W


class WalletServer:
    def __init__(self, cfg, root):
        self.root, self.port, self.httpd = root, int(cfg.get("wallet_port", 8788)), None
        self.lock = threading.Lock()

    def ensure(self):
        """Start the loopback-only static server if the official files are present."""
        with self.lock:
            if self.httpd or not available(self.root):
                return bool(self.httpd)
            try:
                self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), make_handler(self.root, self.port))
            except OSError:
                return False
            self.httpd.daemon_threads = True
            threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
            return True

    def state(self):
        up = bool(self.httpd)
        meta = {}
        try:
            with open(os.path.join(self.root, "SOURCE.json")) as f:
                meta = json.load(f)
        except (OSError, ValueError):
            pass
        return {"available": available(self.root), "serving": up, "url": "http://127.0.0.1:%d/" % self.port if up else None,
                "fetched": meta.get("fetched"), "official_url": ORIGIN + "/" + PAGE}
