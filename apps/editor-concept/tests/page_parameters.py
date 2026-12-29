"""Browser checks of the parameter form, run by page_playwright.py: every kind of
control must keep, show and save what a person enters like a plain field."""

import re
from typing import Any

from fake_server import MARKUP
from page_playwright import Fixture, split, workshop
from playwright.sync_api import Locator, Page, expect

YES_NO = [dict(value="7", label="Nein"), dict(value="3", label="Ja")]
MODES = [dict(value=v, label=n) for v, n in [("a", "Kurz"), ("b", "Mittel")]]
MODES += [dict(value="c", label="Lang")]


def number(ref: str, label: str, **more: Any) -> dict[str, Any]:
    return dict(ref_id=ref, label=label, kind="number", value="10") | more


def cell(table: int, row: int, column: int) -> dict[str, int]:
    return dict(table=table, row=row, column=column)


def rows() -> list[dict[str, Any]]:
    return [
        dict(ref_id="S", label="Zyklisch senden", value="7", choices=YES_NO),
        number("SX", "Abstand", needs=("S", "3"), unit="s", step=5.0, indent=1),
        dict(ref_id="", kind="ruler"),
        dict(ref_id="M", label="Betriebsart", value="a", choices=MODES, help="mode"),
        number("MX", "Dauer", needs=("M", "c")),
        dict(ref_id="h", kind="heading", label="Licht"),
        number("L", "Helligkeit", minimum=0, maximum=100, step=10.0, slider=True),
        number("LX", "Rampe", needs=("L", "20")),
        dict(ref_id="n", kind="note", label="Bitte beachten"),
        number("Z1", "Verzögerung", own_label="Verzögerung", cell=cell(0, 1, 1)),
        number("Z2", "Verzögerung · s", unit="s", cell=cell(0, 1, 2)),
        number("K1", "K1 · Wert", unit="%", cell=cell(1, 1, 1)),
        dict(
            ref_id="K1U",
            label="K1 · Sperre",
            kind="check",
            value="0",
            cell=cell(1, 1, 2),
        ),
        number("K2", "K2 · Wert", unit="%", cell=cell(1, 2, 1)),
        dict(
            ref_id="K2U",
            label="K2 · Art",
            value="a",
            choices=MODES,
            cell=cell(1, 2, 2),
            needs=("K1U", "1"),
        ),
        number("N", "Nachlauf"),
    ]


TABLES: list[dict[str, Any]] = [
    dict(columns=[], rows=[dict(number=1, label="Verzögerung")]),
    dict(
        columns=["Wert", "Sperre"],
        rows=[dict(number=1, label="K1"), dict(number=2, label="K2")],
    ),
]


def form(page: Page, fixture: Fixture, **more: Any) -> dict[str, Any]:
    """Open the form above. The returned description may be changed later."""
    workshop(page, fixture)
    fields: dict[str, Any] = dict(parameters=rows(), tables=TABLES) | more
    fixture.sample.data["forms"] = {"0": fields}
    page.locator(".tab").nth(1).click()
    expect(field(page, "N")).to_be_visible()
    return fields


def field(page: Page | Locator, ref: str) -> Locator:
    return page.locator(f'[data-ref-id="{ref}"]')


def param(page: Page, ref: str) -> Locator:
    return page.locator(".param").filter(has=field(page, ref))


def changed(page: Page, fixture: Fixture, **values: str) -> None:
    """Another session changes the project."""
    fixture.sample.data["values"].update(values)
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator(".message")).to_contain_text("geändert")
    # Tell this message from the one of the next change.
    page.evaluate("document.querySelector('.message').textContent = ''")


def slow(page: Page, delay: int = 300) -> None:
    page.evaluate(
        """delay => {
        const original=window.fetch
        window.posts=[]
        window.fetch=async (path,options)=>{
            if (path.endsWith("/parameters") && options.body) {
                posts.push(JSON.parse(options.body))
                await new Promise(resolve=>setTimeout(resolve,delay))
            }
            return original(path,options)
        }
    }""",
        delay,
    )


