"""在临时目录运行安装入口，不连接 Docker 或设备。"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from airmx_gateway.store import Store

ROOT = Path(__file__).resolve().parents[1]


class BootstrapTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("scripts/bootstrap.sh", "deploy/.env.example"):
            dest = self.root / name
            dest.parent.mkdir()
            shutil.copy(ROOT / name, dest)
        docker = self.root / "docker"
        docker.write_text(
            '#!/bin/sh\ncase "$*" in\n'
            '  "--version"|"compose version") echo "Docker version mock" ;;\n'
            '  *) exit 1 ;;\nesac\n'
        )
        docker.chmod(0o700)
        self.token = self.root / "secrets/admin_token"
        self.master = self.root / "secrets/master_key"
        self.env = self.root / "deploy/.env"

    def bootstrap(self):
        result = subprocess.run(
            ["./scripts/bootstrap.sh"], cwd=self.root, timeout=10,
            env={"PATH": f"{self.root}:{os.environ['PATH']}"},
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0)
        for path in (self.token, self.master, self.env):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for path in (self.token, self.master):
            self.assertFalse(path.read_bytes() in result.stdout + result.stderr)

    def test_first_run(self):
        self.bootstrap()
        token = self.token.read_text()
        self.assertTrue(len(token) == 32 and all(c in "0123456789abcdef" for c in token))
        self.assertTrue(f"AIRMX_BRIDGE_TOKEN={token}" in self.env.read_text().splitlines())
        store = Store(self.root / "gateway", self.master.read_bytes().strip())
        store.close()

    def test_rerun_preserves_secrets_and_custom_configuration(self):
        self.bootstrap()
        with self.env.open("a") as config:
            config.write("\n# local customization\n")
        before = {p: p.read_bytes() for p in (self.token, self.master, self.env)}
        self.bootstrap()
        for path, content in before.items():
            self.assertTrue(path.read_bytes() == content, path.name)
