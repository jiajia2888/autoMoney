"""Check persistent Windows launcher settings without starting a live server."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


POWERSHELL = shutil.which("powershell.exe")
pytestmark = pytest.mark.skipif(not POWERSHELL, reason="Windows PowerShell launcher")
ROOT = Path(__file__).resolve().parents[1]


def load_settings(tmp_path, contents, *, inherited=None):
    config = tmp_path / ".env"
    config.write_text(contents, encoding="utf-8-sig")
    script = tmp_path / "check.ps1"
    script.write_text(
        "$ErrorActionPreference = 'Stop'\n"
        f". '{str(ROOT / 'scripts' / 'load_workbench_env.ps1').replace(chr(39), chr(39) * 2)}'\n"
        "Import-WorkbenchEnvironment -Path (Join-Path $PSScriptRoot '.env')\n"
        "@{token=$env:CHANNELS_ADMIN_TOKEN; browser=$env:XHS_BROWSER_EXECUTABLE; "
        "hosts=$env:CHANNELS_ALLOWED_HOSTS; database=$env:DATABASE_URL} | ConvertTo-Json -Compress\n",
        encoding="utf-8-sig",
    )
    environment = {
        name: value for name, value in os.environ.items()
        if name.upper() != "DATABASE_URL"
        and not name.upper().startswith(("CHANNELS_", "XHS_", "DOUYIN_", "KUAISHOU_", "BILIBILI_"))
    }
    environment.update(inherited or {})
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        env=environment, capture_output=True, text=True, timeout=20,
    )


def test_env_values_are_literal_and_support_quotes_spaces_and_equals(tmp_path):
    marker = tmp_path / "must-not-be-created.txt"
    literal_token = f"secret$([IO.File]::WriteAllText('{marker}', 'executed'))#=value"
    result = load_settings(
        tmp_path,
        "# comment\n\n"
        f'CHANNELS_ADMIN_TOKEN="{literal_token}"\n'
        'XHS_BROWSER_EXECUTABLE="C:\\Program Files\\Chrome\\chrome.exe"\n'
        "CHANNELS_ALLOWED_HOSTS = 127.0.0.1,localhost,203.0.113.10\n"
        "DATABASE_URL='sqlite:///data/test.db'\n",
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "token": literal_token,
        "browser": r"C:\Program Files\Chrome\chrome.exe",
        "hosts": "127.0.0.1,localhost,203.0.113.10",
        "database": "sqlite:///data/test.db",
    }
    assert not marker.exists()


def test_process_environment_overrides_dotenv(tmp_path):
    result = load_settings(
        tmp_path, "CHANNELS_ADMIN_TOKEN=from-file\n",
        inherited={"CHANNELS_ADMIN_TOKEN": "from-process"},
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["token"] == "from-process"


@pytest.mark.parametrize("contents", [
    "CHANNELS_ADMIN_TOKEN='unclosed-secret\n",
    "not-an-assignment-secret\n",
    "PATH=unsupported-secret\n",
])
def test_invalid_settings_fail_without_echoing_values(tmp_path, contents):
    result = load_settings(tmp_path, contents)
    assert result.returncode != 0
    assert "secret" not in result.stdout + result.stderr
