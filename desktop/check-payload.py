#!/usr/bin/env python3
"""Release gate: open the built Windows app, find the dashboard payload it carries, and fail if any
script in it has a CR (CRLF line endings break install.sh inside WSL: "pipefail\\r") or if
install.sh / wsl-start.sh are missing. Usage: check-payload.py <app.exe>"""
import gzip, io, sys, tarfile

data = open(sys.argv[1], "rb").read()
i = data.find(b"\x1f\x8b\x08")
while i >= 0:
    try:
        tf = tarfile.open(fileobj=io.BytesIO(data[i:]), mode="r:gz")
        names = tf.getnames()
    except Exception:
        i = data.find(b"\x1f\x8b\x08", i + 1)
        continue
    if "scripts/install.sh" not in names:
        i = data.find(b"\x1f\x8b\x08", i + 1)
        continue
    bad = [n for n in names if n.endswith((".sh", ".py")) and b"\r" in tf.extractfile(n).read()]
    need = [n for n in ("scripts/install.sh", "scripts/wsl-start.sh") if n not in names]
    print(f"payload: {len(names)} entries, scripts with CR: {bad or 'none'}, missing: {need or 'none'}")
    sys.exit(1 if bad or need else 0)
print("no dashboard payload found in", sys.argv[1])
sys.exit(1)