def saved(page: Page) -> None:
    expect(page.locator(".message")).to_have_text("Gespeichert")
    expect(page.locator(".draft:visible")).to_have_count(0)


def tab_moves_on(page: Page, fixture: Fixture) -> None:
    """Tab leaves every control at once, and what is typed next lands in the next field."""
    form(page, fixture)
    slow(page)
    values = fixture.sample.data["values"]
    order = ["S", "M", "L", "Z1", "Z2", "K1", "K1U", "K2", "N"]
    field(page, "S").focus()
    for ref in order:
        focused = "document.activeElement.closest('[data-ref-id]').dataset.refId"
        assert page.evaluate(focused) == ref
        page.keyboard.press("Tab")
    # Start slow saves with each kind of control and go on without waiting.
    field(page, "S").focus()
    page.keyboard.press("Space")
    page.keyboard.press("Tab")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Tab")
    page.keyboard.type("35")
    page.keyboard.press("Tab")
    page.keyboard.type("1")
    page.keyboard.press("Tab")
    page.keyboard.type("2")
    page.keyboard.press("Tab")
    page.keyboard.type("44")
    page.keyboard.press("Tab")
    expect(field(page, "K1U")).to_be_focused()
    saved(page)
    expect(field(page, "K1U")).to_be_focused()
    assert values == dict(S="3", M="b", L="35", Z1="1", Z2="2", K1="44")
    expect(field(page, "SX")).to_be_visible()


def refresh_keeps(page: Page, fixture: Fixture) -> None:
    """Refreshing keeps the focused element, and drafts of any control."""
    form(page, fixture)
    for ref in ("S", "M", "L", "Z2", "K1", "K1U"):
        field(page, ref).evaluate("e => e.focus()")
        page.evaluate("window.active = document.activeElement")
        changed(page, fixture)
        assert page.evaluate(
            "active === document.activeElement && active.isConnected"
        ), ref
    for ref in ("L", "Z2", "K1"):
        field(page, ref).fill("77")
    page.evaluate("window.active = document.activeElement")
    changed(page, fixture, N="12")
    expect(field(page, "N")).to_have_value("12")
    for ref in ("L", "Z2", "K1"):
        expect(field(page, ref)).to_have_value("77")
        expect(param(page, ref).locator(".draft")).to_contain_text("Im Projekt · 10")
    assert page.evaluate("active === document.activeElement")
    # The table around the kept field is the new one, with every row once.
    expect(page.locator(".matrix tbody tr")).to_have_count(2)
    expect(page.locator(".fields .param")).to_have_count(2)
    expect(page.locator(".matrix tbody th")).to_have_text(["K1", "K2"])
    for ref in ("L", "Z2", "K1"):
        field(page, ref).press("Escape")
    expect(page.locator(".draft:visible")).to_have_count(0)


def foreign_change(page: Page, fixture: Fixture) -> None:
    """A value from another session is shown, and only replaced on request."""
    values: dict[str, str] = {}

    def conflict(ref: str, theirs: str, shown: str, press: str, mine: str) -> None:
        field(page, ref).evaluate("e => e.focus()")
        changed(page, fixture, **{ref: theirs})
        note = param(page, ref).locator(".project-value")
        expect(note).to_contain_text("Im Projekt · " + shown)
        for key in press.split():
            page.keyboard.press(key)
        draft = param(page, ref).locator(".draft")
        expect(draft).to_contain_text("Im Projekt · " + shown)
        page.keyboard.press("Tab")
        expect(page.locator("dialog[open]")).to_have_count(0)
        assert values[ref] == theirs
        draft.locator(".outline").click()
        expect(page.locator("dialog[open]")).to_contain_text(shown)
        page.locator("dialog .primary").click()
        expect(draft).to_be_hidden()
        assert values[ref] == mine

    form(page, fixture)
    values = fixture.sample.data["values"]
    conflict("M", "c", "Lang", "ArrowRight", "b")
    conflict("L", "60", "60", "ArrowUp", "20")
    conflict("Z1", "5", "5", "Control+a 8", "8")
    conflict("K2", "5", "5", "Control+a 9", "9")
    # A switch can only be put where the project already is: nothing to save.
    field(page, "S").focus()
    changed(page, fixture, S="3")
    expect(field(page, "S")).not_to_be_checked()
    expect(param(page, "S").locator(".project-value")).to_contain_text("Ja")
    revision = fixture.sample.state["revision"]
    page.keyboard.press("Space")
    expect(field(page, "S")).to_be_checked()
    expect(page.locator(".project-value:visible,.draft:visible")).to_have_count(0)
    assert fixture.sample.state["revision"] == revision
    # Untouched, it takes over the new value when left.
    changed(page, fixture, S="7")
    expect(field(page, "S")).to_be_checked()
    page.keyboard.press("Tab")
    expect(field(page, "S")).not_to_be_checked()


