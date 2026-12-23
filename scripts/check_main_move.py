"""Verify a move from a Git revision with uv run scripts/check_main_move.py origin/main."""

import ast
import inspect
import io
import json
import subprocess
import sys
import tempfile
import tokenize
from collections import Counter, defaultdict
from pathlib import Path
from types import ModuleType

from split_main import APP, MAIN, MANIFEST, owners, paths
from split_tools import (
    check_bindings,
    check_declared,
    check_headers,
    global_names,
    method_pair,
    segment,
)

MODULE = "editor_gui.main"
PACKAGE = "editor_gui.app"


def module(group):
    return MODULE if group == "main" else f"{PACKAGE}.{group}"


def test_patches(path, tree, lookups):
    aliases = {"main": MODULE}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                aliases[a.asname or a.name] = a.name
        if isinstance(node, ast.ImportFrom):
            for a in node.names:
                aliases[a.asname or a.name] = f"{node.module}.{a.name}"
    errors = []
    # Audit module-level patches separately from each test and fixture.
    module_scope = ast.Module(
        body=[
            n
            for n in tree.body
            if not isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        ],
        type_ignores=[],
    )
    for scope in [module_scope, *ast.walk(tree)]:
        if scope is not module_scope and not isinstance(
            scope, (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue
        targets = defaultdict(set)
        for node in ast.walk(scope):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            call = ast.unparse(node.func).split(".")[-1]
            first = node.args[0]
            if call not in ("patch", "object", "setattr", "patch_app_global"):
                continue
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                where, _, key = first.value.rpartition(".")
            elif len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                key = node.args[1].value
                where = ast.unparse(first)
                where = aliases.get(where, where)
                if call == "patch_app_global":
                    where = "*"
            else:
                continue
            targets[key].add(where)
        for key, locations in targets.items():
            missing = lookups[key] - locations
            if MODULE in locations and "*" not in locations and missing:
                errors.append(
                    (str(path), getattr(scope, "name", "module"), key, sorted(missing))
                )
    return errors


def audit(lookups):
    errors = []
    names = set()
    for file in subprocess.check_output(
        ["git", "ls-files", "*.py"], text=True
    ).splitlines():
        path = Path(file)
        if not path.exists():
            continue
        data = path.read_bytes()
        if b"main" not in data:
            continue
        tree = ast.parse(data)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level:
                    mod = ".".join((*path.parts[: -node.level], mod))
                if mod == MODULE or mod.endswith("." + MODULE):
                    names.update(a.name for a in node.names)
        if "tests" in path.parts or path.name.startswith("test_"):
            errors.extend(test_patches(path, tree, lookups))
    assert not errors, errors
    assert not names - vars(sys.modules[MODULE]).keys(), (
        names - vars(sys.modules[MODULE]).keys()
    )
    print(len(names), "imports and test patches verified")


def startup(source):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "main.py"
        path.write_text(source)
        code = """
import sys,json
from pathlib import Path
from unittest.mock import patch
import editor_gui
editor_gui.__path__.insert(0, str(Path.cwd()))
import editor_gui.main
before=sorted(sys.modules)
with patch('editor_gui.main.load_master',side_effect=OSError):
    editor_gui.main.KnxGuiApp(Path('catalog.xknxcatalog'))
print(json.dumps([before,sorted(sys.modules)]))
"""
        output = subprocess.check_output(
            [sys.executable, "-c", code], cwd=tmp, text=True
        )
        return json.loads(output.splitlines()[-1])


def inventory(sources, classes):
    nodes = Counter()
    comments = Counter()
    for group, source in sources.items():
        lines = source.splitlines(keepends=True)
        comments.update(
            t.string
            for t in tokenize.generate_tokens(io.StringIO(source).readline)
            if t.type == tokenize.COMMENT
        )
        check_headers(source, classes)
        for n in ast.parse(source).body:
            if isinstance(n, ast.ClassDef) and n.name == "Declared":
                check_declared(n)
            elif isinstance(n, ast.ClassDef) and (
                n.name == "KnxGuiApp" or n.name.endswith("Mixin")
            ):
                for m in n.body:
                    nodes["member", ast.dump(m), segment(lines, m)] += 1
            elif isinstance(n, (ast.ImportFrom, ast.Import)):
                continue
            elif group == "_declared" and isinstance(n, ast.If):
                assert ast.unparse(n.test) == "TYPE_CHECKING" and not n.orelse
                assert all(
                    isinstance(item, (ast.ImportFrom, ast.Import)) for item in n.body
                )
            else:
                nodes["top", ast.dump(n), segment(lines, n)] += 1
    assert not classes, classes
    return nodes, comments


def runtime(original):
    import editor_gui.main as current

    base = ModuleType("editor_gui.main_before")
    base.__package__ = "editor_gui"
    base.__file__ = current.__file__
    sys.modules[base.__name__] = base
    exec(compile(original, str(MAIN), "exec"), vars(base))
    app = current.KnxGuiApp
    equivalents = {"KnxGuiApp": (base.KnxGuiApp, app)}
    for name, g in owners(2).items():
        old = getattr(base, name)
        new = getattr(sys.modules[module(g)], name)
        if not name.startswith("_"):
            assert getattr(current, name) is new
        assert type(old) is type(new), name
        if name in {"_DOCK_LABELS", "_ELEMENT_TITLES"}:
            assert old.keys() == new.keys(), name
            for key, fn in old.items():
                other = new[key]
                assert fn.__code__.co_code == other.__code__.co_code, key
                assert fn.__code__.co_names == other.__code__.co_names, key
                assert inspect.getclosurevars(fn) == inspect.getclosurevars(other), key
        elif not callable(old):
            assert old == new, name
        equivalents[name] = (old, new)
    for name, value in vars(base).items():
        if not name.startswith("_") and name not in equivalents:
            assert getattr(current, name) is value, name
    lookups = defaultdict(set)
    members = owners(1)

    lines = original.splitlines(keepends=True)

    def verify(node, old, new, group):
        assert segment(lines, node) == inspect.getsource(inspect.unwrap(new)), node.name
        check_bindings(old, new, node, equivalents)
        if group != "main":
            for key in global_names(inspect.unwrap(new).__code__):
                lookups[key].add(module(group))

    for node in ast.parse(original).body:
        if isinstance(node, ast.ClassDef) and node.name == "KnxGuiApp":
            for m in node.body:
                group = members[m.name]
                owner = getattr(sys.modules[module(group)], MANIFEST[group][0])
                assert [
                    c for c in app.__mro__ if c is not object and m.name in vars(c)
                ] == [owner], m.name
                old, new = method_pair(base.KnxGuiApp, app, m)
                verify(m, old, new, group)
        elif isinstance(node, ast.ClassDef):
            for method in node.body:
                if isinstance(method, ast.FunctionDef):
                    verify(
                        method,
                        *method_pair(*equivalents[node.name], method),
                        owners(2)[node.name],
                    )
        elif isinstance(node, ast.FunctionDef):
            verify(node, *equivalents[node.name], owners(2)[node.name])
    audit(lookups)


def main(base):
    original = subprocess.check_output(["git", "show", f"{base}:{MAIN}"], text=True)
    expected = inventory({"main": original}, {"KnxGuiApp": []})
    classes = {
        entry[0]: ["Declared"] for group, entry in MANIFEST.items() if group != "main"
    }
    classes["KnxGuiApp"] = [*classes, "Declared"]
    classes["Declared"] = []
    sources = {g: p.read_text() for g, p in paths().items()}
    sources["_declared"] = (APP / "_declared.py").read_text()
    assert not (APP / "__init__.py").read_bytes()
    # Two imports of the shared private popup helper keep its original name.
    expected[1]["# pyright: ignore[reportPrivateUsage]"] += 2
    actual = inventory(sources, classes)
    for a, b in zip(expected, actual, strict=True):
        assert a == b, (str(a - b)[:400], str(b - a)[:400])
    print(
        len(owners(1)), "members, helpers, comments, headers and declarations verified"
    )
    runtime(original)
    for old, new in zip(startup(original), startup(MAIN.read_text()), strict=True):
        delta = set(new) - set(old)
        assert not set(old) - set(new) and all(
            n == PACKAGE or n.startswith(PACKAGE + ".") for n in delta
        ), (set(old) - set(new), delta)
        print(len(old), "startup imports, added", sorted(delta))


if __name__ == "__main__":
    main(sys.argv[1])
