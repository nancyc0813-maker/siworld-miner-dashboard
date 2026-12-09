"""install.sh when siworld.io cannot be reached: a dashboard update keeps the installed miner and goes on;
a first install (no miner yet) and a miner-only update still stop with a clear error."""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
INSTALL = os.path.join(ROOT, "scripts", "install.sh")


def run(with_miner, extra=None):
    home = tempfile.mkdtemp()
    try:
        if with_miner:
            os.makedirs(os.path.join(home, ".local", "bin"))
            m = os.path.join(home, ".local", "bin", "siworld-miner")
            with open(m, "w") as f:
                f.write("#!/bin/sh\necho 'siworld-miner 0.1.1'\n")
            os.chmod(m, 0o755)
        env = {"HOME": home, "PATH": os.environ["PATH"], "SIWDASH_CHECK": "1",
               "SIWDASH_SITE": "https://127.0.0.1:9"}   # nothing listens there: same as siworld.io unreachable
        env.update(extra or {})
        cmd = ["bash", INSTALL]
        if os.geteuid() == 0:   # install.sh refuses root: run it as an unprivileged user (CI already is one)
            if not shutil.which("setpriv"):
                raise unittest.SkipTest("running as root without setpriv")
            for d, _, fs in os.walk(home):
                for x in [d] + [os.path.join(d, f) for f in fs]:
                    os.chown(x, 65534, 65534)
            cmd = ["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups"] + cmd
        p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout + p.stderr
    finally:
        shutil.rmtree(home, ignore_errors=True)


class OfflineInstallTests(unittest.TestCase):
    def test_update_keeps_installed_miner_and_continues(self):
        code, out = run(with_miner=True)
        self.assertEqual(code, 0, out)
        self.assertIn("keeping the installed miner", out)
        self.assertIn("would install the dashboard", out)

    def test_first_install_without_miner_still_stops(self):
        code, out = run(with_miner=False)
        self.assertNotEqual(code, 0, out)
        self.assertIn("cannot reach", out)

    def test_miner_only_update_still_reports_the_failure(self):
        code, out = run(with_miner=True, extra={"SIWDASH_MINER_ONLY": "1"})
        self.assertNotEqual(code, 0, out)
        self.assertIn("cannot reach", out)


if __name__ == "__main__":
    unittest.main()
