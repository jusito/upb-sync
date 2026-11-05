#!/usr/bin/env python3
"""One-time move into the uv workspace (plan repo-layout §11).

`apply` moves every entry of the table (`[paths]`, old path = new path, file or directory) with `git mv` and
rewrites first-party module names in all tracked Python files: `from <module> import <names>`, other imports and
dotted names in strings and comments (`a.b.c`, `a.b:c`). A module follows its file from one `src/` to another;
the longest known module prefix wins. Repository paths (`src/a/b.py`) stay as they are. An import whose names
come from two different new modules is reported with file and line, and nothing is changed.
"""

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROM_IMPORT = r"^([ \t]*from[ \t]+)({name})([ \t]+import[ \t]+)(\([^)]*\)|[^\n#]*)"


def module_name(rel):
    """`packages/core/src/x/a/b.py` -> `x.a.b`; None outside a `src/` directory."""
    parts = list(Path(rel).parts)
    if "src" not in parts[:-1]:
        return None
    rest = parts[parts.index("src") + 1:]
    if rest[-1].endswith(".py"):
        rest[-1] = rest[-1][:-3]
        if rest[-1] == "__init__":
            rest.pop()
    return ".".join(rest) or None


def file_moves(root, paths):
    """Old file -> new file for every tracked file below each table entry."""
    moves = {}
    for old, new in paths.items():
        source = root / old
        if source.is_dir():
            for file in sorted(p for p in source.rglob("*") if p.is_file()):
                rel = file.relative_to(source).as_posix()
                moves[f"{old}/{rel}"] = f"{new}/{rel}"
        else:
            moves[old] = new
    return moves


def module_moves(paths, moves):
    modules = {}
    for old, new in [*paths.items(), *moves.items()]:
        old_name, new_name = module_name(old), module_name(new)
        if old_name and new_name:
            modules[old_name] = new_name
    return modules


def mapped(dotted, modules):
    parts = dotted.split(".")
    for end in range(len(parts), 0, -1):
        prefix = ".".join(parts[:end])
        if prefix in modules:
            return ".".join([modules[prefix], *parts[end:]])
    return dotted


def rewrite(text, rel, modules, errors):
    roots = sorted({name.split(".")[0] for name in modules}, key=len, reverse=True)
    name = r"(?:%s)(?:\.\w+)*" % "|".join(map(re.escape, roots))

    def from_import(match):
        module = match.group(2)
        names = [n.strip().split()[0] for n in match.group(4).strip("()").split(",") if n.strip()]
        targets = set()
        for n in names:
            child = f"{module}.{n}"
            targets.add(mapped(child, modules).rsplit(".", 1)[0] if child in modules else mapped(module, modules))
        if len(targets) != 1:
            line = text.count("\n", 0, match.start()) + 1
            errors.append(f"{rel}:{line}: names from {sorted(targets)}")
            return match.group(0)
        return match.group(1) + targets.pop() + match.group(3) + match.group(4)

    text = re.sub(FROM_IMPORT.format(name=name), from_import, text, flags=re.MULTILINE)
    return re.sub(r"(?<![\w./])%s(?![\w/])" % name, lambda m: mapped(m.group(0), modules), text)


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout


def apply(root, table):
    paths = tomllib.loads(table.read_text(encoding="utf-8"))["paths"]
    moves = file_moves(root, paths)
    modules = module_moves(paths, moves)
    errors, contents = [], {}
    for rel in git(root, "ls-files", "*.py").splitlines():
        text = (root / rel).read_text(encoding="utf-8")
        new = rewrite(text, rel, modules, errors)
        if new != text:
            contents[moves.get(rel, rel)] = new
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    for old, new in paths.items():
        (root / new).parent.mkdir(parents=True, exist_ok=True)
        git(root, "mv", old, new)
    for old in sorted(paths, key=lambda p: -p.count("/")):
        for parent in [root / old, *(root / old).parents]:
            if parent == root:
                break
            if parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
    for rel, text in contents.items():
        (root / rel).write_text(text, encoding="utf-8")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("apply",))
    parser.add_argument("--root", type=Path, default=HERE.parents[1], help="repository root (default: this repo)")
    parser.add_argument("--table", type=Path, default=HERE / "workspace_moves.toml")
    args = parser.parse_args(argv)
    return apply(args.root.resolve(), args.table)


if __name__ == "__main__":
    sys.exit(main())
