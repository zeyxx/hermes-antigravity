#!/usr/bin/env python3
"""Guard the ACP-only plugin boundary.

The direct-OAuth transport was removed in v3.0.0. This check fails if a direct
implementation or an environment secret read returns, or if the plugin still
declares a direct provider. Dependency-free; safe in a fresh CI job.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REMOVED_MODULES = (
    "accounts.py",
    "auth.py",
    "client.py",
    "models.py",
    "quota.py",
    "translator.py",
    "_qrgen.py",
    "transport_contract.json",
    "UPSTREAM_DRIFT.md",
)
SECRET_READ_MARKERS = (
    "os.environ.get(",
    "os.environ[",
    "os.getenv(",
)


def main() -> int:
    errors: list[str] = []
    for name in REMOVED_MODULES:
        if (ROOT / name).exists():
            errors.append(f"removed direct module is present: {name}")
    for source in sorted(ROOT.glob("*.py")):
        text = source.read_text(encoding="utf-8")
        for marker in SECRET_READ_MARKERS:
            if marker in text:
                errors.append(f"{source.name}: environment read marker {marker!r}")
        if "register_provider(antigravity)" in text or "name=\"antigravity\"" in text:
            errors.append(f"{source.name}: direct antigravity provider registration")
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    print("ACP-only boundary OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
