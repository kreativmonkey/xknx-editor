"""Verify the split against a Git revision: uv run scripts/check_service_move.py BASE."""

import ast
import dis
import inspect
import subprocess
import sys
from collections import Counter
from importlib import import_module
from pathlib import Path
from types import CodeType, FunctionType, ModuleType
from typing import Any
from unittest.mock import patch

from split_project_service import (
    FIFTH,
    FIFTH_B,
    FIFTH_B_HELPERS,
    FIFTH_HELPERS,
    FIRST,
    FOURTH,
    FOURTH_B,
    FOURTH_B_HELPERS,
    FOURTH_HELPERS,
    PACKAGE,
    RULES,
    SECOND,
    THIRD,
    THIRD_HELPERS,
    VIEW_SOURCES,
    exports,
    fifth_manifest,
    fourth_manifest,
    manifest,
    third_manifest,
)

SERVICE = Path("apps/editor-gui/src/editor_gui/plugins/project/service.py")
MODULE = "editor_gui.plugins.project.service"


def segment(lines: list[str], node: ast.stmt) -> str:
    first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
    return "".join(lines[first - 1 : node.end_lineno])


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
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.AnnAssign,
    equivalents: dict[str, tuple[Any, Any]],
) -> None:
    if inspect.ismethod(old) and inspect.ismethod(new):
        old, new = old.__func__, new.__func__
    old, new = inspect.unwrap(old), inspect.unwrap(new)
    label = ast.unparse(node.target) if isinstance(node, ast.AnnAssign) else node.name
    assert isinstance(old, FunctionType) and isinstance(new, FunctionType), label
    names = global_names(old.__code__)
    assert names == global_names(new.__code__), label
    defaults = (
        []
        if isinstance(node, ast.AnnAssign)
        else [*node.args.defaults, *node.args.kw_defaults]
    )
    for expr in defaults:
        if expr is not None:
            names.update(n.id for n in ast.walk(expr) if isinstance(n, ast.Name))
    missing = object()
    for key in sorted(names):
        before = old.__globals__.get(key, old.__builtins__.get(key, missing))
        after = new.__globals__.get(key, new.__builtins__.get(key, missing))
        assert before is not missing, (label, key, "missing global")
        if key == "__name__":
            # Python sets __module__ on a class defined inside a moved method.
            assert before == old.__module__ and after == new.__module__
            assert not any(
                isinstance(n, ast.Name) and n.id == key for n in ast.walk(node)
            )
            continue
        if before is after:
            continue
        assert (
            key in equivalents
            and before is equivalents[key][0]
            and after is equivalents[key][1]
        ), f"{label}: global {key} changed from {before!r} to {after!r}"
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
        ), (label, param, "default")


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