def dependents(page: Page, fixture: Fixture) -> None:
    """Saving shows the dependent parameters and leaves the focus where it is."""
    form(page, fixture)
    for ref, keys, other in [
        ("S", "Space", "SX"),
        ("M", "ArrowLeft", "MX"),
        ("L", "ArrowUp Enter", "LX"),
        ("K1U", "Space", "K2U"),
    ]:
        expect(field(page, other)).to_have_count(0)
        field(page, ref).evaluate("e => e.focus()")
        page.evaluate("window.active = document.activeElement.closest('.param')")
        for key in keys.split():
            page.keyboard.press(key)
        expect(field(page, other)).to_be_visible()
        assert page.evaluate("active.contains(document.activeElement)"), ref
    assert fixture.sample.data["values"] == dict(S="3", M="c", L="20", K1U="1")
    # Counting uses the product's step, typing need not.
    step = field(page, "SX")
    step.press("ArrowUp")
    expect(step).to_have_value("15")
    step.fill("13")
    step.press("Enter")
    saved(page)
    assert fixture.sample.data["values"]["SX"] == "13"


def vanishing(page: Page, fixture: Fixture) -> None:
    """An entry in a table whose field disappears stays visible as not saved."""
    fields = form(page, fixture)
    field(page, "K1").fill("88")
    field(page, "Z1").fill("66")
    fields["parameters"] = [
        x for x in fields["parameters"] if x["ref_id"] not in ("K1", "Z1")
    ]
    changed(page, fixture)
    expect(page.locator(".unsaved")).to_have_count(2)
    expect(page.locator(".unsaved").filter(has_text="K1 · Wert")).to_contain_text("88")
    focused = "document.activeElement.closest('[data-ref-id]')?.dataset.refId"
    assert page.evaluate(focused) != "K1"
    page.keyboard.type("5")
    expect(page.locator(".draft:visible:not(.unsaved)")).to_have_count(0)
    # A field that only moves out of its table keeps its entry and the focus.
    field(page, "K2").fill("99")
    next(x for x in fields["parameters"] if x["ref_id"] == "K2")["cell"] = None
    changed(page, fixture)
    expect(field(page, "K2")).to_have_value("99")
    expect(field(page, "K2")).to_be_focused()
    expect(param(page, "K2").locator(".draft")).to_be_visible()
    field(page, "K2").press("Escape")


