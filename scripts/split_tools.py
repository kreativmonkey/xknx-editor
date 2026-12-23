"""Common source extraction, stub generation and move checks for GUI mixins."""

import ast
import dis
import inspect
import json
import re
import subprocess
from tempfile import NamedTemporaryFile
from textwrap import indent
from types import CodeType, FunctionType
from typing import Any


def first_line(node):
    return min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])


def segment(lines, node):
    return "".join(lines[first_line(node) - 1 : node.end_lineno])


def reveal(path, cls, keys):
    """Ask pyright outside __init__ so flow narrowing doesn't leak into the declarations."""
    probe = "    def _probe(self) -> None:\n" + "".join(
        f"        reveal_type(self.{key})\n" for key in sorted(keys)
    )
    lines = path.read_text().splitlines(keepends=True)
    lines.insert(cls.end_lineno, "\n" + probe)
    with NamedTemporaryFile(mode="w", dir=path.parent, suffix=".py") as tmp:
        tmp.writelines(lines)
        tmp.flush()
        result = subprocess.run(
            ["pyright", "--outputjson", tmp.name], capture_output=True, text=True
        )
    return {
        match[1]: match[2]
        for d in json.loads(result.stdout)["generalDiagnostics"]
        if (match := re.fullmatch(r'Type of "self\.(\w+)" is "(.+)"', d["message"]))
    }


def declarations(methods, owners, fields):
    shared = {
        ref.attr
        for name, method in methods.items()
        for ref in ast.walk(method)
        if isinstance(ref, ast.Attribute)
        and isinstance(ref.value, ast.Name)
        and ref.value.id == "self"
        and owners.get(ref.attr, owners["__init__"]) != owners[name]
    }
    items = [f"{key}: {fields[key]}" for key in sorted(shared - owners.keys())]
    for key in sorted(shared & owners.keys()):
        method = methods[key]
        method.body = [ast.Expr(ast.Constant(...))]
        items.append(ast.unparse(method))
    return (
        "class Declared:\n    if TYPE_CHECKING:\n"
        + indent("\n".join(items), "        ")
        + "\n"
    )


def check_declared(cls: ast.ClassDef) -> None:
    (block,) = cls.body
    assert isinstance(block, ast.If) and not block.orelse
    assert isinstance(block.test, ast.Name) and block.test.id == "TYPE_CHECKING"
    for item in block.body:
        if isinstance(item, ast.AnnAssign):
            assert item.value is None
        else:
            assert isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            (body,) = item.body
            assert isinstance(body, ast.Expr) and isinstance(body.value, ast.Constant)
            assert body.value.value is Ellipsis


def check_headers(source: str, expected: dict[str, list[str]]) -> None:
    for node in ast.parse(source).body:
        if not isinstance(node, ast.ClassDef) or node.name not in expected:
            continue
        bases = expected.pop(node.name)
        node.body = [ast.Pass()]
        header = ast.parse(f"class {node.name}({', '.join(bases)}): pass").body[0]
        assert ast.dump(node) == ast.dump(header), (
            f"Unexpected class header: {ast.unparse(node)}"
        )


def global_names(code: CodeType) -> set[str]:
    # co_names also contains attributes and imports, so select actual global lookups.
    names = {
        str(op.argval)
        for op in dis.get_instructions(code)
        if op.opname in {"LOAD_GLOBAL", "LOAD_NAME", "LOAD_FROM_DICT_OR_GLOBALS"}
    }
    for const in code.co_consts:
        if isinstance(const, CodeType):
            names.update(global_names(const))
    return names


def check_bindings(
    old: Any,
    new: Any,
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    equivalents: dict[str, tuple[Any, Any]],
) -> None:
    if inspect.ismethod(old) and inspect.ismethod(new):
        old, new = old.__func__, new.__func__
    old, new = inspect.unwrap(old), inspect.unwrap(new)
    assert isinstance(old, FunctionType) and isinstance(new, FunctionType), node.name
    names = global_names(old.__code__)
    assert names == global_names(new.__code__), node.name
    defaults = [*node.args.defaults, *node.args.kw_defaults]
    for expr in defaults:
        if expr is not None:
            # Inspect the compiled expression so lambda parameters stay local.
            names.update(
                global_names(compile(ast.Expression(expr), "<default>", "eval"))
            )
    missing = object()
    for key in sorted(names):
        before = old.__globals__.get(key, old.__builtins__.get(key, missing))
        after = new.__globals__.get(key, new.__builtins__.get(key, missing))
        assert before is not missing, (node.name, key, "missing global")
        if before is after:
            continue
        assert (
            key in equivalents
            and before is equivalents[key][0]
            and after is equivalents[key][1]
        ), f"{node.name}: global {key} changed from {before!r} to {after!r}"
    params = inspect.signature(new).parameters
    for param, spec in inspect.signature(old).parameters.items():
        value = spec.default
        current = params[param].default
        assert (
            value is current
            or (
                isinstance(value, FunctionType)
                and isinstance(current, FunctionType)
                and value.__name__ == current.__name__ == "<lambda>"
                and value.__code__.co_code == current.__code__.co_code
                and value.__code__.co_consts == current.__code__.co_consts
            )
            or any(value is a and current is b for a, b in equivalents.values())
            or (
                type(value) in (str, bytes, int, float, tuple, frozenset)
                and type(value) is type(current)
                and value == current
            )
        ), (node.name, param, "default")


def method_pair(
    before: type, after: type, node: ast.FunctionDef | ast.AsyncFunctionDef
) -> tuple[Any, Any]:
    old, new = getattr(before, node.name), getattr(after, node.name)
    if isinstance(new, property):
        assert isinstance(old, property)
        setter = any(
            isinstance(d, ast.Attribute) and d.attr == "setter"
            for d in node.decorator_list
        )
        return (old.fset, new.fset) if setter else (old.fget, new.fget)
    return old, new
