#!/usr/bin/env python3
"""Print the Antigravity ACP bridge capability declaration.

The declaration lives in ``capabilities.json`` at the repository root so operators
and other agents can read it without importing Hermes core. It states what the
plugin + Hermes ACP client seam implements, what depends on the agent's own
session options, and what is not provided.

    python3 tools/capabilities.py          # human-readable summary
    python3 tools/capabilities.py --json   # machine-readable declaration
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECLARATION = ROOT / "capabilities.json"


def load_declaration() -> dict:
    return json.loads(DECLARATION.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the raw declaration")
    args = parser.parse_args(argv)
    doc = load_declaration()
    if args.json:
        print(json.dumps(doc, indent=2, ensure_ascii=False))
        return 0
    variant = doc.get("variant")
    label = f" — {variant}" if variant else ""
    print(f"{doc['schema']} — provider {doc['provider']}{label}")
    if doc.get("paired_core"):
        pair = doc["paired_core"]
        print(f"paired core: {pair['repository']}:{pair['branch']} @ {pair['commit']}")
    for name, feature in doc["features"].items():
        requirement = f" (requires: {feature['requires']})" if feature.get("requires") else ""
        print(f"{feature['status']:<11} {name}{requirement}")
        print(f"            {feature['note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
