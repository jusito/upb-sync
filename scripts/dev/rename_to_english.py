#!/usr/bin/env python3
"""Rename German Python names, modules and paths to English, driven by data tables.

Commands:
  apply    validate the tables, move files, rewrite Python sources and text references
  check    report German identifiers and paths without a table entry, and unclassified words
  propose  print draft table entries for unmapped names (review them before use)

Tables: english_names.toml (what is renamed) and english_words.toml (word glossary
for check and propose). apply never guesses: it only uses english_names.toml.

Run with the project interpreter, it must parse the project's syntax:
  uv run --offline --no-sync --no-env-file python scripts/dev/rename_to_english.py check

Exit codes: 0 ok, 1 findings (check), 2 invalid table or unsafe plan (nothing written).

Limits: collisions are checked per scope (symtable) and per class for members and attributes
on self/cls; attributes on other receivers are not type-resolved, so the test suite has to
catch a clash there. apply validates everything before it writes; an I/O error while moving
or writing leaves a partly applied tree, which `git checkout . && git clean -fd` resets.
"""

import argparse
import ast
import io
import keyword
import re
import symtable
import sys
import tokenize
import tomllib
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORDS = re.compile(r"_+|[0-9]+|[A-ZÄÖÜ]+(?=[A-ZÄÖÜ][a-zäöüß])|[A-ZÄÖÜ]?[a-zäöüß]+|[A-ZÄÖÜ]+")
DOTTED = re.compile(r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)(:[A-Za-z_<>][\w<>]*)?")
PROSE_DOTTED = re.compile(r"(?<![\w.])([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)(:[A-Za-z_]\w*)?")
PROSE_PATH = re.compile(r"(?<![\w./-])([\w.-]+(?:/[\w.-]+)+/?)")
PROSE_FILE = re.compile(r"(?<![\w./-])([A-Za-z_]\w*\.py)(?![\w/])")
PROSE_NODE = re.compile(r"(?<=::)([A-Za-z_]\w*)")
STRING = re.compile(r"(?i)([rbu]*)('''|\"\"\"|'|\")")
ATTR_BUILTINS = {"getattr", "setattr", "hasattr", "delattr"}
NAME_LISTS = {"__all__", "__slots__"}
UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


class TableError(Exception):
    pass


@dataclass
class Tables:
    python_dirs: list
    text_globs: list
    exclude: set
    module_roots: list
    first_party: set
    path_prefixes: list
    paths: dict
    identifiers: dict
    keep: dict
    protected_calls: set
    strings: list
    embedded_code: list
    german: dict
    english: set

    import_roots: set = None  # top-level importable names, computed per repository
    explicit_params: dict = None  # protected callee -> its named parameters (renamed normally)
    root: Path = None  # repository root; path prefixes are only accepted for known paths

    def rename(self, name):
        return name if name in self.keep else self.identifiers.get(name, name)

    def german_word(self, word):
        word = word.lower()
        return self.german.get(word) or self.german.get(word.translate(UMLAUTS))


def load_tables(names_file, words_file):
    names = tomllib.loads(Path(names_file).read_text(encoding="utf-8"))
    words = tomllib.loads(Path(words_file).read_text(encoding="utf-8"))
    scope = names["scope"]
    tables = Tables(
        python_dirs=scope["python"], text_globs=scope["text"], exclude=set(scope["exclude"]),
        module_roots=scope["module_roots"], first_party=set(scope["first_party"]),
        path_prefixes=scope["path_prefixes"], paths=dict(names.get("paths", {})),
        identifiers=dict(names.get("identifiers", {})), keep=dict(names.get("keep", {})),
        protected_calls=set(names.get("protected_keywords", {}).get("calls", [])),
        strings=list(names.get("strings", [])), embedded_code=list(names.get("embedded_code", [])),
        german=dict(words.get("german", {})),
        english={w.lower() for w in words.get("english", {}).get("words", [])},
    )
    _add_module_leaves(tables)
    tables.first_party |= {tables.rename(n) for n in tables.first_party}
    tables.protected_calls |= {tables.rename(n) for n in tables.protected_calls}
    return tables


