"""How the product's own layout reaches the browser."""

from dataclasses import replace

import pytest

from editor_concept import contract as c
from editor_concept.errors import ApiError
from editor_concept.model import Model
from editor_concept.model.pages import Pages, parameter
from editor_concept.model.tests.model_support import loaded
from xknxeditor.namespaces.intermediate import (
    ParameterTypeTypeFloatEncoding,
    ParameterTypeTypeRestrictionBase,
)
from xknxeditor.namespaces.intermediate.access_t import Access
from xknxeditor.namespaces.intermediate.parameter_block_layout_t import (
    ParameterBlockLayout,
)
from xknxeditor.prod.parser_v2 import ui

NUMBER = ui.NumberWidget(0, 100, 5)
CHOICE = ui.EnumWidget(
    (ui.EnumChoice(4, "Off", "a"), ui.EnumChoice(9, "On", "b")),
    ParameterTypeTypeRestrictionBase.VALUE,
    radio=True,
)


def number(ref: str, label: str = "", cell: str | None = None) -> ui.UiParameter:
    return ui.UiParameter(ref, label, "7", NUMBER, "7", cell=cell)


def text(
    ref: str, label: str, cell: str | None = None, hint: str | None = None
) -> ui.UiSeparator:
    return ui.UiSeparator(id=ref, text=label, hint=hint, cell=cell)


def page(*nodes: ui.UiNode) -> Pages:
    pages = Pages()
    pages.visit([ui.UiParameterBlock("p", nodes)])
    return pages


def grid(*nodes: ui.UiNode, **more: object) -> ui.UiParameterBlock:
    block = ui.UiParameterBlock(
        "g", nodes, inline=True, layout=ParameterBlockLayout.GRID
    )
    return replace(block, **more)  # pyright: ignore[reportArgumentType]


def outline(pages: Pages) -> list[tuple[str, str]]:
    return [(row["kind"], row["label"]) for row in pages.rows["p"]]


def test_widgets() -> None:
    row = parameter(ui.UiParameter("a", "Mode", "9", CHOICE, "4", indent_level=1))
    assert (row["value"], row["shown"], row["default"]) == ("9", "On", "Off")
    assert row["changed"] and row["radio"] and row["indent"] == 1
    assert [x["value"] for x in row["choices"]] == ["4", "9"]
    row = parameter(ui.UiParameter("a", "Mode", "9", CHOICE, "6"))
    assert row["changed"] and row["default"] == ""  # No choice of the product.
    row = parameter(ui.UiParameter("a", "    Delay", "7", NUMBER, "7", suffix=" s "))
    assert (row["label"], row["indent"], row["unit"]) == ("Delay", 1, "s")
    assert (row["step"], row["default"], row["slider"]) == (5, "", False)
    assert not row["changed"] and not row["decimal"]
    slider = ui.FloatSliderWidget(
        0, 1, ParameterTypeTypeFloatEncoding.IEEE_754_SINGLE, 0.1
    )
    row = parameter(ui.UiParameter("a", "Level", "0.5", slider, "0.5"))
    assert row["slider"] and row["decimal"] and row["value"] == "0.5"


def test_lines_and_hints() -> None:
    pages = page(
        text("0", ""),
        text("1", "Inputs", hint="Headline"),
        text("2", ""),
        number("a", "First"),
        text("3", ""),
        text("4", " "),
        number("b", "Second"),
        text("5", "Line one\n  line two", hint="Information"),
        text("6", "Too much", hint="Error"),
        text("7", "Plain"),
        ui.UiParameter("i", "", "Chosen text", ui.TextWidget(), access=Access.READ),
        ui.UiParameter("x", "Picture", "1", ui.PictureWidget("pic")),
        text("8", "", hint="HorizontalRuler"),
    )
    # A line separates two things: not at an edge, below a headline or twice.
    assert outline(pages) == [
        ("heading", "Inputs"),
        ("number", "First"),
        ("ruler", ""),
        ("number", "Second"),
        ("note", "Line one\nline two"),
        ("error", "Too much"),
        ("info", "Plain"),
        ("info", "Chosen text"),
    ]


def test_table() -> None:
    pages = page(
        number("a", "Before"),
        grid(
            number("k1", "Use", "1,1"),
            number("k2", "", "2,3"),
            text("t", "none", "3,1"),
            number("out", "Extra", "9,9"),
            number("free", "Without a cell"),
            column_headers=("Use", "Unused", "Combine"),
            column_widths=("33%", "33%", "33%"),
            row_labels=("K1", "K2", "K3", "K4", "K5"),
            collapsed_rows=frozenset({4}),
        ),
    )
    [table] = pages.tables["p"]
    assert table["columns"] == ["Use", "Unused", "Combine"]
    # An empty row stays unless the product folds it away.
    assert [(r["number"], r["label"]) for r in table["rows"]] == [
        (1, "K1"),
        (2, "K2"),
        (3, "K3"),
        (5, "K5"),
    ]
    cells = {r["ref_id"]: (r["label"], r["cell"]) for r in pages.rows["p"]}
    assert cells["k1"] == ("K1 · Use", c.Cell(table=0, row=1, column=1))
    assert cells["k2"] == ("K2 · Combine", c.Cell(table=0, row=2, column=3))
    assert cells["t"] == ("none", c.Cell(table=0, row=3, column=1))
    assert cells["out"][1] == c.Cell(table=0, row=5, column=3)
    assert cells["a"][1] is None and cells["free"] == ("Without a cell", None)


