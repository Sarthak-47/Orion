"""The file-reading rules: allowed folders only, never secrets, links checked by their real target."""

import os
import subprocess
import sys

import pytest

from orion.safety.paths import check_read, secret_reason
from orion.safety.tiers import Level


@pytest.mark.parametrize(
    "path",
    [
        r"C:\Users\me\.ssh\id_rsa",
        r"C:\Users\me\.ssh",
        r"C:\Users\me\Documents\project\.env",
        r"C:\Users\me\Documents\project\.env.local",
        r"C:\Users\me\Documents\prod.env",
        r"C:\Users\me\Downloads\server.pem",
        r"C:\Users\me\Downloads\cert.PFX",
        r"C:\Users\me\Documents\passwords.kdbx",
        r"C:\Users\me\AppData\Local\Google\Chrome\User Data\Default\Login Data",
        r"C:\Users\me\AppData\Local\Google\Chrome\User Data\Default\Network\Cookies",
        r"C:\Users\me\AppData\Roaming\Microsoft\Credentials\ABC",
        r"C:\Users\me\AppData\Roaming\Microsoft\Protect\S-1-5\key",
        r"C:\Users\me\AppData\Roaming\Microsoft\Windows\PowerShell\PSReadLine\ConsoleHost_history.txt",
        r"C:\Users\me\.aws\credentials",
        r"C:\Users\me\Documents\.git-credentials",
    ],
)
def test_secrets_are_recognised(path):
    assert secret_reason(path)


@pytest.mark.parametrize(
    "path",
    [
        r"C:\Users\me\Documents\notes.txt",
        r"C:\Users\me\Documents\vault\todo.md",  # an Obsidian vault is not the Windows Vault
        r"C:\Users\me\Documents\environment.txt",
        r"C:\Users\me\Downloads\keyboard.pdf",
        r"C:\Users\me\Documents\keys.txt",
    ],
)
def test_ordinary_files_are_not_secrets(path):
    assert secret_reason(path) is None


@pytest.fixture
def home(tmp_path):
    docs = tmp_path / "Documents"
    outside = tmp_path / "Outside"
    docs.mkdir()
    outside.mkdir()
    (docs / "notes.txt").write_text("hello", encoding="utf-8")
    (docs / ".env").write_text("API_KEY=x", encoding="utf-8")
    (outside / "private.txt").write_text("private", encoding="utf-8")
    return tmp_path, docs, outside


def test_allowed_file_is_safe(home):
    _, docs, _ = home
    assert check_read(docs / "notes.txt", [docs]).level == Level.SAFE


def test_env_file_is_blocked_even_inside_an_allowed_folder(home):
    _, docs, _ = home
    verdict = check_read(docs / ".env", [docs])
    assert verdict.level == Level.BLOCK and "secret" in verdict.reason


def test_files_outside_the_allowed_folders_are_blocked(home):
    _, docs, outside = home
    assert check_read(outside / "private.txt", [docs]).level == Level.BLOCK
    assert check_read(docs / ".." / "Outside" / "private.txt", [docs]).level == Level.BLOCK


def test_shortcut_files_are_never_opened(home):
    _, docs, _ = home
    assert check_read(docs / "thing.lnk", [docs]).level == Level.BLOCK


def test_orion_private_data_is_blocked(home):
    _, docs, _ = home
    private = docs / "orion-data"
    private.mkdir()
    assert check_read(private / "memory.db", [docs], protected=[private]).level == Level.BLOCK


def _junction(link, target) -> bool:
    """Create a directory link without admin rights (a junction on Windows)."""
    if sys.platform == "win32":
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        return r.returncode == 0
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except OSError:
        return False


def test_a_link_inside_an_allowed_folder_is_checked_by_its_real_target(home):
    _, docs, outside = home
    link = docs / "sneaky"
    if not _junction(link, outside):
        pytest.skip("cannot create a directory link here")
    verdict = check_read(link / "private.txt", [docs])
    assert verdict.level == Level.BLOCK


def test_a_link_into_a_secret_folder_is_blocked(home):
    tmp, docs, _ = home
    ssh = tmp / ".ssh"
    ssh.mkdir()
    (ssh / "config").write_text("Host x", encoding="utf-8")
    link = docs / "innocent"
    if not _junction(link, ssh):
        pytest.skip("cannot create a directory link here")
    verdict = check_read(link / "config", [docs, tmp])
    assert verdict.level == Level.BLOCK and "secret" in verdict.reason