def check_runtime(
    original: str,
    second: bool,
    downloads: str,
    fourth: bool,
    part_b: bool,
    fifth: bool,
    final: bool,
) -> None:
    from editor_gui.plugins.project import service

    base = ModuleType(MODULE + "_before")
    base.__package__ = service.__package__
    base.__file__ = str(SERVICE)
    sys.modules[base.__name__] = base
    replacements = {}
    previous = ModuleType(PACKAGE + ".downloads_before")
    if downloads:
        previous.__package__ = PACKAGE
        sys.modules[previous.__name__] = previous
        exec(compile(downloads, "downloads.py", "exec"), vars(previous))
        replacements[PACKAGE + ".downloads"] = previous
    with patch.dict(sys.modules, replacements):
        exec(compile(original, str(SERVICE), "exec"), vars(base))
    mixins, members, helper_names = (
        fifth_manifest(final)
        if fifth
        else fourth_manifest(part_b)
        if fourth
        else third_manifest()
        if downloads
        else manifest(second)
    )
    helpers = {
        key: PACKAGE if group == "__init__" else f"{PACKAGE}.{group}"
        for group, keys in helper_names.items()
        for key in keys
    }
    owners = {
        key: mixins.get(group, "ProjectService")
        for group, keys in members.items()
        for key in keys
    }
    tree = ast.parse(original)
    lines = original.splitlines(keepends=True)
    equivalents: dict[str, tuple[Any, Any]] = {}
    for item in tree.body:
        if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            key = item.name
            module = helpers.get(key, MODULE)
            value = vars(sys.modules[module])[key]
            assert value.__module__ == module and value.__name__ == key, key
            equivalents[key] = (vars(base)[key], value)
        elif isinstance(item, (ast.Assign, ast.AnnAssign)):
            target = item.targets[0] if isinstance(item, ast.Assign) else item.target
            if isinstance(target, ast.Name):
                key = target.id
                value = vars(sys.modules[helpers.get(key, MODULE)])[key]
                before = vars(base)[key]
                if key == "_HISTORY_LABELS":
                    assert before.keys() == value.keys()
                    for event, fn in before.items():
                        assert value[event].__name__ == fn.__name__, event
                        assert value[event].__code__.co_code == fn.__code__.co_code, (
                            event
                        )
                else:
                    assert type(before) is type(value) and before == value, key
                equivalents[key] = (before, value)
    for item in tree.body:
        if (
            isinstance(item, ast.AnnAssign)
            and ast.unparse(item.target) == "_HISTORY_LABELS"
        ):
            old_labels, new_labels = equivalents["_HISTORY_LABELS"]
            for event, fn in old_labels.items():
                check_bindings(fn, new_labels[event], item, equivalents)
    if downloads:
        current = sys.modules[PACKAGE + ".downloads"]
        rules = sys.modules[PACKAGE + ".security_rules"]
        for key in [
            "IpSettings",
            "_ALL_LOADED",
            "_COMMISSIONING_BY_SCOPE",
            "_parse_individual_address",
        ]:
            equivalents[key] = (vars(previous)[key], vars(current)[key])
        for key in ("_ALL_LOADED", "_COMMISSIONING_BY_SCOPE"):
            assert vars(previous)[key] == vars(current)[key]
        for key in RULES:
            equivalents[key] = (vars(previous)[key], vars(rules)[key])
        for item in ast.parse(downloads).body:
            if isinstance(item, ast.FunctionDef):
                target = rules if item.name in RULES else current
                check_bindings(
                    vars(previous)[item.name],
                    vars(target)[item.name],
                    item,
                    equivalents,
                )
            elif isinstance(item, ast.ClassDef):
                for method in item.body:
                    if isinstance(method, ast.FunctionDef):
                        check_bindings(
                            getattr(vars(previous)[item.name], method.name),
                            getattr(vars(current)[item.name], method.name),
                            method,
                            equivalents,
                        )
    for item in tree.body:
        if isinstance(item, ast.ClassDef) and item.name in helpers:
            old_class, new_class = equivalents[item.name]
            for method in item.body:
                if isinstance(method, ast.FunctionDef):
                    check_bindings(
                        *method_pair(old_class, new_class, method),
                        method,
                        equivalents,
                    )
    for item in tree.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            check_bindings(*equivalents[item.name], item, equivalents)
        if not isinstance(item, ast.ClassDef) or item.name != "ProjectService":
            continue
        for node in item.body:
            if isinstance(node, ast.Assign):
                name = ast.unparse(node.targets[0])
            else:
                assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                name = node.name
            matches = [
                cls
                for cls in service.ProjectService.__mro__
                if cls is not object and name in vars(cls)
            ]
            assert len(matches) == 1 and matches[0].__name__ == owners[name], (
                name,
                matches,
            )
            owner = matches[0]
            text = segment(lines, node)
            if isinstance(node, ast.Assign):
                assert text in inspect.getsource(owner)
                continue
            old, new = method_pair(base.ProjectService, owner, node)
            assert inspect.getsource(new) == text, name
            check_bindings(old, new, node, equivalents)


