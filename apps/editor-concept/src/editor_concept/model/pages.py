"""Project the active product UI into plain values. Never retain a DynamicUI."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from editor_concept import contract as c
from xknxeditor.app.device_channels import instance_label, repeated_labels
from xknxeditor.app.float_format import format_float
from xknxeditor.app.parameter_search import is_changed
from xknxeditor.namespaces.intermediate.access_t import Access
from xknxeditor.namespaces.intermediate.parameter_block_layout_t import (
    ParameterBlockLayout,
)
from xknxeditor.prod.parser_v2 import ui

from .common import tr

TEXTS = ("info", "heading", "note", "error")
_HINTS = {"Headline": "heading", "Information": "note", "Error": "error"}
_ADDITIONAL = re.compile(r"(?:zusatztext|additional text)\s*:?", re.I)
_NAME = re.compile(
    r"(?:(?:channel|kanal|wippe|rocker|taste|button)[ -]?)?(?:name|bezeichnung|beschriftung|label|description|beschreibung)\s*:?",
    re.I,
)
# The longest text behind a field that is still read as its unit ("min", "x 0.1 K").
_UNIT = 12


def _indent(text: str) -> int:
    """Manufacturers indent a dependent parameter with spaces in front of its name."""
    spaces = len(text) - len(text.lstrip(" "))
    return max(1, spaces // 4) if spaces > 1 else 0


def _row(ref_id: str, label: str) -> c.Parameter:
    return c.Parameter(
        ref_id=ref_id,
        label=" ".join(label.split()),
        own_label="",
        kind="unsupported",
        value="",
        shown="",
        changed=False,
        default="",
        editable=False,
        choices=[],
        minimum=None,
        maximum=None,
        step=None,
        decimal=False,
        radio=False,
        slider=False,
        unit="",
        indent=min(3, _indent(label)),
        cell=None,
        help="",
    )


def _shown(w: ui.Widget, value: str) -> str:
    if isinstance(w, ui.EnumWidget):
        for opt in w.choices:
            if str(opt.value) == value:
                return opt.label or opt.icon or value
    if isinstance(w, ui.CheckBoxWidget):
        on = value in ("1", "true")
        return tr("Enabled", "Aktiviert") if on else tr("Disabled", "Deaktiviert")
    if isinstance(w, (ui.FloatWidget, ui.FloatSliderWidget)):
        return format_float(value)
    return value


def _default(w: ui.Widget, value: str) -> str:
    # Some products declare a default that is none of the choices: a bare number
    # would name nothing the person can pick.
    if isinstance(w, ui.EnumWidget) and value not in {str(o.value) for o in w.choices}:
        return ""
    return _shown(w, value)


def parameter(node: ui.UiParameter) -> c.Parameter:
    w = node.widget
    row = _row(node.ref_id, node.label)
    changed = is_changed(node)
    row.update(
        value=node.value,
        shown=_shown(w, node.value),
        changed=changed,
        default=_default(w, node.default_value) if changed else "",
        editable=node.access is Access.READ_WRITE,
        unit=(node.suffix or "").strip(),
        indent=min(3, row["indent"] + node.indent_level),
        help=node.help_context or "",
    )
    if isinstance(w, ui.EnumWidget):
        row.update(kind="choice", radio=w.radio)
        row["choices"] = [
            c.Choice(value=str(o.value), label=o.label or o.icon or str(o.value))
            for o in w.choices
        ]
    elif isinstance(
        w,
        (ui.NumberWidget, ui.NumberSliderWidget, ui.FloatWidget, ui.FloatSliderWidget),
    ):
        row.update(
            kind="number",
            value=row["shown"],
            minimum=w.min,
            maximum=w.max,
            step=w.increment,
            decimal=isinstance(w, (ui.FloatWidget, ui.FloatSliderWidget)),
            slider=isinstance(w, (ui.NumberSliderWidget, ui.FloatSliderWidget)),
        )
    elif isinstance(w, ui.CheckBoxWidget):
        row["kind"] = "check"
    elif isinstance(w, ui.TextWidget):
        row.update(kind="text", maximum=w.max_length)
    else:
        row["editable"] = False
    return row


@dataclass
class Pages:
    roots: list[c.Page] = field(default_factory=list[c.Page])
    rows: dict[str, list[c.Parameter]] = field(
        default_factory=dict[str, list[c.Parameter]]
    )
    tables: dict[str, list[c.Table]] = field(default_factory=dict[str, list[c.Table]])
    help: dict[str, str] = field(default_factory=dict[str, str])
    objects: dict[str, str] = field(default_factory=dict[str, str])
    labels: dict[str, str] = field(default_factory=dict[str, str])
    first_page: dict[str, str] = field(default_factory=dict[str, str])
    names: dict[str, str] = field(default_factory=dict[str, str])
    additional: dict[str, str] = field(default_factory=dict[str, str])
    name_refs: dict[str, str] = field(default_factory=dict[str, str])

    rendered: dict[str, tuple[str, str]] = field(
        default_factory=dict[str, tuple[str, str]]
    )
    fields: set[str] = field(default_factory=set[str])
    lines: set[str] = field(default_factory=set[str])  # Pages with a line to draw.

    def count_changed(self, pages: list[c.Page] | None = None) -> None:
        """Note on each page how many of its parameters differ from their default."""
        for page in self.roots if pages is None else pages:
            if changed := sum(row["changed"] for row in self.rows[page["id"]]):
                page["changed"] = changed
            self.count_changed(page["children"])

    def visit(
        self,
        nodes: Sequence[ui.UiNode],
        parent: str = "",
        channel: str = "",
        children: list[c.Page] | None = None,
        help: str = "",
    ) -> None:
        if children is None:
            children = self.roots
        repeated = repeated_labels(nodes)
        for node in nodes:
            if isinstance(node, ui.UiComObject):
                self.rendered[node.ref_id] = node.name, node.function_text
                if parent:
                    self.objects.setdefault(node.ref_id, parent)
                continue
            if isinstance(node, (ui.UiTab, ui.UiParameterBlock)):
                if isinstance(node, ui.UiParameterBlock) and node.hidden:
                    continue
                inline = node.independent if isinstance(node, ui.UiTab) else node.inline
                block = node if isinstance(node, ui.UiParameterBlock) else None
                grid = block and block.layout is not ParameterBlockLayout.LIST
                own = (block and block.help_context) or ""
                if inline:
                    if block and grid:
                        self.grid(block, parent, channel, children, own or help)
                    else:
                        self.visit(
                            node.children, parent, channel, children, own or help
                        )
                    continue
                key = node.id or f"page-{len(self.labels)}"
                while key in self.labels:
                    key += "-"
                label = instance_label(node, repeated)
                self.labels[key] = label
                if (
                    isinstance(node, ui.UiTab)
                    and node.empty_name_ref_id
                    and key == node.id
                ):
                    self.name_refs[key] = node.empty_name_ref_id
                page = c.Page(id=key, label=label, children=[])
                self.rows[key] = []
                self.help[key] = own
                scope = key if isinstance(node, ui.UiTab) else channel
                if block and grid:
                    self.grid(block, key, scope, page["children"])
                else:
                    self.visit(node.children, key, scope, page["children"])
                if isinstance(node, ui.UiTab) and (note := self.additional.get(key)):
                    names = (label, self.names.get(key, ""))
                    if any(note.casefold() == name.casefold() for name in names):
                        del self.additional[key]
                    else:
                        page["additional_text"] = note
                if self.rows[key] or page["children"]:
                    if not self.rows[key]:
                        first = page["children"][0]["id"]
                        self.first_page[key] = self.first_page.get(first, first)
                    children.append(page)
                continue
            key = parent or "general"
            row = self.row(node, key, channel, help)
            if row:
                self.append(key, row)
            elif isinstance(node, ui.UiSeparator):
                self.lines.add(key)

    def row(
        self,
        node: ui.UiParameter | ui.UiSeparator | ui.UiButton,
        key: str,
        channel: str,
        help: str,
    ) -> c.Parameter | None:
        """What to show for one node; None for a picture, an empty line and the like."""
        if not isinstance(node, ui.UiParameter):
            if not (node.text or "").strip():
                return None
            row = _row(node.id, node.text or "")
            if isinstance(node, ui.UiSeparator):
                row["kind"] = _HINTS.get(node.hint or "", "info")  # pyright: ignore[reportGeneralTypeIssues]
                # Line breaks structure longer texts.
                row["label"] = "\n".join(
                    " ".join(line.split()) for line in (node.text or "").splitlines()
                ).strip()
            return row
        if node.access is Access.NONE or isinstance(node.widget, ui.PictureWidget):
            return None
        row = parameter(node)
        row["help"] = row["help"] or help
        if row["kind"] == "text" and _NAME.fullmatch(node.label.strip()):
            for scope in {key, channel} - {""}:
                if scope in self.fields:
                    self.names.pop(scope, None)
                elif row["changed"] and node.value.strip():
                    self.names[scope] = node.value.strip()
                self.fields.add(scope)
        if (
            channel
            and row["kind"] == "text"
            and _ADDITIONAL.fullmatch(node.label.strip())
        ):
            # A second matching caption makes the attribution ambiguous,
            # even if only one field differs from its default.
            value = node.value.strip() if row["changed"] else ""
            self.additional[channel] = "" if channel in self.additional else value
        if row["label"].startswith("_"):
            row["label"] = ""
        if (
            not row["label"]
            and node.access is Access.READ
            and row["kind"] != "check"
            and row["shown"].strip()
        ):
            # Some products choose a text to show by a parameter nobody can set.
            text = _row(node.ref_id, row["shown"])
            text.update(kind="info", help=row["help"])
            return text
        return row

    def append(self, key: str, row: c.Parameter) -> None:
        if not row["label"]:
            if row["kind"] == "unsupported" and not (
                row["shown"].strip() or row["help"].strip()
            ):
                return
            row["editable"] = False
            row["label"] = tr("Unnamed parameter", "Parameter ohne Namen")
        if key not in self.rows:
            self.roots.insert(
                0, c.Page(id=key, label=tr("General", "Allgemein"), children=[])
            )
            self.rows[key] = []
        rows = self.rows[key]
        # Lines only separate: none at an edge, beside a headline or twice in a row.
        if (
            key in self.lines
            and rows
            and "heading" not in (row["kind"], rows[-1]["kind"])
        ):
            line = _row("", "")
            line["kind"] = "ruler"
            rows.append(line)
        self.lines.discard(key)
        rows.append(row)

    def grid(
        self,
        block: ui.UiParameterBlock,
        parent: str,
        channel: str,
        children: list[c.Page],
        help: str = "",
    ) -> None:
        """A table with its headings, or the lines of a form where the product only aligns."""
        key = parent or "general"
        cells: list[tuple[int, int, c.Parameter]] = []
        others: list[ui.UiNode] = []
        for node in block.children:
            place = re.fullmatch(
                r"\s*(\d+)\s*,\s*(\d+)\s*", getattr(node, "cell", "") or ""
            )
            if not place or not isinstance(
                node, (ui.UiParameter, ui.UiSeparator, ui.UiButton)
            ):
                others.append(node)
                continue
            # A cell outside the declared grid lands in its last row or column.
            line = min(int(place[1]), len(block.row_labels) or int(place[1]))
            column = min(int(place[2]), len(block.column_widths) or int(place[2]))
            if row := self.row(node, key, channel, help):
                cells.append((line, column, row))
        if not cells and any(isinstance(x, ui.UiSeparator) for x in block.children):
            self.lines.add(key)
        cells.sort(key=lambda x: x[:2])
        columns = {n: x.strip() for n, x in enumerate(block.column_headers, 1)}
        labels = {n: x.strip() for n, x in enumerate(block.row_labels, 1)}
        headed = any(columns.values()) or any(labels.values())
        first = [x for x in cells if x[0] == cells[0][0]]
        if (
            not headed
            and len(first) > 1
            and all(x[2]["kind"] in ("info", "heading") for x in first)
            and any(
                x[2]["kind"] not in TEXTS and x[1] in {f[1] for f in first}
                for x in cells
            )
        ):
            # Its first row names the columns of the others.
            headed = True
            columns = {x[1]: x[2]["label"] for x in first}
            cells = cells[len(first) :]
        if headed:
            self.table(key, cells, columns, labels, block.collapsed_rows)
        else:
            for line in dict.fromkeys(x[0] for x in cells):
                self.line(key, [x[2] for x in cells if x[0] == line])
        self.visit(others, parent, channel, children, help)

    def table(
        self,
        key: str,
        cells: list[tuple[int, int, c.Parameter]],
        columns: dict[int, str],
        labels: dict[int, str],
        collapsed: frozenset[int],
    ) -> None:
        if not cells:
            return
        used = {x[0] for x in cells}
        tables = self.tables.setdefault(key, [])
        shown = sorted(
            {x[1] for x in cells} | {n for n, text in columns.items() if text}
        )
        for line, column, row in cells:
            row["cell"] = c.Cell(
                table=len(tables), row=line, column=shown.index(column) + 1
            )
            row["indent"] = 0
            row["own_label"] = row["label"]
            titles = [x for x in (labels.get(line), columns.get(column)) if x]
            if row["kind"] not in TEXTS and (len(titles) == 2 or not row["label"]):
                row["label"] = " · ".join(titles)
            self.append(key, row)
        tables.append(
            c.Table(
                columns=[columns.get(n, "") for n in shown],
                rows=[
                    c.TableRow(number=n, label=labels.get(n, ""))
                    for n in range(1, max(used) + 1)
                    if n in used or (labels.get(n) and n not in collapsed)
                ],
            )
        )

    def line(self, key: str, cells: list[c.Parameter]) -> None:
        """One row of a grid without headings: a name, then fields, each with its unit behind."""
        fields = [x for x in cells if x["kind"] not in TEXTS]
        if not fields:
            for row in cells:
                self.append(key, row)
            return
        name: c.Parameter | None = None
        parts: list[c.Parameter] = []
        for row in cells:
            last = parts[-1] if parts else None
            if row["kind"] not in ("info", "heading"):
                parts.append(row)
            elif (
                last
                and last["kind"] in ("number", "text", "choice")
                and not last["unit"]
                and len(row["label"]) <= _UNIT
            ):
                last["unit"] = row["label"]
            elif name is None:
                name = row
            else:
                parts.append(row)
        # Its line breaks only fit the product's own columns.
        title = " ".join((name or fields[0])["label"].split())
        for row in fields:
            row["own_label"] = row["label"]
            if name and name["help"]:
                row["help"] = row["help"] or name["help"]
            if len(parts) == 1 or not row["label"]:
                row["label"] = title
            elif not row["label"].startswith(title):
                row["label"] = f"{title} · {row['label']}"
        if name:
            fields[0]["indent"] = name["indent"]
        if len(parts) > 1:
            tables = self.tables.setdefault(key, [])
            for n, row in enumerate(parts, 1):
                row["cell"] = c.Cell(table=len(tables), row=1, column=n)
            tables.append(c.Table(columns=[], rows=[c.TableRow(number=1, label=title)]))
        for row in parts:
            self.append(key, row)
