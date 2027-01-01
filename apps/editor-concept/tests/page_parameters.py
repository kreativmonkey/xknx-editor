"""Browser checks of the parameter form, run by page_playwright.py: every kind of
control must keep, show and save what a person enters like a plain field."""

import re
from typing import Any

from fake_server import MARKUP
from page_playwright import Fixture, split, wait_until, workshop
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
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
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
        page.locator(".pending .outline").click()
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
        ("M", "ArrowLeft Enter", "MX"),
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
    page.locator(".pending .sq").click()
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
    expect(param(page, "S")).to_contain_text("Standard: Nein")
    # The whole line stands out, a line with its default does not.
    color = "e => getComputedStyle(e).backgroundColor"
    assert param(page, "S").evaluate(color) != param(page, "M").evaluate(color)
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


def only_changed(page: Page, fixture: Fixture) -> None:
    """One press leaves the changed values, with their headline and their whole table."""
    form(page, fixture)
    device = next(
        d
        for d in fixture.sample.data["devices"].values()
        if len(d["pages"]) > 1 and d["card"]["name"] == "Taster Eingang"
    )
    fixture.sample.data["values"].update(L="35", K1="11")
    device["pages"][0]["changed"] = 2
    changed(page, fixture)
    only = page.get_by_role("button", name="Nur geänderte · 2")
    only.click()
    expect(only).to_have_attribute("aria-pressed", "true")
    for ref in ("L", "K1", "K2"):
        expect(field(page, ref)).to_be_visible()
    for ref in ("S", "M", "Z1", "N"):
        expect(field(page, ref)).to_have_count(0)
    expect(page.locator(".form")).to_contain_text("Licht")
    expect(page.locator(".remark.note")).to_have_count(0)
    expect(page.locator(".pages button")).to_have_count(1)
    # A draft is asked for before its row could go.
    field(page, "L").fill("50")
    only.click()
    page.keyboard.press("Escape")
    expect(field(page, "L")).to_have_value("50")
    field(page, "L").press("Escape")
    only.click()
    expect(field(page, "S")).to_be_visible()
    expect(page.locator(".pages button")).to_have_count(len(device["pages"]))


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
    # At the lower edge of the pane, where it moves and narrows nothing.
    panel = page.locator(".help")
    page.get_by_label("Hilfe schließen").click()
    size = page.viewport_size
    assert size
    for width, height in ((1600, 1000), (820, 1000), (400, 850)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(300)
        page.locator(".work").first.evaluate("e => (e.scrollTop = 0)")
        mode.evaluate("e => e.scrollIntoView({block: 'center'})")
        before = page.evaluate(BOXES)
        mode.click()
        expect(text).to_contain_text("fett")
        page.wait_for_timeout(100)
        assert page.evaluate(BOXES) == before, width
        edge = "e => Math.round(e.getBoundingClientRect().bottom)"
        assert panel.evaluate(edge) == page.locator(".pane").first.evaluate(edge)
        wide = "e => e.getBoundingClientRect().width"
        assert panel.evaluate(wide) > page.locator(".pane").first.evaluate(wide) - 20
        mode.click()
        expect(panel).to_have_count(0)
        # What it explains is moved out from below it.
        mode.evaluate("e => e.scrollIntoView({block: 'end'})")
        mode.click()
        page.wait_for_timeout(100)
        top = panel.evaluate("e => e.getBoundingClientRect().top")
        assert field(page, "M").evaluate(edge) <= top, width
        mode.click()
    page.set_viewport_size(size)
    mode.click()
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


def held(page: Page, path: str, delay: int, reads: bool = False) -> None:
    """Answer requests to a path late: only writes, or only reads."""
    page.evaluate(
        """([path, delay, reads]) => {
        const original=window.fetch
        window.held=0
        window.fetch=async (url,options)=>{
            const answer=await original(url,options)
            if (url.split("?")[0].endsWith(path) && !options.body===reads) {
                window.held++
                await new Promise(resolve=>setTimeout(resolve,delay))
            }
            return answer
        }
    }""",
        [path, delay, reads],
    )


BOXES = """() => Object.fromEntries([...document.querySelectorAll(
    ".param [data-ref-id], .segments label, .word, .form h3, .form hr")].map((e, i) => {
    const r = e.getBoundingClientRect()
    return [(e.dataset.refId ?? e.tagName) + "#" + i, [r.x, r.y, r.width, r.height].map(Math.round)]
}))"""


def plain_rows() -> list[dict[str, Any]]:
    """The form without dependent parameters: nothing in it may ever move."""
    return [x for x in rows() if "needs" not in x] + [
        number(f"R{n}", f"Reihe {n}") for n in range(12)
    ]


def nothing_moves(page: Page, fixture: Fixture) -> None:
    """Typing, saving, a refusal and a draft leave every control where it is."""
    form(page, fixture, parameters=plain_rows())
    size = page.viewport_size
    assert size
    for width in (1600, 820, 420):
        # High enough: typing into a field outside the view has to scroll.
        page.set_viewport_size({"width": width, "height": 2200})
        page.wait_for_timeout(300)
        before = page.evaluate(BOXES)

        def same(what: str, before: Any = before, width: int = width) -> None:
            page.wait_for_timeout(60)
            now = page.evaluate(BOXES)
            moved = {k: (v, now.get(k)) for k, v in before.items() if now.get(k) != v}
            assert not moved, (width, what, moved)

        for ref in ("N", "K1", "Z1", "L"):
            field(page, ref).evaluate("e => e.focus({preventScroll: true})")
            page.keyboard.press("Control+a")
            page.keyboard.type(str(width % 97 + 2))
            same(ref + " typed")
            page.keyboard.press("Enter")
            saved(page)
            same(ref + " saved")
        for ref in ("S", "K1U"):
            field(page, ref).evaluate("e => e.focus({preventScroll: true})")
            page.keyboard.press("Space")
            saved(page)
            same(ref + " switched")
        for name in ("Mittel", "Lang"):
            page.get_by_role("radio", name=name).evaluate("e => e.click()")
            saved(page)
            same(name)
        page.route(
            "**/api/devices/4/parameters",
            lambda route: route.fulfill(
                status=422, json={"error": {"code": "refused", "text": "Zu groß"}}
            ),
            times=1,
        )
        field(page, "K1").evaluate("e => e.focus({preventScroll: true})")
        page.keyboard.type("5")
        page.keyboard.press("Enter")
        expect(page.locator(".draft:visible").first).to_contain_text("Zu groß")
        same("refused")
        page.keyboard.press("Escape")
        same("discarded")
        for ref, value in dict(S="7", M="a").items():
            fixture.sample.data["values"][ref] = value
        changed(page, fixture)
    page.set_viewport_size(size)


def click_while_saving(page: Page, fixture: Fixture) -> None:
    """The click after Enter reaches the row under the pointer, whenever it comes."""
    fields = [x for x in plain_rows() if x["ref_id"] != "K2U"]
    fields.append(
        dict(
            ref_id="K2S",
            label="K2 · Sperre",
            kind="check",
            value="0",
            cell=cell(1, 2, 2),
        )
    )
    fields.append(
        dict(
            ref_id="K3S",
            label="K3 · Sperre",
            kind="check",
            value="0",
            cell=cell(1, 3, 2),
        )
    )
    tables = [
        TABLES[0],
        TABLES[1] | dict(rows=[dict(number=n, label=f"K{n}") for n in (1, 2, 3)]),
    ]
    form(page, fixture, parameters=fields, tables=tables)
    values = fixture.sample.data["values"]
    for n, delay in enumerate((0, 40, 80, 120, 200, 300, 500) * 2):
        if n == 7:
            slow(page, 150)
        goal = str((n + 1) % 2)
        field(page, "K1").focus()
        page.keyboard.press("Control+a")
        page.keyboard.type(str(20 + n))
        box = field(page, "K2S").bounding_box()
        assert box
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.keyboard.press("Enter")
        page.wait_for_timeout(delay)
        page.mouse.down()
        page.mouse.up()
        expect(page.locator("[aria-busy=true]")).to_have_count(0)
        page.wait_for_timeout(100)
        assert values == dict(K1=str(20 + n), K2S=goal), (delay, values)


def tab_with_help(page: Page, fixture: Fixture) -> None:
    """Open help never gets between two fields, and the keyboard still reaches it."""
    form(page, fixture)
    fixture.sample.data["texts"] = {"mode": "Text [mehr](https://example.org/a)"}
    size = page.viewport_size
    assert size
    values = fixture.sample.data["values"]
    focused = "document.activeElement.closest('[data-ref-id]')?.dataset.refId"
    for n, width in enumerate((1600, 820)):
        page.set_viewport_size({"width": width, "height": 1000})
        page.wait_for_timeout(300)
        field(page, "M").evaluate("e => e.focus()")
        page.keyboard.press("F1")
        expect(page.locator(".help a")).to_be_visible()
        page.keyboard.press("Tab")
        assert page.evaluate(focused) == "L"
        page.keyboard.type(f"{n}1")
        page.keyboard.press("Tab")
        page.keyboard.type(f"{n}2")
        page.keyboard.press("Tab")
        saved(page)
        assert (int(values["L"]), int(values["Z1"])) == (n * 10 + 1, n * 10 + 2)
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Shift+Tab")
        assert page.evaluate(focused) == "M"
        page.keyboard.press("Shift+F1")
        expect(page.locator(".helptext")).to_be_focused()
        page.keyboard.press("Tab")
        expect(page.locator(".help a")).to_be_focused()
        page.keyboard.press("Escape")
        assert page.evaluate(focused) == "M"
        page.keyboard.press("Shift+F1")
        page.keyboard.press("F1")
        expect(page.locator(".help")).to_have_count(0)
        assert page.evaluate(focused) == "M"
    page.set_viewport_size(size)


def settle(page: Page, fixture: Fixture) -> None:
    """Arrow keys only select. The value is saved once, when the person is done."""
    listed = [dict(value=str(n), label=f"Stufe {n}") for n in range(8)]
    more = dict(ref_id="W", label="Wiederholung", value="0", choices=listed)
    form(page, fixture, parameters=[*rows(), more])
    slow(page, 50)
    values = fixture.sample.data["values"]

    def posts() -> list[str]:
        return page.evaluate("posts.splice(0).map(p => p.value)")

    for ref, back, start, goal in (("M", "Left", "a", "c"), ("W", "Up", "0", "2")):
        forth = {"Left": "Right", "Up": "Down"}[back]
        for leave in ("Enter", "Space", "Tab", "Shift+Tab", "click"):
            field(page, ref).evaluate("e => e.focus()")
            page.keyboard.press("Arrow" + forth)
            page.keyboard.press("Arrow" + forth)
            page.wait_for_timeout(150)
            assert posts() == [], (ref, leave)
            expect(param(page, ref).locator(".draft")).to_contain_text(
                "Nicht gespeichert"
            )
            # The entry survives a refresh in between.
            changed(page, fixture)
            if leave == "click":
                field(page, "N").click()
            else:
                page.wait_for_timeout(1000 if leave == "Space" else 0)
                page.keyboard.press(leave)
            saved(page)
            assert posts() == [goal], (ref, leave)
            assert values[ref] == goal
            field(page, "N").focus()
            values[ref] = start
            changed(page, fixture)
        # Back where it was: nothing to save.
        field(page, ref).evaluate("e => e.focus()")
        page.keyboard.press("Arrow" + forth)
        page.keyboard.press("Arrow" + back)
        page.keyboard.press("Tab")
        expect(page.locator(".draft:visible")).to_have_count(0)
        assert posts() == []
    # The pointer means what it hits.
    page.get_by_role("radio", name="Mittel").click()
    saved(page)
    assert posts() == ["b"]


def passing_choice(page: Page, fixture: Fixture) -> None:
    """An option only passed on the way asks nothing about its links."""
    form(page, fixture)

    def lossy(route: Any) -> None:
        if route.request.post_data_json["value"] == "b":
            error = {"code": "loses_links", "text": "Lampe 1/0/1"}
            return route.fulfill(status=422, json={"error": error})
        return route.fallback()

    page.route("**/api/devices/4/parameters", lossy)
    field(page, "M").evaluate("e => e.focus()")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    saved(page)
    expect(page.locator("dialog[open]")).to_have_count(0)
    assert fixture.sample.data["values"]["M"] == "c"
    page.unroute_all(behavior="wait")


def lost_reply(page: Page, fixture: Fixture) -> None:
    """Once the project has the value, it is not shown as unsaved."""
    form(page, fixture)

    def lose(route: Any) -> None:
        route.fetch()
        route.abort()

    for leave in ("Enter", "Tab"):
        page.route("**/api/devices/4/parameters", lose, times=1)
        value = "44" if leave == "Enter" else "45"
        field(page, "K1").focus()
        page.keyboard.press("Control+a")
        page.keyboard.type(value)
        page.keyboard.press(leave)
        expect(page.locator(".message")).to_have_text("Verbindung unterbrochen")
        expect(page.locator(".draft:visible")).to_have_count(1)
        expect(page.locator(".message")).to_have_text(
            "Verbindung wiederhergestellt", timeout=6000
        )
        expect(page.locator(".draft:visible")).to_have_count(0)
        assert fixture.sample.data["values"]["K1"] == value
        expect(field(page, "K1")).to_have_value(value)


def same_number(page: Page, fixture: Fixture) -> None:
    """Another spelling of the stored number is no change."""
    fields = plain_rows()
    fields.append(number("O", "Versatz", value="0", decimal=True))
    form(page, fixture, parameters=fields)
    slow(page, 0)
    for ref, text, value in (
        ("O", "-0", "0"),
        ("O", "0.00", "0"),
        ("N", "010", "10"),
        ("N", "1e1", "10"),
    ):
        for leave in ("Tab", "click"):
            field(page, ref).focus()
            page.keyboard.press("Control+a")
            page.keyboard.type(text)
            if leave == "Tab":
                page.keyboard.press("Tab")
            else:
                field(page, "Z1").click()
            expect(field(page, ref)).to_have_value(value)
            expect(page.locator(".draft:visible")).to_have_count(0)
    page.wait_for_timeout(100)
    assert page.evaluate("posts.length") == 0
    # On the way to another number it does not get in the way.
    field(page, "O").focus()
    page.keyboard.press("Control+a")
    page.keyboard.type("0.05")
    page.keyboard.press("Tab")
    saved(page)
    assert fixture.sample.data["values"] == {"O": "0.05"}


def own_reasons(page: Page, fixture: Fixture) -> None:
    """The page says what to enter, in its language and without asking the server."""
    form(page, fixture)
    slow(page, 0)
    whole = "Bitte eine ganze Zahl eingeben"
    for ref, text, reason in (
        ("N", "3.5", whole),
        ("N", "", whole),
        ("L", "300", "Erlaubter Bereich: 0 bis 100"),
    ):
        field(page, ref).focus()
        page.keyboard.press("Control+a")
        page.keyboard.press("Delete")
        page.keyboard.type(text)
        page.keyboard.press("Tab")
        assert not field(page, ref).evaluate("e => e === document.activeElement")
        expect(param(page, ref).locator(".draft")).to_contain_text(reason)
        expect(page.locator(".message")).to_contain_text(reason)
        field(page, ref).focus()
        page.keyboard.press("Escape")
        expect(page.locator(".draft:visible")).to_have_count(0)
    assert page.evaluate("posts.length") == 0


def skipped_reason(page: Page, fixture: Fixture) -> None:
    """An entry behind a question says so, and says once that it is not saved."""
    form(page, fixture)

    def lossy(route: Any) -> None:
        page.wait_for_timeout(300)
        error = {"code": "loses_links", "text": "Lampe 1/0/1"}
        route.fulfill(status=422, json={"error": error})

    page.route("**/api/devices/4/parameters", lossy, times=1)
    page.get_by_role("radio", name="Lang").click()
    field(page, "N").focus()
    page.keyboard.press("Control+a")
    page.keyboard.type("77")
    page.keyboard.press("Enter")
    expect(page.locator("dialog")).to_contain_text("Verbindungen entfernen?")
    draft = param(page, "N").locator(".draft")
    expect(draft).to_contain_text("Eine andere Änderung wartet auf eine Antwort")
    text = draft.text_content() or ""
    assert text.count("Nicht gespeichert") == 1, text
    page.keyboard.press("Escape")
    expect(field(page, "N")).to_have_value("77")
    field(page, "N").press("Escape")
    page.unroute_all(behavior="wait")


def whole_words(page: Page, fixture: Fixture) -> None:
    """The word beside a switch stays whole, also in a full table with a help button."""
    states = [dict(value="0", label="Inaktiv"), dict(value="1", label="Aktiv")]
    fields = [
        dict(
            ref_id=f"T{row}{column}",
            label=f"K{row} · {column}",
            value="0",
            choices=states,
            cell=cell(0, row, column),
            help="mode" if (row, column) == (2, 1) else "",
        )
        if column in (1, 3)
        else number(f"T{row}{column}", f"K{row} · {column}", cell=cell(0, row, column))
        for row in (1, 2, 3)
        for column in range(1, 6)
    ]
    titles = ["Verwendung", "Pegel", "Rückmeldung", "Verzögerung", "Grenzwert"]
    table = dict(
        columns=titles, rows=[dict(number=n, label=f"Kanal {n}") for n in (1, 2, 3)]
    )
    form(page, fixture, parameters=[*fields, number("N", "Nachlauf")], tables=[table])
    size = page.viewport_size
    assert size
    for width in (1600, 1500, 820, 400):
        page.set_viewport_size({"width": width, "height": 1000})
        page.wait_for_timeout(300)
        lines = page.locator(".word").evaluate_all(
            """all => all.map(e => {
                const range = document.createRange()
                range.selectNodeContents(e)
                return new Set([...range.getClientRects()].map(r => Math.round(r.top))).size
            })"""
        )
        assert set(lines) == {1}, (width, lines)
        assert page.locator(".work").evaluate("e => e.scrollWidth <= e.clientWidth"), (
            width
        )
    page.set_viewport_size(size)


def own_save_is_mine(page: Page, fixture: Fixture) -> None:
    """Navigating while an own save is being read again raises no false alarm."""
    workshop(page, fixture)
    page.evaluate("""() => {
        window.messages=[]
        new MutationObserver(() => messages.push(document.querySelector(".message").textContent))
            .observe(document.querySelector(".message"), {childList:true})
    }""")
    held(page, "state", 350, reads=True)
    page.locator(".deviceInfo, .face").first.click()
    for name in ("Eins", "Zwei"):
        page.locator(".hero .sq").first.click()
        page.keyboard.press("Control+a")
        page.keyboard.type(name)
        page.keyboard.press("Enter")
        expect(page.locator("dialog[open]")).to_have_count(0)
        # The page is reading the new state now. Go on without waiting.
        page.locator('[data-tab="links"]').click()
        page.locator("[data-source]").first.click()
        page.get_by_role("button", name="Mit Gruppenadresse verbinden …").first.click()
        dialog = page.locator("dialog[open]")
        expect(dialog).to_contain_text("Neue Gruppenadresse anlegen")
        page.wait_for_timeout(1300)
        expect(dialog).to_contain_text("Neue Gruppenadresse anlegen")
        dialog.get_by_text("Neue Gruppenadresse anlegen").click()
        expect(dialog.locator("h2")).to_have_text("Vorschau")
        expect(dialog).to_contain_text("Übernehmen")
        page.keyboard.press("Escape")
        page.locator(".tab").first.click()
        page.locator(".deviceInfo, .face").first.click()
    assert not [m for m in page.evaluate("messages") if "geändert" in m]
    # Somebody else's change still counts, also right after an own one.
    page.locator('[data-tab="links"]').click()
    changed(page, fixture)


def late_dialogs(page: Page, fixture: Fixture) -> None:
    """A late answer neither replaces a dialog with typed text nor follows elsewhere."""
    dialog = page.locator("dialog[open]")
    form(page, fixture)

    def lossy(route: Any) -> None:
        page.wait_for_timeout(500)
        error = {"code": "loses_links", "text": "Lampe 1/0/1"}
        route.fulfill(status=422, json={"error": error})

    page.route("**/api/devices/4/parameters", lossy, times=1)
    page.get_by_role("radio", name="Lang").click()
    page.locator(".hero .sq").first.click()
    page.keyboard.press("Control+a")
    page.keyboard.type("Neuer Name")
    draft = param(page, "M").locator(".draft")
    expect(draft).to_contain_text("Entfernt Verbindungen")
    expect(dialog.locator("input").first).to_have_value("Neuer Name")
    page.keyboard.press("Escape")
    # The choice is still there as a draft, and asks when it is applied.
    expect(page.get_by_role("radio", name="Lang")).to_be_checked()
    page.route("**/api/devices/4/parameters", lossy, times=1)
    page.locator(".pending .outline").click()
    expect(dialog).to_contain_text("Verbindungen entfernen?")
    dialog.locator(".primary").click()
    saved(page)
    assert fixture.sample.data["values"]["M"] == "c"
    page.unroute_all(behavior="wait")

    held(page, "links/addresses", 600)
    page.locator('[data-tab="links"]').click()
    page.locator("[data-source]").first.click()
    join = page.get_by_role("button", name="Mit Gruppenadresse verbinden …").first
    join.click()
    page.locator(".hero .sq").first.click()
    page.keyboard.press("Control+a")
    page.keyboard.type("Neuer Name")
    wait_until(page, "held === 1")
    page.wait_for_timeout(900)
    expect(dialog.locator("input").first).to_have_value("Neuer Name")
    page.keyboard.press("Escape")
    join.click()
    page.locator(".tab").first.click()
    expect(page.locator(".deviceInfo, .face").first).to_be_visible()
    page.wait_for_timeout(900)
    expect(dialog).to_have_count(0)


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
    only_changed,
    help_texts,
    no_help,
    find_parameter,
    nothing_moves,
    click_while_saving,
    tab_with_help,
    settle,
    passing_choice,
    lost_reply,
    same_number,
    own_reasons,
    skipped_reason,
    whole_words,
    own_save_is_mine,
    late_dialogs,
]