def segment_choices(page: Page, fixture: Fixture) -> None:
    """Changing choices never exchange a control in use nor its value."""
    fields = form(page, fixture)
    mode = next(x for x in fields["parameters"] if x["ref_id"] == "M")
    group = field(page, "M")
    expect(group).to_have_attribute("role", "radiogroup")
    expect(page.get_by_role("radiogroup", name="Betriebsart")).to_be_visible()
    checked = group.locator("input:checked")
    many = [*MODES, *(dict(value=str(n), label=f"Stufe {n}") for n in range(5))]
    page.get_by_role("radio", name="Kurz").focus()
    for choices in (many, MODES[1:], list(reversed(MODES)), MODES):
        mode["choices"] = choices
        changed(page, fixture)
        expect(group.locator("input:enabled")).to_have_count(len(choices))
        expect(checked).to_have_value("a")
        expect(group).to_have_attribute("role", "radiogroup")
        assert page.evaluate(
            "document.activeElement.closest('[data-ref-id]')?.dataset.refId === 'M'"
        )
    assert not fixture.sample.data["values"]
    # A draft goes along into the list, even if its choice is withdrawn.
    page.route(
        "**/api/devices/4/parameters",
        lambda route: route.fulfill(
            status=422, json={"error": {"code": "refused", "text": "Gesperrt"}}
        ),
        times=1,
    )
    group.get_by_role("radio", name="Lang").click()
    draft = param(page, "M").locator(".draft")
    expect(draft).to_contain_text("Gesperrt")
    expect(page.locator(".message")).to_have_text("Gesperrt")
    field(page, "N").focus()
    mode["choices"] = [*many[:2], *many[3:]]
    changed(page, fixture)
    expect(field(page, "M").locator("option:checked:disabled")).to_have_text("Lang")
    expect(draft).to_contain_text("Im Projekt · Kurz")
    draft.locator(".sq").click()
    expect(field(page, "M")).to_have_value("a")
    # A list in use stays a list when few choices are left.
    field(page, "M").focus()
    mode["choices"] = MODES
    changed(page, fixture)
    expect(page.locator('select[data-ref-id="M"]')).to_be_focused()
    page.keyboard.press("Tab")
    changed(page, fixture)
    expect(group).to_have_attribute("role", "radiogroup")


def lost_choice(page: Page, fixture: Fixture) -> None:
    """A switch turning into a list keeps the draft; skipped edits name the choice."""
    fields = form(page, fixture)
    switch = next(x for x in fields["parameters"] if x["ref_id"] == "S")
    page.route(
        "**/api/devices/4/parameters",
        lambda route: route.fulfill(
            status=422, json={"error": {"code": "refused", "text": "Gesperrt"}}
        ),
        times=1,
    )
    field(page, "S").press("Space")
    expect(param(page, "S").locator(".draft")).to_contain_text("Im Projekt · Nein")
    expect(page.locator(".message")).to_have_text("Gesperrt")
    switch["choices"] = [*YES_NO, dict(value="9", label="Automatik")]
    changed(page, fixture)
    expect(field(page, "S")).to_have_value("3")
    expect(field(page, "S")).to_be_focused()
    expect(param(page, "S").locator(".draft")).to_contain_text("Im Projekt · Nein")
    field(page, "S").press("Escape")
    expect(page.locator(".draft:visible")).to_have_count(0)
    slow(page)
    page.route(
        "**/api/devices/4/parameters",
        lambda route: route.fulfill(
            status=409, json={"error": {"code": "stale", "text": "Geändert"}}
        ),
        times=1,
    )
    field(page, "N").fill("3")
    field(page, "N").press("Enter")
    page.get_by_role("radio", name="Lang").click()
    expect(page.locator(".skipped")).to_contain_text("Betriebsart · Lang")
    expect(page.locator(".draft:visible")).to_have_count(2)
    assert not fixture.sample.data["values"]
    for control in page.locator(".draft:visible .sq").all()[::-1]:
        control.click()


def slider(page: Page, fixture: Fixture) -> None:
    """Dragging fills the number field, letting go saves, a refresh does not disturb it."""
    form(page, fixture)
    track = param(page, "L").locator("input[type=range]")
    box = track.bounding_box()
    assert box
    middle = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + box["width"] * 0.1 + 3, middle)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, middle, steps=4)
    expect(field(page, "L")).to_have_value("50")
    track.evaluate("e => (window.track = e)")
    changed(page, fixture, N="1")
    assert page.evaluate("track.isConnected && document.activeElement === track")
    expect(field(page, "L")).to_have_value("50")
    assert "L" not in fixture.sample.data["values"]
    page.mouse.up()
    saved(page)
    assert fixture.sample.data["values"]["L"] == "50"
    field(page, "L").fill("33")
    field(page, "L").press("Enter")
    saved(page)
    assert fixture.sample.data["values"]["L"] == "33"


