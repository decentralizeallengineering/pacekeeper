"""An update reaches people only under a new version number: pip and pipx keep what they have when the number is the same."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = {  # the file with the version: what is installed under it
    "pyproject.toml": ["pyproject.toml", "pacekeeper", "tickwise/tickwise"],
    "tickwise/pyproject.toml": ["tickwise/pyproject.toml"],
}


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def changed_since_version(repo, project, paths):
    """Installed files that differ from the commit that last set the version."""
    commit = git(repo, "log", "-1", "--format=%H", "-G", "^version = ", "--", project)
    return git(repo, "diff", "--name-only", commit, "HEAD", "--", *paths).splitlines()


@pytest.mark.parametrize("project", PACKAGES)
def test_a_changed_package_has_a_new_version(project):
    if not (ROOT / ".git").exists() or git(ROOT, "rev-parse", "--is-shallow-repository") == "true":
        pytest.skip("needs the full git history")
    changed = changed_since_version(ROOT, project, PACKAGES[project])
    assert not changed, f"raise the version in {project}: changed since the last one: {', '.join(changed)}"


def test_the_check_refuses_a_change_without_a_new_version(tmp_path):
    def commit(**files):
        for name, text in files.items():
            (tmp_path / name.replace("_", ".")).write_text(text)
        git(tmp_path, "add", ".")
        git(tmp_path, "-c", "user.name=Ann Example", "-c", "user.email=ann@example.invalid", "commit", "-q", "-m", "x")
        return changed_since_version(tmp_path, "pyproject.toml", ["pyproject.toml", "code.py"])
    git(tmp_path, "init", "-q")
    assert commit(pyproject_toml='version = "1"\n', code_py="a = 1\n") == []
    assert commit(README_md="only the page\n") == []
    assert commit(code_py="a = 2\n") == ["code.py"]
    assert commit(pyproject_toml='version = "2"\n') == []


def test_both_places_name_the_same_version():
    sys.path.insert(0, str(ROOT))
    import pacekeeper
    assert re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(), re.M)[1] == pacekeeper.__version__
