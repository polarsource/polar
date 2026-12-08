"""Run the custom AST lint rules over polar/ and scripts/, one parse per file.

Each rule lives in its own module and registers a `Rule` with a name (for
`--only`), a skip code, and a `check(tree)` callable. Suppress a violation
with `# lint-skip: <code>` on the offending line (`# noqa` is ruff's directive
and rejects our hyphenated codes). Exits 1 on any violation.
"""

import argparse
import ast
import sys
from pathlib import Path

from . import (
    dry_run,
    frontend_url,
    hash_secret,
    org_scope,
    repository_session,
    session_commit,
    subquery,
    table_column,
)
from .base import Rule, line_has_skip

RULES: tuple[Rule, ...] = (
    subquery.RULE,
    org_scope.RULE,
    frontend_url.RULE,
    hash_secret.RULE,
    table_column.RULE,
    dry_run.RULE,
    repository_session.RULE,
    session_commit.RULE,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only",
        metavar="RULE",
        help=f"comma-separated rule names to run ({', '.join(r.name for r in RULES)})",
    )
    args = parser.parse_args()

    if args.only is None:
        rules = RULES
    else:
        names = {name.strip() for name in args.only.split(",")}
        unknown = names - {rule.name for rule in RULES}
        if unknown:
            print(
                f"error: unknown rule(s): {', '.join(sorted(unknown))}", file=sys.stderr
            )
            return 2
        rules = tuple(rule for rule in RULES if rule.name in names)

    server = Path(__file__).resolve().parents[2]
    checked = 0
    violations: list[tuple[Path, int, str, str]] = []
    for root_name in sorted({rule.root for rule in rules}):
        root = server / root_name
        if not root.exists():
            print(f"error: {root} not found", file=sys.stderr)
            return 2
        root_rules = [rule for rule in rules if rule.root == root_name]
        for path in sorted(root.rglob("*.py")):
            if "migrations" in path.parts:
                continue
            checked += 1
            source = path.read_text(encoding="utf-8")
            try:
                tree = ast.parse(source, filename=str(path))
            except SyntaxError as exc:
                violations.append(
                    (path, exc.lineno or 0, "syntax", f"syntax error: {exc.msg}")
                )
                continue
            source_lines = source.splitlines()
            for rule in root_rules:
                for lineno, message in rule.check(tree):
                    if line_has_skip(source_lines, lineno, rule.skip_code):
                        continue
                    violations.append((path, lineno, rule.name, message))

    if violations:
        violations.sort(key=lambda v: (v[0], v[1]))
        for path, lineno, name, message in violations:
            try:
                rel = path.relative_to(Path.cwd())
            except ValueError:
                rel = path
            print(f"{rel}:{lineno}: [{name}] {message}")
        print(f"\n{len(violations)} violation(s) across {checked} file(s).")
        return 1

    rule_names = ", ".join(rule.name for rule in rules)
    print(f"OK: {checked} file(s) checked against {rule_names}, no violations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
