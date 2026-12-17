#!/usr/bin/env python3
"""Run the plugin's test suite and fail if fewer tests ran than expected.

    python3 tools/run_tests.py
    python3 tools/run_tests.py --min-tests 50

Why not pytest
--------------
This plugin is a Hermes model-provider module: its modules import `providers`,
which only exists inside a Hermes install. pytest collects fixtures this
project does not define and cannot run these modules standalone, so the suite is
executed by importing the test modules and calling each test function. That is
also why a pytest segfault on the maintainer's host went unnoticed as a CI-shaped
problem — there was no CI.

Why --min-tests
---------------
A test module that fails to import drops its tests silently. The suite then
still reports green, just smaller. That is not hypothetical: a missing
`HERMES_ROOT` import took the run from 50 tests to 12 without a single failure,
which is how a stacked branch would have shipped broken.

So the expected count is collected first, then asserted after the run.
"""
from __future__ import annotations

import argparse
import importlib
import inspect
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

# Hermetic home: the plugin stores accounts in $HERMES_HOME/antigravity-accounts.json
# and the core credential pool in $HERMES_HOME/auth.json, so a suite run against
# the developer's real home writes a fake "test@example.com" account into the
# live credential pool (observed: `hermes auth status antigravity` served that
# row while no real login existed). Always point HERMES_HOME at a throwaway
# directory before any test module imports; the managed Python that runs this
# repo already exports HERMES_HOME=/home/<user>/.hermes, so "unset" is not a
# usable signal. Opt back in explicitly for the rare real-home diagnostic.
if os.environ.get("ANTIGRAVITY_TESTS_USE_REAL_HOME") != "1":
    import atexit
    import shutil
    import tempfile

    _real_home = Path.home() / ".hermes"
    _base = Path(tempfile.gettempdir()).resolve()
    if _base == _real_home.resolve() or _real_home.resolve() in _base.parents:
        # TMPDIR may point inside ~/.hermes (Hermes scratch); get_default_hermes_root()
        # folds such paths back to the real root and the core would read the real
        # auth.json as the global fallback pool.
        for candidate in (Path("/tmp"), Path.home()):
            try:
                if candidate.is_dir() and os.access(candidate, os.W_OK):
                    _base = candidate
                    break
            except OSError:
                continue
    _HERMETIC_HOME = tempfile.mkdtemp(prefix="hermes-antigravity-tests-", dir=str(_base))
    os.environ["HERMES_HOME"] = _HERMETIC_HOME
    if Path(_HERMETIC_HOME).resolve() == _real_home.resolve():
        raise SystemExit(
            "refusing to run the suite against the live Hermes home: the fake "
            "test account would overwrite real credentials in "
            f"{_real_home}. Set ANTIGRAVITY_TESTS_USE_REAL_HOME=1 if that is "
            "really what you want.")
    print(f"HERMES_HOME={_HERMETIC_HOME} (hermetic; removed at exit; "
          "set ANTIGRAVITY_TESTS_USE_REAL_HOME=1 to use the real home)",
          file=sys.stderr)
    atexit.register(shutil.rmtree, _HERMETIC_HOME, True)

MODULES = (
    "tests.test_translator",
    "tests.test_models",
    "tests.test_quota",
    "tests.test_accounts",
    "tests.test_hermes_auth_sync",
    "tests.test_auth",
    "tests.test_client",
    "tests.test_provider_registration",
    "tests.test_tls_profile",
    "tests.test_release_gate",
    "tests.test_probe_agy_acp",
    "tests.test_acp_provider",
)