def find_import_roots(root, t):
    """Top-level modules and packages below the module roots ("" = repository root), old and new
    names: imports from them are first-party. Strings use only the configured `first_party` names."""
    names = set(t.first_party)
    for r in t.module_roots:
        base = root / r
        if base.is_dir():
            names |= {p.name.removesuffix(".py") for p in base.iterdir() if p.is_dir() or p.suffix == ".py"}
        names |= {key.removeprefix(r + "/").split("/")[0].removesuffix(".py") for key in t.paths
                  if not r or key.startswith(r + "/")}
    t.import_roots = names | {t.rename(n) for n in names}


def _add_module_leaves(t):
    """A renamed module leaf is also a renamed identifier (`from pkg import leaf`, `leaf.attr`),
    unless the table renames that identifier differently; imports then get `new_leaf as name`."""
    for key, new in t.paths.items():
        if any(not root or key.startswith(root + "/") for root in t.module_roots):
            old_leaf, new_leaf = key.rsplit("/", 1)[1].removesuffix(".py"), new.removesuffix(".py")
            if old_leaf != new_leaf and old_leaf not in t.keep:
                t.identifiers.setdefault(old_leaf, new_leaf)


def split_words(name):
    return [w for w in WORDS.findall(name) if not w.startswith("_") and not w.isdigit()]


def validate(t):
    errors = []
    for old, new in t.identifiers.items():
        if not (old.isidentifier() and new.isidentifier()):
            errors.append(f"not an identifier: {old} = {new}")
        elif keyword.iskeyword(new):
            errors.append(f"keyword target: {old} = {new}")
        elif new in t.identifiers:
            errors.append(f"chain: {old} = {new}, but {new} is renamed too")
        elif old in t.keep:
            errors.append(f"kept and renamed: {old}")
        elif any(w.lower() in t.german for w in split_words(new)):
            errors.append(f"German word in target: {old} = {new}")
    for key, new in t.paths.items():
        if "/" in new or (key.endswith(".py") != new.endswith(".py")):
            errors.append(f"path target must be a basename of the same kind: {key} = {new}")
    for word in t.english & set(t.german):
        errors.append(f"word is both German and English: {word}")
    return errors


def map_path(rel, t):
    parts = rel.split("/")
    return "/".join(t.paths.get("/".join(parts[:i + 1]), part) for i, part in enumerate(parts))


def rename_dotted(segments, t):
    out = []
    for i, seg in enumerate(segments):
        prefix = "/".join(segments[:i + 1])
        new = None
        for root in t.module_roots:
            key = f"{root}/{prefix}" if root else prefix
            if key in t.paths:
                new = t.paths[key]
            elif key + ".py" in t.paths:
                new = t.paths[key + ".py"].removesuffix(".py")
        out.append(new or t.rename(seg))
    return out


def rewrite_dotted_text(text, t):
    match = DOTTED.fullmatch(text)
    if not match or match.group(1).split(".")[0] not in t.first_party:
        return text
    new = ".".join(rename_dotted(match.group(1).split("."), t))
    if match.group(2):
        new += ":" + t.rename(match.group(2)[1:])
    return new


def rewrite_path_text(text, t, *, prefixes=None):
    """A repository-rooted path follows the table. A relative path is completed with the first
    prefix that names a known path (test files: tests/ first); a prefix that only happens to
    contain a renamed directory is not enough."""
    core, slash = text.rstrip("/"), "/" if text.endswith("/") else ""
    order = list(prefixes if prefixes is not None else t.path_prefixes)
    if core.rsplit("/", 1)[-1].startswith(("test_", "conftest")):
        order.sort(key=lambda p: not p.startswith("tests/"))
    for prefix in order:
        full = prefix + core
        new = map_path(full, t)
        if new != full and new.startswith(prefix) and (not prefix or _known_path(full, new, t)):
            return new[len(prefix):] + slash
    return text


def _known_path(old, new, t):
    return old in t.paths or t.root is None or (t.root / old).exists() or (t.root / new).exists()


def rewrite_bare_filename(name, t):
    """`fehler.py` without directory: renamed when every table entry with that basename agrees."""
    new = {target for key, target in t.paths.items() if key.rsplit("/", 1)[-1] == name}
    return new.pop() if len(new) == 1 else name


