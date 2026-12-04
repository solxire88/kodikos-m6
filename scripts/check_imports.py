#!/usr/bin/env python3
"""Enforce the dependency rule: a module never imports code from another module.

Python: no `import <other module package>`; no sys.path hacks into modules/.
TypeScript: no import path that reaches into ../<other module> or modules/<other>.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = ROOT / "modules"


def python_packages() -> dict[str, str]:
    """Map python package name -> owning module."""
    out = {}
    for mod in sorted(p for p in MODULES.iterdir() if p.is_dir()):
        src = mod / "src"
        if src.is_dir():
            for pkg in src.iterdir():
                if (pkg / "__init__.py").is_file():
                    out[pkg.name] = mod.name
    return out


def main() -> int:
    pkgs = python_packages()
    problems: list[str] = []
    for mod in sorted(p for p in MODULES.iterdir() if p.is_dir()):
        for py in mod.rglob("*.py"):
            if ".venv" in py.parts:
                continue
            text = py.read_text(encoding="utf-8")
            try:
                tree = ast.parse(text)
            except SyntaxError as e:
                problems.append(f"{py.relative_to(ROOT)}: syntax error {e}")
                continue
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    names = [node.module.split(".")[0]]
                for n in names:
                    owner = pkgs.get(n)
                    if owner and owner != mod.name:
                        where = f"{py.relative_to(ROOT)}:{node.lineno}"
                        problems.append(f"{where}: imports '{n}' from module '{owner}'")
            if re.search(r"sys\.path\.(insert|append)\(.*modules", text):
                problems.append(f"{py.relative_to(ROOT)}: sys.path hack into modules/")
        for ts in [*mod.rglob("*.ts"), *mod.rglob("*.tsx")]:
            if "node_modules" in ts.parts or "dist" in ts.parts:
                continue
            for i, line in enumerate(ts.read_text(encoding="utf-8").splitlines(), 1):
                m = re.search(r"""from\s+["']([^"']+)["']|import\(\s*["']([^"']+)["']""", line)
                spec = m and (m.group(1) or m.group(2))
                if not spec:
                    continue
                if spec.startswith("."):
                    target = (ts.parent / spec).resolve()
                    inside_modules = MODULES in target.parents
                    if inside_modules and mod not in [target, *target.parents]:
                        problems.append(f"{ts.relative_to(ROOT)}:{i}: cross-module import '{spec}'")
                elif re.search(r"(^|/)modules/", spec):
                    problems.append(f"{ts.relative_to(ROOT)}:{i}: cross-module import '{spec}'")
    if problems:
        print("dependency rule violations (modules may only use contracts/ and packages/):")
        for p in problems:
            print(f"  {p}")
        return 1
    print(f"check-imports: ok ({len(pkgs)} python packages, no cross-module imports)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