def _collect_callables(module_name: str, module: Any) -> list[tuple[str, Any]]:
    """Yield (label, callable) for module-level and class-level test functions.

    Class-based tests matter: `test_accounts.py` groups its registry tests in
    `TestAntigravityAccountRegistry` and `TestEdgeCases` (pytest `Test*`
    classes, not `test_*` globals). A runner that only walks module globals
    skips those whole classes without a word. That is silent coverage loss,
    which is the failure mode this runner exists to prevent.
    """
    found: list[tuple[str, Any]] = []
    for attr in sorted(dir(module)):
        obj = getattr(module, attr)
        if inspect.isclass(obj) and attr.startswith("Test") and obj.__module__ == module.__name__:
            instance = obj()
            for meth in sorted(dir(obj)):
                if not meth.startswith("test_"):
                    continue
                fn = getattr(instance, meth)
                if callable(fn):
                    found.append((f"{module_name}::{attr}::{meth}", fn))
        elif attr.startswith("test_") and callable(obj):
            found.append((f"{module_name}::{attr}", obj))
    return found


def _ensure_paths() -> None:
    # Auto-discover Hermes core install if available and not already in sys.path
    hermes_core = os.environ.get("HERMES_CORE")
    if hermes_core and Path(hermes_core).is_dir():
        if str(hermes_core) not in sys.path:
            sys.path.insert(0, str(hermes_core))
    else:
        default_core = Path.home() / ".hermes" / "hermes-agent"
        if default_core.is_dir() and str(default_core) not in sys.path:
            sys.path.insert(0, str(default_core))

    # Hermes' plugin loader re-execs this process through runpy, which REPLACES
    # sys.path and drops the plugin's own directory. Re-anchor it on every run so
    # `import accounts` keeps resolving after any reload.
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))


def collect() -> tuple[int, list[str]]:
    """Count test callables across importable modules, classes included."""
    _ensure_paths()
    total = 0
    broken: list[str] = []
    for name in MODULES:
        try:
            mod = importlib.import_module(name)
        except Exception as exc:
            broken.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        total += len(_collect_callables(name, mod))
    return total, broken


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--min-tests",
        type=int,
        default=0,
        help="fail if fewer than this many tests ran",
    )
    ap.add_argument(
        "--collect-only",
        action="store_true",
        help="print the collectable test count and exit (single source for CI)",
    )
    args = ap.parse_args(argv)

    _ensure_paths()
    importlib.import_module("providers")  # establish the provider registry first

    if args.collect_only:
        total, broken = collect()
        for line in broken:
            print(f"unimportable: {line}", file=sys.stderr)
        print(total)
        return 1 if broken else 0

    def _reanchor() -> None:
        if str(REPO_ROOT) in sys.path:
            sys.path.remove(str(REPO_ROOT))
        sys.path.insert(0, str(REPO_ROOT))

    globals()["_reanchor"] = _reanchor

    passed = 0
    failures: list[tuple[str, str]] = []

    def _reset_plugin_pool() -> None:
        """Each test starts with an empty Antigravity plugin pool.

        Credentials live in the shared Hermes credential pool (the hermetic
        HERMES_HOME auth.json), not in per-test files, so tests would
        otherwise inherit rows from earlier tests.
        """
        try:
            from agent.credential_pool import load_pool

            pool = load_pool("antigravity")
            # Hermetic auth.json holds only test rows: clear them all, including
            # env-sourced rows a test added on purpose.
            while pool.entries():
                pool.remove_index(len(pool.entries()))
        except Exception:
            pass

    for module_name in MODULES:
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:
            failures.append((module_name, f"IMPORT {type(exc).__name__}: {exc}"))
            continue
        for label, fn in _collect_callables(module_name, module):
            _reset_plugin_pool()
            try:
                fn()
                passed += 1
            except Exception as exc:
                failures.append((label, f"{type(exc).__name__}: {exc}"))
        _reanchor()

    print(f"\npassed={passed} failed={len(failures)}")
    for label, reason in failures:
        print(f"  FAIL {label}\n       {reason}")

    if failures:
        return 1

    if args.min_tests and passed < args.min_tests:
        print(
            f"\nTOO FEW TESTS RAN: {passed} < {args.min_tests}. "
            "A module probably failed to import, which drops its tests silently.",
            file=sys.stderr,
        )
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
