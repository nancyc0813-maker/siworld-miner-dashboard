#!/usr/bin/env python3
"""Pack the dashboard payload the Windows app installs inside WSL (desktop/src-tauri/payload/dashboard.tar.gz).
Everything in it runs on Linux, so text files are written with LF line endings whatever the checkout has
(a Windows checkout can have CRLF, and "pipefail\\r" then breaks install.sh). Pure Python, so it behaves the
same in Git Bash, PowerShell, Linux and macOS. Refuses to write a payload that still has a CR in a script."""
import gzip, io, os, sys, tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "desktop", "src-tauri", "payload", "dashboard.tar.gz")
ITEMS = ["siwdash", "scripts", "config.example.json", "LICENSE", "README.md", "windows/siworld-dashboard.ico"]
TEXT = (".sh", ".py", ".json", ".md", ".html", ".css", ".js", ".txt", ".service", ".toml", ".cfg", ".ini")
MTIME = 1767225600  # 2026-01-01T00:00Z, for reproducible archives


def files():
    for item in ITEMS:
        p = os.path.join(ROOT, item)
        if os.path.isfile(p):
            yield item
            continue
        for d, dirs, names in os.walk(p):
            dirs[:] = sorted(x for x in dirs if x != "__pycache__")
            for n in sorted(names):
                if not n.endswith(".pyc"):
                    yield os.path.relpath(os.path.join(d, n), ROOT).replace(os.sep, "/")


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=MTIME) as gz, tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for rel in sorted(set(files())):
            data = open(os.path.join(ROOT, rel), "rb").read()
            if rel.endswith(TEXT) or os.path.basename(rel) == "LICENSE":
                data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            ti = tarfile.TarInfo(rel)
            ti.size, ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = len(data), MTIME, 0, 0, "", ""
            ti.mode = 0o755 if rel.endswith(".sh") else 0o644
            tar.addfile(ti, io.BytesIO(data))
    blob = buf.getvalue()
    # self-check on the bytes we are about to write
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as t:
        names = t.getnames()
        bad = [n for n in names if n.endswith((".sh", ".py")) and b"\r" in t.extractfile(n).read()]
    if bad or "scripts/install.sh" not in names:
        sys.exit(f"payload check failed: CR in {bad}, install.sh present: {'scripts/install.sh' in names}")
    open(OUT, "wb").write(blob)
    print(f"payload: {os.path.relpath(OUT, ROOT)} ({len(blob)} bytes, {len(names)} files, scripts LF only)")


if __name__ == "__main__":
    main()