def inventory(
    source: str, group: str = "", third: bool = False, final: bool = False
) -> Counter[tuple[str, str, str]]:
    lines = source.splitlines(keepends=True)
    found: Counter[tuple[str, str, str]] = Counter()
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef) and node.name == "Declared":
            check_declared(node)
        elif isinstance(node, ast.ClassDef) and (
            node.name == "ProjectService" or node.name.endswith("Mixin")
        ):
            for member in node.body:
                text = segment(lines, member)
                found["member", ast.dump(member, include_attributes=False), text] += 1
        elif isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "__all__":
            if group in FIFTH_HELPERS or group in FIFTH_B_HELPERS:
                keys = [*(FIFTH_HELPERS | FIFTH_B_HELPERS)[group]]
                if final and group == "views":
                    keys.extend(k for names in VIEW_SOURCES.values() for k in names)
                if group in (FIFTH | FIFTH_B):
                    keys.append((FIFTH | FIFTH_B)[group])
            elif group in FOURTH_B:
                keys = [FOURTH_B[group], *FOURTH_B_HELPERS[group]]
            elif group in FOURTH:
                keys = [FOURTH[group], *FOURTH_HELPERS[group]]
                if group == "group_links":
                    keys.extend(
                        [
                            "CouplerWithoutFilterTable",
                            "GroupAddressUse",
                            "ObjectsChanged",
                        ]
                    )
                if group == "navigation":
                    keys.append("ObjectRequest")
            elif group in THIRD_HELPERS:
                keys = [
                    k
                    for k in THIRD_HELPERS[group]
                    if k not in {"_LOST_BY_RESET", "_application_flags"}
                ]
                if group == "security":
                    keys.append("OutgrownTables")
                if group == "security_rules":
                    keys.extend(["SENDING_FLAGS", "flags_let_send"])
                if group in THIRD:
                    keys.append(THIRD[group])
            else:
                keys = [SECOND[group], *exports(group)]
                if group == "plugin_copy":
                    keys.extend(
                        ["OnLost", "OwnSettings", "PluginData", "not_copied_text"]
                    )
                if group == "carry_over":
                    keys.extend(["CopiedData", "DevicePlace", "ObjectSettings"])
                if group == "downloads":
                    keys.append("RouterWithoutSecuredRouting")
                if third and group == "downloads":
                    keys = [k for k in keys if k not in RULES]
            assert sorted(ast.literal_eval(node.value)) == sorted(keys), group
        elif isinstance(node, ast.If):
            assert (
                isinstance(node.test, ast.Name)
                and node.test.id == "TYPE_CHECKING"
                and not node.orelse
            ), f"Unexpected top-level if: {ast.unparse(node.test)}"
            assert all(isinstance(n, (ast.Import, ast.ImportFrom)) for n in node.body)
        elif not isinstance(node, (ast.Import, ast.ImportFrom)):
            found[
                "top", ast.dump(node, include_attributes=False), segment(lines, node)
            ] += 1
    return found


def imported_names() -> set[str]:
    names: set[str] = set()
    for path in subprocess.check_output(
        ["git", "ls-files", "*.py"], text=True
    ).splitlines():
        source = Path(path).read_bytes()
        if b"service" not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = node.module or ""
            if node.level:
                package = Path(path).parts[: -node.level]
                module = ".".join((*package, module))
            if module == MODULE or module.endswith("." + MODULE):
                names.update(alias.name for alias in node.names)
    return names


def check_view_move(previous: str, group: str, path: Path) -> None:
    from editor_gui.plugins.project.service_mixins import views

    current = import_module(f"{PACKAGE}.{group}")
    old = ModuleType(current.__name__ + "_before")
    old.__package__ = PACKAGE
    sys.modules[old.__name__] = old
    exec(compile(previous, str(path), "exec"), vars(old))
    moved = VIEW_SOURCES.get(group, [])
    equivalents: dict[str, tuple[Any, Any]] = {}
    for item in ast.parse(previous).body:
        if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.Assign, ast.AnnAssign)):
            key = (
                item.name
                if isinstance(item, (ast.ClassDef, ast.FunctionDef))
                else ast.unparse(
                    item.targets[0] if isinstance(item, ast.Assign) else item.target
                )
            )
            if key == "__all__":
                continue
            before, after = vars(old)[key], vars(current)[key]
            if key in moved:
                assert after is vars(views)[key] and after.__module__ == views.__name__
            elif isinstance(item, (ast.ClassDef, ast.FunctionDef)):
                assert after.__module__ == current.__name__
            else:
                assert before == after
            equivalents[key] = (before, after)
    for item in ast.parse(previous).body:
        if isinstance(item, ast.FunctionDef):
            check_bindings(*equivalents[item.name], item, equivalents)
        if isinstance(item, ast.ClassDef):
            for method in item.body:
                if isinstance(method, ast.FunctionDef):
                    check_bindings(
                        *method_pair(*equivalents[item.name], method),
                        method,
                        equivalents,
                    )