def both_panes(page: Page, fixture: Fixture) -> None:
    """The same choice in two panes stays one value, not one group of buttons."""
    form(page, fixture)
    split(page)
    left, right = page.locator(".pane").first, page.locator(".pane").nth(1)
    expect(field(right, "M")).to_be_visible()
    left.get_by_role("radio", name="Mittel").check()
    saved(page)
    for pane in (left, right):
        expect(field(pane, "M").locator("input:checked")).to_have_value("b")
    field(right, "K1").fill("7")
    field(right, "K1").press("Enter")
    expect(field(left, "K1")).to_have_value("7")


def layout(page: Page, fixture: Fixture) -> None:
    """One aligned column in wide panes, no sideways scrolling in narrow ones."""
    form(page, fixture)
    fixture.sample.data["values"].update(S="3", K1="11")
    changed(page, fixture)
    size = page.viewport_size
    assert size
    left = "e => Math.round(e.closest('.control').getBoundingClientRect().left)"
    assert len({field(page, x).evaluate(left) for x in "SMLN"}) == 1
    expect(param(page, "S").locator(".marker")).to_have_attribute(
        "title", "Weicht vom Standard ab · Standard: Nein"
    )
    expect(param(page, "S")).to_contain_text("Standard: Nein")
    expect(param(page, "K1").locator(".marker")).to_be_visible()
    expect(page.locator(".legend")).to_have_text("Weicht vom Standard ab")
    # The line names its fields once, although the product repeats the label.
    expect(page.locator(".fields .name:visible")).to_have_text(["Verzögerung"])
    expect(page.locator(".matrix thead th")).to_have_text(["Wert", "Sperre"])
    expect(page.locator(".form > hr")).to_have_count(1)
    expect(page.locator(".remark.note")).to_have_text("Bitte beachten")
    for width in (1000, 400, 320):
        page.set_viewport_size({"width": width, "height": 850})
        page.wait_for_timeout(250)
        assert page.eval_on_selector_all(
            ".work,.form,.param,.matrix",
            "all => all.every(e => e.scrollWidth <= e.clientWidth + 1)",
        ), width
    below = "e => e.getBoundingClientRect().top"
    name = param(page, "N").locator(".name").evaluate(below)
    assert field(page, "N").evaluate(below) > name
    page.set_viewport_size(size)


HELP = f"""# Betriebsart
Text mit **fett**, `code` und {MARKUP}

* eins
  * zwei
* [gut](https://example.org/a) [schlecht](javascript:alert(1)) ![Bild](https://example.org/x.png)

<script>alert(2)</script>
"""


