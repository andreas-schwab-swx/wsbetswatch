# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

"""
The ship-list guard: every repository file is accounted for in the deploy
manifests, mechanically.

Each environment list IS that environment's sparse-checkout list. A commit
that adds a module without its entry ships the consumers but not the
producer: Django fails on import and the deploy aborts. A rule only prose
enforces gets missed; this test makes it a suite failure instead.

The single source of the dev-only patterns is the sync script's
``DEV_ONLY`` block, of the environments its ``ENV_SCRIPTS``, and of each
environment's list and paths that environment's script (``ENV_LIST``,
``ENV_PATHS``) - parsed here, never duplicated. The guard runs where the
repository root with the register, the sync script and git is available
(the Mac checkout and the web container via ``/workspace``); the sparse
checkout of production ships neither, so the guard skips there.

The fix for any failure is the same and the messages say so: run
``./docker/scripts/mac/sync-files.sh`` and commit the lists with the change
(a gap the script cannot close, a file missing from one environment list
only, is edited in by hand).
"""

import re
import subprocess
import unittest
from pathlib import Path

from django.test import SimpleTestCase


_SYNC_SCRIPT = "docker/scripts/mac/sync-files.sh"
_DEV_LIST = "docker/config/stack/dev/dev-files.txt"
_FIX = "run ./docker/scripts/mac/sync-files.sh and commit the lists"


def _repo_root():
    """
    Find the checkout root holding git, the register and the sync script.

    The web container mounts it as ``/workspace`` beside ``/code``; on the
    host the walk up from this file finds it. The sparse checkout of
    production carries neither.

    Returns:
        The repository root as a Path, or None in a sparse checkout
    """
    candidates = [Path("/workspace")]
    candidates += list(Path(__file__).resolve().parents)
    for root in candidates:
        if (root / ".git").exists() and (root / _DEV_LIST).exists() \
                and (root / _SYNC_SCRIPT).exists():
            return root
    return None


_ROOT = _repo_root()


def _git_files(root):
    """
    List tracked plus untracked-but-not-ignored files, the sync script's universe.

    Ignores come from the repository's ``.gitignore`` alone
    (``--exclude-standard`` honours it in every environment); a rule living
    only in someone's global git config would make this guard disagree
    between host and container.

    Args:
        root: The repository root

    Returns:
        The set of file paths relative to the root
    """
    def run(*args):
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True, text=True, check=True,
        ).stdout.splitlines()
    return set(run("ls-files")) | set(
        run("ls-files", "--others", "--exclude-standard"))


def _read_list(root, name):
    """
    Read a ship list without comments and blank lines.

    Args:
        root: The repository root
        name: The list's path relative to the root

    Returns:
        The set of entries
    """
    return {
        line.strip()
        for line in (root / name).read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    }


def _array(script, name):
    """
    Read the quoted entries of the zsh array ``name=( ... )`` in a script.

    Args:
        script: The script's text
        name: The array's name

    Returns:
        The entries in their order
    """
    start = script.index(f"{name}=(")
    block = script[start:script.index("\n)", start)]
    return re.findall(r'"([^"]+)"', block)


def _environments(root):
    """
    Read every environment the sync script sources, from its own script.

    Args:
        root: The repository root

    Returns:
        A dict of environment name to {"list": path, "paths": patterns}
    """
    environments = {}
    for env_script in _array((root / _SYNC_SCRIPT).read_text(), "ENV_SCRIPTS"):
        script = (root / env_script).read_text()
        name = re.search(r'^ENV_NAME="([^"]+)"$', script, re.MULTILINE).group(1)
        environments[name] = {
            "list": re.search(r'^ENV_LIST="([^"]+)"$', script,
                              re.MULTILINE).group(1),
            "paths": _array(script, "ENV_PATHS"),
        }
    return environments