def rewrite_prose(text, t):
    text = PROSE_DOTTED.sub(lambda m: rewrite_dotted_text(m.group(0), t), text)

    def path(m):
        candidate = m.group(1).rstrip(".-")
        tail = m.group(1)[len(candidate):]
        if candidate.endswith(".py"):
            return rewrite_path_text(candidate, t) + tail
        if any(candidate.startswith(d + "/") for d in t.python_dirs):  # directories only when repo-rooted
            return rewrite_path_text(candidate, t, prefixes=[""]) + tail
        return m.group(1)
    text = PROSE_PATH.sub(path, text)
    text = PROSE_FILE.sub(lambda m: rewrite_bare_filename(m.group(1), t), text)
    return PROSE_NODE.sub(lambda m: t.rename(m.group(1)), text)  # pytest node ids: file.py::test_name


class Source:
    """Token and AST view of one Python file; positions as (row, character column)."""

    def __init__(self, text, rel, *, tolerant=False):
        self.text, self.rel = text, rel
        self.lines = text.splitlines(keepends=True)
        try:
            self.tree = ast.parse(text, filename=rel)
        except SyntaxError:
            if not tolerant:
                raise
            self.tree = ast.Module(body=[], type_ignores=[])  # embedded snippet: tokens only
        self.tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))

    def pos(self, lineno, byte_col):
        line = self.lines[lineno - 1] if lineno - 1 < len(self.lines) else ""
        return lineno, len(line.encode("utf-8")[:byte_col].decode("utf-8", "replace"))

    def node_start(self, node):
        return self.pos(node.lineno, node.col_offset)

    def node_end(self, node):
        return self.pos(node.end_lineno, node.end_col_offset)

    def offset(self, row, col):
        return sum(len(line) for line in self.lines[:row - 1]) + col


def _callee(call):
    return call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", None)


def _string_constants(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node]
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [e for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return []


def _kwargs_keys(function, kwargs):
    """String keys used on a `**kwargs` dict: they are keyword argument names."""
    def is_kwargs(n):
        return isinstance(n, ast.Name) and n.id == kwargs
    for n in ast.walk(function):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and is_kwargs(n.func.value) \
                and n.func.attr in ("pop", "get", "setdefault") and n.args:
            yield from _string_constants(n.args[0])
        elif isinstance(n, ast.Subscript) and is_kwargs(n.value):
            yield from _string_constants(n.slice)
        elif isinstance(n, ast.Compare) and any(is_kwargs(c) for c in n.comparators):
            yield from _string_constants(n.left)


def _argparse_dests(tree):
    """argparse destinations come from option strings (CLI contract): `--dry-run` -> `dry_run`."""
    dests = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _callee(node) == "add_argument":
            explicit = [k.value for k in node.keywords if k.arg == "dest"]
            options = [c.value for a in node.args for c in _string_constants(a)]
            if explicit:
                dests |= {c.value for e in explicit for c in _string_constants(e)}
            elif options:
                longest = max(options, key=lambda o: (o.startswith("--"), len(o)))
                dests.add(longest.lstrip("-").replace("-", "_"))
    return dests


def _data_kwargs_functions(tree):
    """Functions whose `**kwargs` become data keys (`d.update(kw)`, `{**kw}`, `dict(kw)`):
    name -> named parameters. Keywords at their call sites in the same file stay unchanged."""
    found = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or not fn.args.kwarg:
            continue
        kw = fn.args.kwarg.arg

        def is_kw(n):
            return isinstance(n, ast.Name) and n.id == kw
        for n in ast.walk(fn):
            if (isinstance(n, ast.Call) and _callee(n) in ("update", "dict") and any(map(is_kw, n.args))) \
                    or (isinstance(n, ast.Dict) and any(k is None and is_kw(v) for k, v in zip(n.keys, n.values))):
                a = fn.args
                found[fn.name] = {x.arg for x in a.posonlyargs + a.args + a.kwonlyargs}
                break
    return found


def classify(src, t):
    """Positions with special meaning: protected names (log fields, CLI destinations, data
    keywords), identifier strings, prose strings."""
    protected, strings = set(), {}
    dests = _argparse_dests(src.tree)
    data_kwargs = _data_kwargs_functions(src.tree)
    for node in ast.walk(src.tree):
        if isinstance(node, ast.Attribute) and node.attr in dests:
            row, col = src.node_end(node)
            protected.add((row, col - len(node.attr)))
        if isinstance(node, ast.Call):
            callee, args = _callee(node), node.args
            if callee in t.protected_calls or callee in data_kwargs:
                named = data_kwargs.get(callee) or (t.explicit_params or {}).get(callee, set())
                protected |= {src.node_start(k) for k in node.keywords if k.arg and k.arg not in named}
            target = None
            if isinstance(node.func, ast.Name) and callee in ATTR_BUILTINS and len(args) > 1:
                target = args[1]
            elif callee in ("setattr", "delattr", "__setattr__", "__delattr__", "__getattribute__") \
                    and len(args) > 1 and not _string_constants(args[0]):
                target = args[1]  # monkeypatch.setattr(obj, "name"), object.__setattr__(obj, "name")
            elif callee == "object" and len(args) > 1 and getattr(
                    node.func.value, "attr", getattr(node.func.value, "id", None)) == "patch":
                target = args[1]  # mock.patch.object(owner, "name")
            for c in _string_constants(target) if target is not None else []:
                strings[src.node_start(c)] = ("ident", src.node_end(c))
            if callee == "parametrize" and args:
                for c in _string_constants(args[0]):
                    strings[src.node_start(c)] = ("names", src.node_end(c))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(x, ast.Name) and x.id in NAME_LISTS for x in targets) and node.value is not None:
                for c in _string_constants(node.value):
                    strings[src.node_start(c)] = ("ident", src.node_end(c))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.args.kwarg \
                and node.name not in data_kwargs:
            for c in _kwargs_keys(node, node.args.kwarg.arg):
                strings[src.node_start(c)] = ("ident", src.node_end(c))
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and _string_constants(first.value):
                strings[src.node_start(first.value)] = ("prose", src.node_end(first.value))
    return protected, strings


