import subprocess
import sys

import pytest
from conftest import REPO

from .test_cli import REAL_FILES


@pytest.mark.parametrize("extra", [[], ["python-fastapi"]])
def test_init_py(tmp_path, extra):
    target = tmp_path / "proj"
    result = subprocess.run(
        [sys.executable, "-X", "utf8", str(REPO / "init.py"), *extra, str(target)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for rel in REAL_FILES:
        assert (target / rel).is_file(), rel


def test_init_py_list():
    result = subprocess.run(
        [sys.executable, "-X", "utf8", str(REPO / "init.py"), "--list"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0
    assert "python-fastapi" in result.stdout