def _matches(path, patterns):
    """
    Tell whether a path matches one of the patterns.

    Args:
        path: A file path relative to the repository root
        patterns: Entries naming a single file, or a directory as ``dir/*``

    Returns:
        True if the path is beneath a ``dir/*`` entry or equals a file entry
    """
    for pattern in patterns:
        if pattern.endswith("/*"):
            if path.startswith(pattern[:-1]):
                return True
        elif path == pattern:
            return True
    return False


@unittest.skipUnless(
    _ROOT is not None,
    "repo root with git, the register and the sync script not available "
    "(a sparse checkout)")
class ShipListGuardTest(SimpleTestCase):
    """
    Every repository file is in the register, and every shippable file in each environment list.
    """

    @classmethod
    def setUpClass(cls):
        """
        Read the files, the lists and the patterns once for all tests.
        """
        super().setUpClass()
        cls.root = _ROOT
        cls.files = _git_files(cls.root)
        cls.dev = _read_list(cls.root, _DEV_LIST)
        cls.dev_only = _array((cls.root / _SYNC_SCRIPT).read_text(), "DEV_ONLY")
        cls.environments = _environments(cls.root)
        for env in cls.environments.values():
            env["entries"] = _read_list(cls.root, env["list"])

    def _in_other_environment(self, path, own):
        """
        Tell whether a path lies in the paths of an environment other than own.

        Args:
            path: A file path relative to the repository root
            own: The environment's name

        Returns:
            True if another environment claims the path
        """
        return any(_matches(path, env["paths"])
                   for name, env in self.environments.items()
                   if name != own)

    def test_there_are_environments_to_guard(self):
        """
        The sync script declares production, the only environment.
        """
        self.assertEqual({"prod"}, set(self.environments))

    def test_every_repo_file_is_in_the_dev_list(self):
        """
        The register lists every tracked and untracked, not ignored file.
        """
        missing = sorted(self.files - self.dev)
        self.assertEqual([], missing,
                         f"files without a dev-files.txt entry - "
                         f"{_FIX}:\n" + "\n".join(missing))

    def test_every_shippable_file_is_in_each_environment_list(self):
        """
        Each environment list holds every file that is neither dev-only nor another environment's.
        """
        missing = sorted(
            f"{env['list']}: {path}"
            for name, env in self.environments.items()
            for path in self.files
            if not _matches(path, self.dev_only)
            and not self._in_other_environment(path, name)
            and path not in env["entries"])
        self.assertEqual([], missing,
                         f"files an environment's sparse checkout would not "
                         f"pull - {_FIX} (a gap in one list only needs a "
                         f"manual entry):\n" + "\n".join(missing))

    def test_no_file_of_one_environment_reaches_another_list(self):
        """
        No environment list holds a file of another environment's paths.
        """
        leaked = sorted(
            f"{env['list']}: {entry}"
            for name, env in self.environments.items()
            for entry in env["entries"]
            if self._in_other_environment(entry, name))
        self.assertEqual([], leaked,
                         "files of another environment's paths listed - "
                         "remove the entries:\n" + "\n".join(leaked))

    def test_no_dev_only_file_reaches_an_environment_list(self):
        """
        No environment list holds a dev-only file.
        """
        leaked = sorted(
            f"{env['list']}: {entry}"
            for env in self.environments.values()
            for entry in env["entries"]
            if _matches(entry, self.dev_only))
        self.assertEqual([], leaked,
                         "dev-only files listed for an environment - "
                         "remove the entries or the DEV_ONLY pattern:\n"
                         + "\n".join(leaked))

    def test_no_list_entry_points_at_a_missing_file(self):
        """
        Every entry of the register and of each environment list names an existing file.
        """
        lists = [(_DEV_LIST, self.dev)] + [
            (env["list"], env["entries"])
            for env in self.environments.values()]
        stale = sorted(
            f"{name}: {entry}"
            for name, entries in lists
            for entry in entries if not (self.root / entry).exists())
        self.assertEqual([], stale,
                         f"stale ship-list entries (file gone) - {_FIX}:\n"
                         + "\n".join(stale))
