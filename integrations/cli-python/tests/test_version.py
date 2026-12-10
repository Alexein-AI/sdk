"""The version `--version` and `connect` print is the package's own."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from alexein_cli import __version__, main

PYPROJECT = Path(__file__).parent.parent / "pyproject.toml"


def test_keeps_the_version_in_step_with_pyproject() -> None:
    assert __version__ == tomllib.loads(PYPROJECT.read_text())["project"]["version"]


def test_says_the_packages_own_version_with_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as done:
        main(["--version"])
    assert done.value.code == 0
    version = tomllib.loads(PYPROJECT.read_text())["project"]["version"]
    assert capsys.readouterr().out == f"alexein-cli {version}\n"