def test_first_row_as_headings() -> None:
    pages = page(
        grid(
            text("h1", "Step", "1,1"),
            text("h2", "Level", "1,2"),
            number("a", "", "2,1"),
            number("b", "", "2,2"),
        )
    )
    assert pages.tables["p"][0]["columns"] == ["Step", "Level"]
    assert [r["label"] for r in pages.rows["p"]] == ["Step", "Level"]


def test_aligned_lines() -> None:
    pages = page(
        grid(
            text("t1", "  Start\n  delay", "1,1"),
            number("min", "", "1,2"),
            text("u1", "min", "1,3"),
            number("s", "Seconds", "1,4"),
            text("u2", "s", "1,5"),
            text("t2", "Level", "2,1"),
            number("level", "", "2,2"),
            text("u3", "%", "2,3"),
            text("t3", "Only a longer text in this line", "3,1"),
        )
    )
    assert pages.tables["p"] == [
        c.Table(columns=[], rows=[c.TableRow(number=1, label="Start delay")])
    ]
    minutes, seconds, level, plain = pages.rows["p"]
    assert (minutes["label"], minutes["unit"]) == ("Start delay", "min")
    assert minutes["indent"] == 1
    assert (seconds["label"], seconds["own_label"]) == (
        "Start delay · Seconds",
        "Seconds",
    )
    assert seconds["cell"] == c.Cell(table=0, row=1, column=2)
    # One field with its unit is a parameter like any other.
    assert (level["label"], level["unit"], level["cell"]) == ("Level", "%", None)
    assert plain["kind"] == "info"


def test_help_of_a_block_reaches_its_parameters() -> None:
    own = replace(number("b", "Own"), help_context="own")
    pages = Pages()
    inline = ui.UiParameterBlock(
        "i", (number("a", "First"), own), inline=True, help_context="block"
    )
    pages.visit([ui.UiParameterBlock("p", (inline,), help_context="page")])
    assert [r["help"] for r in pages.rows["p"]] == ["block", "own"]
    assert pages.help["p"] == "page"


def test_help_texts(model: Model) -> None:
    id = loaded(model)[0]["device_id"]
    views = [model.parameters(id, p["id"]) for p in model.device(id)["pages"]]
    assert {v["device_help"] for v in views} == {"available"}
    keys = {r["help"] for v in views for r in v["parameters"]} - {""}
    assert keys
    # Every key that is offered has a text.
    assert all(model.help_text(id, key)["text"].strip() for key in keys)
    for device, key in ((id, "no such page"), (99999, next(iter(keys)))):
        with pytest.raises(ApiError) as err:
            model.help_text(device, key)
        assert err.value.code == "not_found"


def test_no_help(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    id = loaded(model)[0]["device_id"]
    monkeypatch.setattr(model, "_help", lambda _device: ("file", None))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    view = model.parameters(id)
    assert view["device_help"] == "missing"
    assert not view["help"] and not any(r["help"] for r in view["parameters"])
    monkeypatch.setattr(model, "_help", lambda _device: (None, None))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    assert model.parameters(id)["device_help"] == "none"


def test_find_parameters(model: Model) -> None:
    id = loaded(model)[0]["device_id"]
    known = {
        (page, row["ref_id"]): row["label"]
        for page in (p["id"] for p in model.device(id)["pages"])
        for row in model.parameters(id, page)["parameters"]
        if row["kind"] in ("choice", "number", "check", "text")
    }
    (page, ref), label = next(iter(known.items()))
    found = model.find_parameters(id, label.upper())
    assert (page, ref) in {(x["page"], x["ref_id"]) for x in found}
    assert all(x["path"] for x in found)
    assert not model.find_parameters(id, " ")
    assert not model.find_parameters(id, "no parameter is called this")


def test_additional_text_edit_and_undo(
    model: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use a real editable text, with an additional-text caption for this test."""
    point = loaded(model)[0]
    name = point.get("name_parameter")
    assert name
    original = Pages.row

    def caption(
        self: Pages,
        node: ui.UiParameter | ui.UiSeparator | ui.UiButton,
        key: str,
        channel: str,
        help: str,
    ) -> c.Parameter | None:
        if isinstance(node, ui.UiParameter) and node.ref_id == ref:
            node = replace(node, label="Additional text")
        return original(self, node, key, channel, help)

    ref = name["ref_id"]
    monkeypatch.setattr(Pages, "row", caption)
    device = point["device_id"]
    model.edit_parameter(
        device,
        c.ParameterEdit(
            revision=model.revision,
            ref_id=ref,
            value="Upper door",
            confirm_lost_links=False,
        ),
    )
    assert loaded(model)[0].get("additional_text") == "Upper door"
    assert not loaded(model)[1].get("additional_text")
    model.undo(model.revision)
    assert not loaded(model)[0].get("additional_text")


def test_pages_count_their_own_changed_parameters() -> None:
    def changed(ref: str) -> ui.UiParameter:
        return replace(number(ref, ref), value="8")

    pages = Pages()
    pages.visit(
        [
            changed("loose"),
            ui.UiParameterBlock(
                "outer",
                [
                    number("same", "Same"),
                    grid(changed("cell")),
                    ui.UiParameterBlock("inner", [changed("a"), changed("b")]),
                ],
            ),
            ui.UiParameterBlock("default", [number("x", "X")]),
        ]
    )
    pages.count_changed()
    general, outer, default = pages.roots
    assert [p.get("changed") for p in (general, outer, default)] == [1, 1, None]
    assert outer["children"][0].get("changed") == 2