def _renamed_module_leaf(old, new, t):
    return any(key.rsplit("/", 1)[-1].removesuffix(".py") == old and value.removesuffix(".py") == new
               for key, value in t.paths.items())


def import_edits(src, t):
    """Replacement per NAME token inside import statements (text, or (end, text) for a span);
    external imports stay as they are. A module whose old leaf is a kept identifier is bound
    under its new leaf; `module_names` maps the old bound name to it for the Name references."""
    edits, handled, module_names = {}, set(), {}
    for node in ast.walk(src.tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        start, end = src.node_start(node), src.node_end(node)
        toks = [tok for tok in src.tokens if start <= tok.start and tok.end <= end]
        handled |= {tok.start for tok in toks if tok.type == tokenize.NAME}
        names = [tok for tok in toks if tok.type == tokenize.NAME or tok.string in (",", "(", ")")]
        if isinstance(node, ast.ImportFrom):
            i = names.index(next(tok for tok in names if tok.string == "import"))
            module = [tok for tok in names[1:i] if tok.type == tokenize.NAME]
            segments = [tok.string for tok in module]
            first_party = node.level == 0 and segments and segments[0] in t.import_roots
            if first_party:
                edits.update({tok.start: new for tok, new in zip(module, rename_dotted(segments, t))})
            elif node.level:
                edits.update({tok.start: t.rename(tok.string) for tok in module})
            items = names[i + 1:]
            for j, tok in enumerate(items):
                if tok.type != tokenize.NAME or tok.string == "as":
                    continue
                aliased = j > 0 and items[j - 1].string == "as"
                if aliased:
                    edits[tok.start] = t.rename(tok.string)
                elif first_party or node.level:
                    new = rename_dotted(segments + [tok.string], t)[-1] if first_party else t.rename(tok.string)
                    has_alias = j + 1 < len(items) and items[j + 1].string == "as"
                    alias = items[j + 2] if has_alias and j + 2 < len(items) else None
                    if first_party and alias is not None and alias.string in t.keep \
                            and _renamed_module_leaf(alias.string, new, t):
                        edits[tok.start] = (alias.end, new)  # `new as kept_old_leaf` -> `new`
                        module_names[alias.string] = new
                    elif first_party and tok.string in t.keep and new != tok.string and not has_alias:
                        edits[tok.start] = new  # kept identifier: the module is bound under its new leaf
                        module_names[tok.string] = new
                    elif first_party and new != t.rename(tok.string) and not has_alias:
                        edits[tok.start] = f"{new} as {t.rename(tok.string)}"  # bound name follows the table
                    else:
                        edits[tok.start] = new
        else:
            groups, current = [], []
            for tok in names[1:]:
                if tok.string == ",":
                    groups.append(current)
                    current = []
                else:
                    current.append(tok)
            groups.append(current)
            for group in groups:
                if "as" in [tok.string for tok in group]:
                    k = [tok.string for tok in group].index("as")
                    dotted, alias = group[:k], group[k + 1:]
                    edits.update({tok.start: t.rename(tok.string) for tok in alias})
                else:
                    dotted = group
                segments = [tok.string for tok in dotted]
                if segments and segments[0] in t.import_roots:
                    edits.update({tok.start: new for tok, new in zip(dotted, rename_dotted(segments, t))})
    return edits, handled, module_names


def _module_name_refs(src, module_names):
    return {src.node_start(n): module_names[n.id] for n in ast.walk(src.tree)
            if isinstance(n, ast.Name) and n.id in module_names}


def rewrite_string(token_text, mode, rel, t):
    match = STRING.match(token_text)
    prefix, quote = match.group(1), match.group(2)
    if "b" in prefix.lower():
        return token_text
    body = token_text[len(prefix) + len(quote):-len(quote)]
    if mode == "ident":
        new = t.rename(body) if body.isidentifier() else body
    elif mode == "names":
        new = re.sub(r"[A-Za-z_]\w*", lambda m: t.rename(m.group(0)), body)
    elif mode == "prose":
        new = rewrite_prose(body, t)
    else:
        new = body
        for rule in t.strings:
            if rule["file"] == rel and body == rule["old"]:
                new = rule["new"]
                break
        else:
            embedded = [r for r in t.embedded_code if r["file"] == rel and r["marker"] in body]
            new = rewrite_dotted_text(body, t)
            if embedded and "\\" not in body:
                try:
                    new = rewrite_python(Source(body, rel, tolerant=True), t, [rel])
                except (SyntaxError, tokenize.TokenError):
                    pass  # not code after all: keep the dotted-name rule
            if new == body and re.fullmatch(r"[\w./-]+", body) and body.endswith((".py", "/")):
                new = rewrite_path_text(body, t)
    return token_text if new == body else prefix + quote + new + quote


def rewrite_python(src, t, rel_names):
    protected, strings = classify(src, t)
    imports, handled, module_names = import_edits(src, t)
    module_refs = _module_name_refs(src, module_names)
    edits, skip_until = [], None
    for tok in src.tokens:
        if skip_until is not None and tok.start < skip_until:
            continue
        new, span_end = tok.string, tok.end
        if tok.type == tokenize.NAME:
            if tok.start in handled:
                new = imports.get(tok.start, tok.string)
                if isinstance(new, tuple):
                    (span_end, new), skip_until = new, new[0]
            elif tok.start in module_refs:
                new = module_refs[tok.start]
            elif tok.start not in protected:
                new = t.rename(tok.string)
        elif tok.type == tokenize.STRING:
            mode, end = strings.get(tok.start, (None, None))
            if end is not None and end != tok.end:
                mode = "skip"
            new = tok.string if mode == "skip" else next(
                (r for r in (rewrite_string(tok.string, mode, rel, t) for rel in rel_names) if r != tok.string),
                tok.string)
        elif tok.type == tokenize.COMMENT:
            new = rewrite_prose(tok.string, t)
        elif tok.type == tokenize.FSTRING_MIDDLE and not set(tok.string) & set("{}"):
            new = next((r["new"] for r in t.strings if r["file"] in rel_names and r["old"] == tok.string), tok.string)
        if new != tok.string or span_end != tok.end:
            edits.append((src.offset(*tok.start), src.offset(*span_end), new))
    text = src.text
    for start, end, new in sorted(edits, reverse=True):
        text = text[:start] + new + text[end:]
    return text


def find_explicit_params(sources, t):
    """Named parameters of protected callees: only the keywords collected by `**kwargs` stay."""
    t.explicit_params = {}
    for src in sources:
        for node in ast.walk(src.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in t.protected_calls:
                a = node.args
                t.explicit_params.setdefault(node.name, set()).update(
                    x.arg for x in a.posonlyargs + a.args + a.kwonlyargs)
    for callee in list(t.explicit_params):
        t.explicit_params[t.rename(callee)] = t.explicit_params[callee]


def collisions(src, t, rel):
    found = []

    def visit(table, enclosing):
        seen = {}
        for name in table.get_identifiers():
            new = t.rename(name)
            if seen.setdefault(new, name) != name:
                found.append(f"collision: {rel}: {table.get_name()}: {seen[new]}, {name} -> {new}")
        renamed = {}
        for sym in table.get_symbols():
            name = sym.get_name()
            if sym.is_local() or sym.is_parameter():
                if t.rename(name) != name:
                    renamed[t.rename(name)] = name
            elif sym.is_referenced() and name in enclosing and t.rename(name) == name:
                # an outer binding renamed to this name would capture the reference
                found.append(f"collision: {rel}: {table.get_name()}: {enclosing[name]} -> {name} shadows {name}")
        inner = enclosing if table.get_type() == "class" else {**enclosing, **renamed}
        for child in table.get_children():
            visit(child, inner)
    root_table = symtable.symtable(src.text, rel, "exec")
    visit(root_table, {})
    _, _, module_names = import_edits(src, t)

    def module_name_clash(table, old, new):
        """The kept name must only be the module binding, the new name must be free."""
        names = table.get_identifiers()
        if old in names:
            sym = table.lookup(old)
            if not sym.is_imported() and (sym.is_assigned() or sym.is_parameter()):
                return True
        if new in names and (table.lookup(new).is_assigned() or table.lookup(new).is_imported()
                             or table.lookup(new).is_parameter()):
            return True
        return any(module_name_clash(child, old, new) for child in table.get_children())
    for old, new in module_names.items():
        if module_name_clash(root_table, old, new):
            found.append(f"collision: {rel}: module {old} bound as {new} clashes with a local name")
    for cls in (n for n in ast.walk(src.tree) if isinstance(n, ast.ClassDef)):
        # Class members and attributes used on self/cls in the class body share one namespace.
        attributes = {n.attr for n in ast.walk(cls) if isinstance(n, ast.Attribute)
                      and isinstance(n.value, ast.Name) and n.value.id in ("self", "cls")}
        for stmt in cls.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                attributes.add(stmt.name)
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                attributes |= {x.id for x in targets if isinstance(x, ast.Name)}
        seen = {}
        for name in sorted(attributes):
            new = t.rename(name)
            if seen.setdefault(new, name) != name:
                found.append(f"collision: {rel}: class {cls.name}: {seen[new]}, {name} -> {new}")
    return found


def python_files(root, t):
    for directory in t.python_dirs:
        for path in sorted((root / directory).rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            if "__pycache__" not in path.parts and rel not in t.exclude:
                yield rel


def apply(root, t):
    t.root = root
    find_import_roots(root, t)
    errors = validate(t)
    rewritten, sources = {}, {}
    for rel in python_files(root, t):
        try:
            sources[rel] = Source((root / rel).read_text(encoding="utf-8"), rel)
        except SyntaxError as exc:
            errors.append(f"syntax error: {rel}: {exc}")
    find_explicit_params(sources.values(), t)
    for rel, src in sources.items():
        errors += collisions(src, t, rel)
    moves = []
    for key in sorted(t.paths, key=lambda k: k.count("/"), reverse=True):
        old = root / key
        new = old.parent / t.paths[key]
        if old.exists() and new != old:
            if new.exists():
                errors.append(f"target exists: {key} -> {t.paths[key]}")
            moves.append((old, new))
    if errors:
        raise TableError("\n".join(errors))
    for rel, src in sources.items():
        text = rewrite_python(src, t, [rel, map_path(rel, t)])
        if text != src.text:
            rewritten[map_path(rel, t)] = text
    for old, new in moves:
        old.rename(new)
    for rel, text in rewritten.items():
        (root / rel).write_text(text, encoding="utf-8")
    for pattern in t.text_globs:
        for path in sorted(root.glob(pattern)):
            text = path.read_text(encoding="utf-8")
            new = rewrite_prose(text, t)
            if new != text:
                path.write_text(new, encoding="utf-8")
    print(f"apply: {len(moves)} paths moved, {len(rewritten)} Python files rewritten", file=sys.stderr)


def findings(root, t):
    """Yield (kind, subject, location) for everything that is German but not covered by the tables."""
    seen = set()
    t.root = root
    find_import_roots(root, t)

    def words(name, location):
        german = False
        for word in split_words(name):
            if t.german_word(word):
                german = True
            elif word.lower() not in t.english and len(word) > 2 and ("word", word.lower()) not in seen:
                seen.add(("word", word.lower()))
                yield ("unclassified-word", word.lower(), location)
        if german:
            yield ("german", name, location)

    sources = [Source((root / rel).read_text(encoding="utf-8"), rel) for rel in python_files(root, t)]
    find_explicit_params(sources, t)
    for src in sources:
        rel = src.rel
        protected, _ = classify(src, t)
        for tok in src.tokens:
            name = tok.string
            if tok.type != tokenize.NAME or keyword.iskeyword(name) or tok.start in protected or name in t.keep:
                continue
            location = f"{rel}:{tok.start[0]}"
            if name in t.identifiers:
                if ("pending", name) not in seen:
                    seen.add(("pending", name))
                    yield ("pending-rename", name, location)
                continue
            for kind, subject, loc in words(name, location):
                if kind == "german":
                    if ("ident", subject) not in seen:
                        seen.add(("ident", subject))
                        yield ("unmapped-identifier", subject, loc)
                else:
                    yield kind, subject, loc
    dirs = {str(Path(rel).parent) for rel in python_files(root, t)}
    paths = sorted({p for d in dirs for p in _parents(d)} | set(python_files(root, t)))
    for rel in paths:
        if rel in t.paths or rel + ".py" in t.paths:  # the item itself is renamed; parents are checked apart
            yield ("pending-move", rel, rel)
            continue
        for kind, subject, loc in words(Path(rel).name.removesuffix(".py"), rel):
            yield ("unmapped-path", rel, rel) if kind == "german" else (kind, subject, loc)


def _parents(rel):
    parts = rel.split("/")
    return ["/".join(parts[:i + 1]) for i in range(len(parts))]


def check(root, t):
    count = 0
    for kind, subject, location in findings(root, t):
        count += 1
        print(f"{kind} {subject} {location}" if subject != location else f"{kind} {subject}")
    print(f"check: {count} findings", file=sys.stderr)
    return 1 if count else 0


def draft(name, t):
    out = []
    for word in WORDS.findall(name):
        english = t.german_word(word) if not word.startswith("_") and not word.isdigit() else None
        if english is None:
            out.append(word)
        elif word.isupper() and (len(word) > 1 or name.isupper()):
            out.append(english.upper())
        elif word[0].isupper():
            out.append("".join(w.capitalize() for w in english.split("_")))
        else:
            out.append(english)
    return "".join(out)


def propose(root, t):
    identifiers, paths = {}, {}
    for kind, subject, _ in findings(root, t):
        if kind == "unmapped-identifier":
            identifiers[subject] = draft(subject, t)
        elif kind == "unmapped-path":
            paths[subject] = draft(Path(subject).stem, t) + Path(subject).suffix
    print("# Drafts from english_words.toml: review every line before adding it to english_names.toml.")
    print("[paths]")
    for key in sorted(paths):
        print(f'"{key}" = "{paths[key]}"')
    print("\n[identifiers]")
    for key in sorted(identifiers):
        bare = re.fullmatch(r"[A-Za-z0-9_-]+", key)
        print(f'{key if bare else f"{key!r}"} = "{identifiers[key]}"')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("apply", "check", "propose"))
    parser.add_argument("--root", type=Path, default=HERE.parents[1], help="repository root (default: this repo)")
    parser.add_argument("--names", type=Path, default=HERE / "english_names.toml")
    parser.add_argument("--words", type=Path, default=HERE / "english_words.toml")
    args = parser.parse_args(argv)
    try:
        tables = load_tables(args.names, args.words)
        if args.command == "apply":
            apply(args.root.resolve(), tables)
            return 0
        return check(args.root.resolve(), tables) if args.command == "check" else propose(args.root.resolve(), tables)
    except (TableError, tomllib.TOMLDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
