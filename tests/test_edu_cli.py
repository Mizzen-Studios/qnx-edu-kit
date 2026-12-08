"""CLI preparation checks; no SDK, systemd scope, or guest started."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("edu_cli", ROOT / "tools/edu.py")
edu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(edu)


class EduCLI(unittest.TestCase):
    def test_local_image_recipe_and_stock_layout(self):
        def build(_env, cwd, command):
            self.assertEqual(command[:5], ["mkqnximage", "--type=qemu", "--arch=x86_64",
                                           "--ram=512M", "--cpu=1"])
            self.assertEqual((cwd / "local/snippets/qemu_options.edu").read_text(), "-device edu\n")
            (cwd / "output/build").mkdir(parents=True)
            for name in ("ifs.bin", "disk-qemu", "disk-qemu.vmdk", "build/qemu_options"):
                (cwd / "output" / name).write_text(name)
            (cwd / "local/options").write_text("local options")

        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            with patch.object(sys, "argv", ["edu.py", "--work", temp, "image"]), \
                 patch.dict(os.environ, {"EDU_SDP_ENV": "/mock/sdp-env"}, clear=True), \
                 patch.object(edu, "doctor"), patch.object(edu, "sdk", side_effect=build):
                self.assertEqual(edu.main(), 0)
            hashes = json.loads((work / "image.json").read_text())
            self.assertEqual(set(hashes), set(edu.stock.PINS))
            for name, sha in hashes.items():
                self.assertEqual(edu.lab.sha(work / "stock" / name), sha)

    def test_local_adapter_rejects_relative_driver(self):
        with patch.object(sys, "argv", ["edu.py", "--adapter", "relative", "doctor"]):
            with self.assertRaisesRegex(ValueError, "absolute"):
                edu.main()