def main(base: str) -> None:
    original = subprocess.check_output(["git", "show", f"{base}:{SERVICE}"], text=True)
    cls = next(
        node
        for node in ast.parse(original).body
        if isinstance(node, ast.ClassDef) and node.name == "ProjectService"
    )
    second = bool(cls.bases)
    third = len(cls.bases) == len(FIRST) + len(SECOND) + 1
    downloads = ""
    fifth = len(cls.bases) >= len(FIRST | SECOND | THIRD | FOURTH | FOURTH_B) + 1
    final = (
        len(cls.bases) == len(FIRST | SECOND | THIRD | FOURTH | FOURTH_B | FIFTH) + 1
    )
    part_b = len(cls.bases) >= len(FIRST | SECOND | THIRD | FOURTH) + 1
    fourth = len(cls.bases) >= len(FIRST | SECOND | THIRD) + 1
    prior = FIRST | SECOND | THIRD if fourth else FIRST | SECOND if third else FIRST
    if part_b:
        prior.update(FOURTH)
    if fifth:
        prior.update(FOURTH_B)
    if final:
        prior.update(FIFTH)
    mixins, members, _ = (
        fifth_manifest(final)
        if fifth
        else fourth_manifest(part_b)
        if fourth
        else third_manifest()
        if third
        else manifest(second)
    )
    check_headers(
        original, {"ProjectService": [*prior.values(), "Declared"] if second else []}
    )
    headers = {
        "ProjectService": [*mixins.values(), "Declared"],
        "Declared": [],
        **{name: ["Declared"] for name in mixins.values()},
    }
    expected = inventory(original)
    current: Counter[tuple[str, str, str]] = Counter()
    comments = Counter(
        line for line in original.splitlines() if line.lstrip().startswith("#")
    )
    if second:
        for group in [
            "__init__",
            "_declared",
            *prior,
            *(["security_rules"] if fourth else []),
            *(["device_compute", "views"] if final else []),
        ]:
            path = SERVICE.with_name("service_mixins") / f"{group}.py"
            previous = subprocess.check_output(
                ["git", "show", f"{base}:{path}"], text=True
            )
            if third and group == "downloads":
                downloads = previous
            elif group == "security_rules" and fifth and not final:
                assert path.read_text() == previous.replace(
                    "    from editor_gui.plugins.project.service import ProjectService",
                    f"    from {PACKAGE}._declared import (\n        Declared as ProjectService,\n    )",
                )
            elif final and group in {*VIEW_SOURCES, "views"}:
                check_view_move(previous, group, path)
            elif group != "_declared":
                assert previous == path.read_text(), path
            expected.update(inventory(previous, group, fourth))
            comments.update(
                line for line in previous.splitlines() if line.lstrip().startswith("#")
            )
    for path in [SERVICE, *SERVICE.with_name("service_mixins").glob("*.py")]:
        source = path.read_text()
        check_headers(source, headers)
        current.update(inventory(source, path.stem, third or fourth, final))
        comments.subtract(source.splitlines())
    assert not headers, headers
    assert not +comments, +comments
    for key, count in expected.items():
        assert current[key] == count == 1, (key[2][:100], current[key], count)
    assert not current - expected, [key[2][:100] for key in current - expected]
    check_runtime(original, second, downloads, fourth, part_b, fifth, final)
    from editor_gui.plugins.project import service

    if second:
        for group, owner in prior.items():
            mixin = vars(sys.modules[f"{PACKAGE}.{group}"])[owner]
            for key in members[group]:
                assert [
                    c for c in service.ProjectService.__mro__ if key in vars(c)
                ] == [mixin], key
        for group in SECOND:
            for key in exports(group):
                if (third or fourth) and (key in RULES or key == "_ALL_LOADED"):
                    continue
                reader = (
                    sys.modules[f"{PACKAGE}.device_views"]
                    if fifth
                    and key in {"_qualified_com_object_ref", "_device_source_key"}
                    else sys.modules[f"{PACKAGE}.group_links"]
                    if fourth and key == "_parse_individual_address"
                    else service
                )
                assert (
                    vars(reader)[key] is vars(sys.modules[f"{PACKAGE}.{group}"])[key]
                ), key
    if third or fourth:
        for group, keys in (
            THIRD_HELPERS
            | (FOURTH_HELPERS if fourth else {})
            | (FOURTH_B_HELPERS if part_b else {})
            | (FIFTH_HELPERS if fifth else {})
            | (FIFTH_B_HELPERS if final else {})
        ).items():
            for key in keys:
                if not key.startswith("_"):
                    assert (
                        vars(service)[key]
                        is vars(sys.modules[f"{PACKAGE}.{group}"])[key]
                    ), key
    names = imported_names()
    assert not names - vars(service).keys(), names - vars(service).keys()
    count = Counter(key[0] for key in expected)
    print(
        f"{count['member']} members and {count['top']} top-level nodes match AST and source exactly."
    )
    print(
        f"Comments, class headers, Declared, global bindings, defaults, runtime ownership and source, and {len(names)} imported names verified."
    )


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except AssertionError as error:
        raise SystemExit(f"Move rejected: {str(error) or 'invariant failed'}") from None
