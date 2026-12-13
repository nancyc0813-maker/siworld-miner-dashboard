#!/usr/bin/env python3
"""Staged rollout for a desktop release ("owner's PC first, then everyone").

Writes the ROLLOUT file into a release folder and puts its SHA-256 into that folder's SHA256SUMS. The app trusts
ROLLOUT only through that line, so SHA256SUMS must be signed again afterwards (SHA256SUMS.sig, on the owner's PC,
as for every release). This script never reads or touches any key.

  python3 desktop/make-rollout.py DIST --version 2.0.4 --only 1a2b3c4d [--only ...] [--everyone-after 2026-12-20T12:00:00Z]
  python3 desktop/make-rollout.py DIST --version 2.0.4 --only 1a2b3c4d --everyone-in-hours 48
  python3 desktop/make-rollout.py DIST --everyone          # remove the rollout: the release is for every PC

An install id is the 8 characters shown on the app's status screen ("這台電腦有在挖嗎？"), or the full 32.
Then upload ROLLOUT, SHA256SUMS and the new SHA256SUMS.sig to the release (replace the old ones).
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

ROLLOUT = "ROLLOUT"


def _sums_without_rollout(text):
    return [l for l in text.splitlines() if not (len(l.split()) >= 2 and l.split()[1].lstrip("*") == ROLLOUT)]


def make(dist, version=None, only=(), everyone_after=None, everyone=False):
    sums_path = os.path.join(dist, "SHA256SUMS")
    with open(sums_path, encoding="utf-8") as f:
        lines = _sums_without_rollout(f.read())
    ro_path = os.path.join(dist, ROLLOUT)
    if everyone:
        if os.path.exists(ro_path):
            os.remove(ro_path)
        body = None
    else:
        if not (version and re.fullmatch(r"\d+(\.\d+)*", version)):
            raise ValueError("--version must look like 2.0.4")
        if not any("SIWORLD-Miner_%s_" % version in l for l in lines):
            raise ValueError("SHA256SUMS has no installer of version %s" % version)
        ids = []
        for i in only:
            i = i.strip().lower()
            if not re.fullmatch(r"[0-9a-f]{8,32}", i):
                raise ValueError("install id must be 8 to 32 hex characters: %r" % i)
            ids.append(i)
        if not ids and everyone_after is None:
            raise ValueError("give --only and/or a time; use --everyone to release to every PC")
        doc = {"version": version, "only": ids}
        if everyone_after is not None:
            doc["everyone_after"] = int(everyone_after)
        body = (json.dumps(doc, indent=1) + "\n").encode("utf-8")
        with open(ro_path, "wb") as f:
            f.write(body)
        lines.append("%s  %s" % (hashlib.sha256(body).hexdigest(), ROLLOUT))
    with open(sums_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return body


def _utc_seconds(s):
    d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError("--everyone-after needs a time zone, e.g. 2026-12-20T12:00:00Z or +08:00")
    return int(d.timestamp())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dist")
    ap.add_argument("--version")
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--everyone-after")
    ap.add_argument("--everyone-in-hours", type=float)
    ap.add_argument("--everyone", action="store_true")
    a = ap.parse_args(argv)
    after = None
    if a.everyone_after:
        after = _utc_seconds(a.everyone_after)
    elif a.everyone_in_hours is not None:
        after = int(datetime.datetime.now(datetime.timezone.utc).timestamp() + a.everyone_in_hours * 3600)
    try:
        body = make(a.dist, a.version, a.only, after, a.everyone)
    except ValueError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    print(body.decode() if body else "rollout removed: the release is for every PC")
    print("Now sign SHA256SUMS again (SHA256SUMS.sig) and upload ROLLOUT, SHA256SUMS and SHA256SUMS.sig to the release.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
