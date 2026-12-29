"""Project the active product UI into plain values. Never retain a DynamicUI."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from editor_concept import contract as c
from xknxeditor.app.device_channels import instance_label, repeated_labels
from xknxeditor.namespaces.intermediate.access_t import Access
from xknxeditor.prod.parser_v2 import ui

from .common import tr


def parameter(node: ui.UiParameter) -> c.Parameter:
    w = node.widget
    row = c.Parameter(
        ref_id=node.ref_id,
        label=node.label,
        kind="unsupported",
        value=node.value,
        shown=node.value,
        changed=node.default_value != node.value,
        editable=node.access is Access.READ_WRITE,
        choices=[],
        minimum=None,
        maximum=None,
        unit=node.suffix or "",
        help=node.help_context or "",
    )
    if isinstance(w, ui.EnumWidget):
        row["kind"] = "choice"
        for opt in w.choices:
            label = opt.label or opt.icon or str(opt.value)
            row["choices"].append(c.Choice(value=str(opt.value), label=label))
            if str(opt.value) == node.value:
                row["shown"] = label
    elif isinstance(
        w,
        (ui.NumberWidget, ui.NumberSliderWidget, ui.FloatWidget, ui.FloatSliderWidget),
    ):
        row.update(kind="number", minimum=w.min, maximum=w.max)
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
    objects: dict[str, str] = field(default_factory=dict[str, str])
    labels: dict[str, str] = field(default_factory=dict[str, str])
    first_page: dict[str, str] = field(default_factory=dict[str, str])
    names: dict[str, str] = field(default_factory=dict[str, str])

    rendered: dict[str, tuple[str, str]] = field(
        default_factory=dict[str, tuple[str, str]]
    )
    fields: set[str] = field(default_factory=set[str])

    def visit(
        self,
        nodes: Sequence[ui.UiNode],
        parent: str = "",
        channel: str = "",
        children: list[c.Page] | None = None,
        table: ui.UiParameterBlock | None = None,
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
                if inline:
                    self.visit(node.children, parent, channel, children, block)
                    continue
                key = node.id or f"page-{len(self.labels)}"
                while key in self.labels:
                    key += "-"
                label = instance_label(node, repeated)
                self.labels[key] = label
                page = c.Page(id=key, label=label, children=[])
                self.rows[key] = []
                self.visit(
                    node.children,
                    key,
                    key if isinstance(node, ui.UiTab) else channel,
                    page["children"],
                    block,
                )
                if self.rows[key] or page["children"]:
                    if not self.rows[key]:
                        first = page["children"][0]["id"]
                        self.first_page[key] = self.first_page.get(first, first)
                    children.append(page)
                continue
            key = parent or "general"
            if isinstance(node, ui.UiParameter):
                if node.access is Access.NONE:
                    continue
                row = parameter(node)
                if row["kind"] == "text" and re.fullmatch(
                    r"(?:(?:channel|kanal|wippe|rocker|taste|button)[ -]?)?(?:name|bezeichnung|beschriftung|label|description|beschreibung)\s*:?",
                    node.label.strip(),
                    re.I,
                ):
                    for scope in {key, channel} - {""}:
                        if scope in self.fields:
                            self.names.pop(scope, None)
                        elif row["changed"] and node.value.strip():
                            self.names[scope] = node.value.strip()
                        self.fields.add(scope)
                if not node.label.strip() or node.label.startswith("_"):
                    titles: list[str] = []
                    if table and node.cell:
                        for index, labels in zip(
                            node.cell.split(","),
                            (table.row_labels, table.column_headers),
                            strict=False,
                        ):
                            if index.isdecimal() and 0 < int(index) <= len(labels):
                                titles.append(labels[int(index) - 1].strip())
                    row["label"] = " · ".join(filter(None, titles))
                    if not row["label"]:
                        if row["kind"] == "unsupported" and not (
                            row["shown"].strip() or row["help"].strip()
                        ):
                            continue
                        row["editable"] = False
                        row["label"] = tr("Unnamed parameter", "Parameter ohne Namen")
            else:
                if not node.text:
                    continue
                row = c.Parameter(
                    ref_id=node.id,
                    label=node.text,
                    kind="unsupported"
                    if isinstance(node, ui.UiButton)
                    else "heading"
                    if node.hint == "Headline"
                    else "info",
                    value="",
                    shown="",
                    changed=False,
                    editable=False,
                    choices=[],
                    minimum=None,
                    maximum=None,
                    unit="",
                    help="",
                )
            if key not in self.rows:
                self.roots.insert(
                    0, c.Page(id=key, label=tr("General", "Allgemein"), children=[])
                )
                self.rows[key] = []
            self.rows[key].append(row)
