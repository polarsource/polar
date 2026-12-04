"""Run the custom AST lint rules over polar/, scripts/ and tests/, one parse per file.

Each rule lives in its own module and registers a `Rule` with a name (for
`--only`), a skip code, and a `check(tree)` callable. Suppress a violation
with `# lint-skip: <code>` on the offending line (`# noqa` is ruff's directive
and rejects our hyphenated codes). Exits 1 on any violation.

`baseline.json` grandfathers violations that predate a rule, as a count per
rule and file. A file may not exceed its count, and a count above the current
number fails too, so the baseline only shrinks: after fixing old violations,
run with `--update-baseline`.
"""

import argparse
import ast
import json
import sys
from collections import Counter
from pathlib import Path, PurePosixPath

from . import (
    auth_subject_in_tests,
    bare_boolean,
    dry_run,
    frontend_url,
    hash_secret,
    inline_import,
    org_scope,
    relationship_lazy,
    repository_session,
    service_query,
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
    session_commit.RULE,
    service_query.RULE,
    repository_session.RULE,
    relationship_lazy.RULE,
    inline_import.RULE,
    auth_subject_in_tests.RULE,
    bare_boolean.RULE,
)

BASELINE_PATH = Path(__file__).with_name("baseline.json")

Baseline = dict[str, dict[str, int]]


def load_baseline() -> Baseline:
    if not BASELINE_PATH.exists():
        return {}
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


def write_baseline(counts: Counter[tuple[str, str]], rules: tuple[Rule, ...]) -> None:
    baseline = load_baseline()
    for rule in rules:
        baseline.pop(rule.name, None)
    for (name, rel), count in sorted(counts.items()):
        baseline.setdefault(name, {})[rel] = count
    BASELINE_PATH.write_text(
        json.dumps(dict(sorted(baseline.items())), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only",
        metavar="RULE",
        help=f"comma-separated rule names to run ({', '.join(r.name for r in RULES)})",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="rewrite baseline.json with the current counts of the selected rules",
    )
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        help="only lint these files (baseline staleness is not checked)",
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
    selected = {path.resolve() for path in args.files}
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
            if selected and path.resolve() not in selected:
                continue
            rel = PurePosixPath(path.relative_to(server).as_posix())
            path_rules = [rule for rule in root_rules if rule.applies_to(rel)]
            if not path_rules:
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
            for rule in path_rules:
                for lineno, message in rule.check(tree):
                    if line_has_skip(source_lines, lineno, rule.skip_code):
                        continue
                    violations.append((path, lineno, rule.name, message))

    counts: Counter[tuple[str, str]] = Counter(
        (name, path.relative_to(server).as_posix())
        for path, _, name, _ in violations
        if name != "syntax"
    )
    if args.update_baseline:
        if selected:
            print("error: --update-baseline lints the whole tree", file=sys.stderr)
            return 2
        write_baseline(counts, rules)
        print(f"Wrote {sum(counts.values())} grandfathered violation(s).")
        return 0

    baseline = load_baseline()
    rule_names = {rule.name for rule in rules}
    reported = [
        v
        for v in violations
        if counts[(v[2], v[0].relative_to(server).as_posix())]
        > baseline.get(v[2], {}).get(v[0].relative_to(server).as_posix(), 0)
    ]
    stale = (
        []
        if selected
        else [
            (name, rel, allowed, counts[(name, rel)])
            for name, files in baseline.items()
            if name in rule_names
            for rel, allowed in files.items()
            if counts[(name, rel)] < allowed
        ]
    )

    for path, lineno, name, message in sorted(reported, key=lambda v: (v[0], v[1])):
        try:
            shown = path.relative_to(Path.cwd())
        except ValueError:
            shown = path
        print(f"{shown}:{lineno}: [{name}] {message}")
    for rule_name, stale_path, allowed, actual in sorted(stale):
        print(
            f"{stale_path}: [{rule_name}] baseline allows {allowed}, found {actual} — "
            "run `just lint-ast --update-baseline` to lock in the fix."
        )
    if reported or stale:
        print(
            f"\n{len(reported)} violation(s), {len(stale)} stale baseline "
            f"entr{'y' if len(stale) == 1 else 'ies'} across {checked} file(s)."
        )
        return 1

    checked_names = ", ".join(rule.name for rule in rules)
    print(f"OK: {checked} file(s) checked against {checked_names}, no new violations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
