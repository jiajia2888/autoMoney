"""Build the standalone Windows helper without personal data or browser profiles."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def build():
    target = ROOT / "runtime/login-helper"
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed", "--name", "JiliuLogin",
               "--distpath", str(target), "--workpath", str(ROOT / ".cache/login-helper/build"), "--specpath", str(ROOT / ".cache/login-helper"),
               "--paths", str(ROOT), "--collect-all", "playwright", "--exclude-module", "pytest", "--exclude-module", "numpy", "--exclude-module", "pandas"]
    for platform in ("xhs", "douyin", "kuaishou"):
        command += ["--hidden-import", "app." + platform + ".browser"]
    subprocess.run(command + [str(ROOT / "client/login_helper.py")], cwd=ROOT, check=True)
    path = target / "JiliuLogin.exe"
    manifest = {"version": "1.0.0", "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "size": path.stat().st_size}
    path.with_suffix(".json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest))


if __name__ == "__main__":
    build()