def help_texts(page: Page, fixture: Fixture) -> None:
    fixture.sample.data["texts"] = {}
    form(page, fixture, help="page", device_help="available")
    fixture.sample.data["texts"] = {"mode": HELP, "page": "Zur Seite"}
    asked: list[str] = []
    page.on("request", lambda r: asked.append(r.url) if "/help?" in r.url else None)
    # Only what has a text offers one, and nothing is loaded in advance.
    expect(page.locator(".helper")).to_have_count(2)
    expect(page.locator(".finder")).not_to_contain_text("Hersteller")
    assert not asked
    mode = param(page, "M").locator(".helper")
    mode.click()
    text = page.locator(".help .helptext")
    expect(text).to_contain_text(MARKUP)
    expect(text).to_contain_text("<script>alert(2)</script>")
    expect(text.locator("img,script")).to_have_count(0)
    expect(text.locator("a")).to_have_count(1)
    expect(text.locator("a")).to_have_attribute("rel", re.compile("noopener"))
    expect(text.locator("ul ul li")).to_have_text("zwei")
    expect(text.locator("strong")).to_have_text("fett")
    expect(mode).to_have_attribute("aria-expanded", "true")
    # Beside the form in a wide pane, below its parameter in a narrow one.
    place = "e => { const r = e.getBoundingClientRect(); return [r.left, r.top] }"
    panel = page.locator(".help")
    form_right = param(page, "N").evaluate("e => e.getBoundingClientRect().right")
    assert panel.evaluate(place)[0] >= form_right
    size = page.viewport_size
    assert size
    page.set_viewport_size({"width": 400, "height": 850})
    page.wait_for_function(
        "() => document.querySelector('.help').getBoundingClientRect().left < 60"
    )
    assert panel.evaluate(place)[1] > field(page, "M").evaluate(place)[1]
    assert panel.evaluate(place)[1] < field(page, "L").evaluate(place)[1]
    page.set_viewport_size(size)
    # It stays open while entering values, and is read once.
    field(page, "N").fill("21")
    field(page, "N").press("Enter")
    saved(page)
    expect(text).to_contain_text("fett")
    expect(field(page, "N")).to_be_focused()
    assert len(asked) == 1
    page.get_by_label("Hilfe schließen").click()
    expect(panel).to_have_count(0)
    # The keyboard opens it from the field and stays there.
    page.get_by_role("radio", name="Kurz").focus()
    page.keyboard.press("F1")
    expect(panel).to_be_visible()
    expect(page.get_by_role("radio", name="Kurz")).to_be_focused()
    page.keyboard.press("F1")
    expect(panel).to_have_count(0)
    page.route(
        "**/help?*",
        lambda route: route.fulfill(
            status=404, json={"error": {"code": "not_found", "text": "Nicht da"}}
        ),
        times=1,
    )
    page.locator(".form > .heading .helper").click()
    expect(text).to_contain_text("Nicht da")
    text.get_by_role("button", name="Erneut laden").click()
    expect(text).to_have_text("Zur Seite")
    page.unroute_all(behavior="wait")


def no_help(page: Page, fixture: Fixture) -> None:
    fields = form(page, fixture)
    fields["parameters"] = [x | dict(help="") for x in fields["parameters"]]
    changed(page, fixture)
    expect(page.locator(".helper")).to_have_count(0)
    hint = page.get_by_text("Der Hersteller liefert für dieses Gerät keine Hilfetexte")
    expect(hint).to_have_count(1)
    fields["device_help"] = "missing"
    changed(page, fixture)
    expect(hint).to_have_count(0)
    expect(page.locator(".finder")).to_contain_text("nicht im Katalog")


def find_parameter(page: Page, fixture: Fixture) -> None:
    """The search opens the page of a parameter and puts the cursor into it."""
    form(page, fixture)
    fixture.sample.data["forms"]["1"] = dict(
        parameters=[number(f"P{n}", f"Wert {n}") for n in range(60)]
    )
    field(page, "N").fill("5")
    page.get_by_role("button", name="Parameter suchen …").click()
    page.locator("dialog input").fill("wert 47")
    hit = page.locator("dialog .results button")
    expect(hit).to_have_count(1)
    hit.click()
    # An entry that is not saved is never dropped on the way.
    expect(page.locator("dialog")).to_contain_text("Entwurf verwerfen?")
    page.keyboard.press("Escape")
    expect(field(page, "N")).to_have_value("5")
    field(page, "N").press("Escape")
    page.get_by_role("button", name="Parameter suchen …").click()
    page.locator("dialog input").fill("wert 47")
    hit.press("Enter")
    expect(field(page, "P47")).to_be_focused()
    expect(field(page, "P47")).to_be_in_viewport()
    expect(page.locator(".pages [aria-current]")).to_have_attribute("data-page", "1")


CHECKS = [
    tab_moves_on,
    refresh_keeps,
    foreign_change,
    dependents,
    vanishing,
    segment_choices,
    lost_choice,
    slider,
    both_panes,
    layout,
    help_texts,
    no_help,
    find_parameter,
]
