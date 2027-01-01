"""Run inside the isolated loopback namespace with
uv run --with playwright==1.64.0 python apps/editor-concept/tests/page_playwright.py
Pass --shots DIRECTORY to save the views in four viewport/theme combinations.
"""

import argparse
import asyncio
import re
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path

import uvicorn
from fake_server import MARKUP, PREFIX, RANGES, TRIAL, Sample, app
from fake_server import node as space_node
from playwright.sync_api import (
    Browser,
    Locator,
    Page,
    Request,
    Route,
    expect,
    sync_playwright,
)

TIMEOUT_MS = 4000


def wait_until(page: Page, predicate: str) -> None:
    """Keep each check in a protocol call. CSP blocks eval on later page polls."""
    deadline = time.monotonic() + TIMEOUT_MS / 1000
    while not page.evaluate(predicate):
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out waiting for {predicate}")
        page.evaluate("() => new Promise(requestAnimationFrame)")


class Fixture:
    def __init__(self) -> None:
        self.sample = Sample()
        self.loop = asyncio.new_event_loop()
        self.server = uvicorn.Server(
            uvicorn.Config(app(self.sample), log_level="warning")
        )
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}{PREFIX}"
        self.thread = threading.Thread(
            target=self.loop.run_until_complete,
            args=(self.server.serve(sockets=[self.sock]),),
            daemon=True,
        )
        self.thread.start()
        for _ in range(500):
            if self.server.started:
                return
            time.sleep(0.01)
        raise TimeoutError("Fixture startup")

    def send(self, kind: str, **fields: object) -> None:
        async def event() -> None:
            for client in list(self.sample.clients):
                if kind == "disconnect":
                    await client.close()
                    continue
                await client.send_json(
                    dict(kind=kind, revision=self.sample.state["revision"], **fields)
                )

        asyncio.run_coroutine_threadsafe(event(), self.loop).result(3)

    def close(self) -> None:
        self.server.should_exit = True
        self.thread.join(5)
        self.loop.close()
        self.sock.close()


def screen(page: Page, directory: Path | None, theme: str, name: str) -> None:
    page.wait_for_timeout(100)
    assert page.locator("[style],script:not([src]),style").count() == 0
    assert page.eval_on_selector_all(
        ".work,.side,dialog[open],.inner,body",
        "els=>els.every(e=>e.scrollWidth<=e.clientWidth+1)",
    ), name
    small = page.eval_on_selector_all(
        "button,select",
        """els=>els.filter(e=>{
          if (!e.offsetWidth || e.disabled || (innerWidth>960 && e.closest(".form"))) return false
          const dense = matchMedia("(pointer: fine) and (min-width: 961px)").matches
          const minimum = dense && e.closest(".tree.scroll") ? 24 : 44
          return e.offsetWidth < minimum || e.offsetHeight < minimum
        }).map(e=>[e.title,e.offsetWidth,e.offsetHeight])""",
    )
    assert not small, (name, small)
    if directory:
        page.screenshot(path=directory / f"{name}-{theme}.png", caret="initial")


def journey(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.goto(fixture.url)
    expect(page.locator(".files .option").first).to_be_visible()
    expect(page.locator("input[type=radio], input[type=password]")).to_have_count(0)
    screen(page, shots, theme, "start")
    opened: list[str] = []

    def record(request: Request) -> None:
        if request.url.endswith("/project/open"):
            opened.append(request.url)

    page.on("request", record)
    page.locator(".files .option").first.dblclick()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    assert fixture.sample.last_open == {"name": "Haus Lindenweg.xknx", "copy": False}
    if theme.startswith("mobile"):
        page.locator(".tabs .mobile").first.click()
    page.locator(".project").click()
    page.locator(".files .sel").press("Enter")
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    page.remove_listener("request", record)
    assert len(opened) == 1
    screen(page, shots, theme, "room")
    page.locator(".deviceInfo, .face").first.click()
    expect(page.get_by_role("heading", name="Funktionen", exact=True)).to_be_visible()
    expect(page.locator(".work .option").first).to_contain_text("Deckenlicht")
    screen(page, shots, theme, "device")
    page.locator(".heading .primary").click()
    expect(page.locator(".wires path")).to_have_count(4)
    screen(page, shots, theme, "connections")
    page.locator("[data-source]").nth(2).press("Enter")
    page.locator("[data-target]").first.press("Space")
    expect(page.locator(".picked .primary")).to_have_text("Vorschau · 1 Ziel")
    # The bar is always in view: reaching it by mouse or keyboard moves nothing.
    top = page.locator(".work").evaluate("e => e.scrollTop")
    page.locator(".picked .primary").focus()
    page.locator(".picked .primary").click()
    assert page.locator(".work").evaluate("e => e.scrollTop") == top
    expect(page.locator("dialog")).to_contain_text("Auch betroffen")
    expect(page.locator("dialog .affected")).to_contain_text("Wippe 1")
    expect(page.locator("dialog .affected")).not_to_contain_text("Schaltaktor")
    sides = page.locator("dialog .party")
    expect(sides).to_have_count(2)
    expect(sides.last).to_contain_text("Schaltaktor")
    expect(sides.last).to_contain_text("Bereits verbunden")
    screen(page, shots, theme, "preview")
    page.keyboard.press("Escape")
    page.locator(".ga").first.click()
    expect(page.locator("h1")).to_have_text("Deckenlicht")
    expect(page.locator(".work .option small").first).to_have_text(
        re.compile("^(Sendet|Empfängt) · ")
    )
    screen(page, shots, theme, "group")
    page.get_by_label("Trennen", exact=True).first.click()
    expect(page.locator("dialog")).to_contain_text("Schaltaktor")
    page.keyboard.press("Escape")
    page.get_by_label("Zurück", exact=True).click()
    expect(page.locator("[data-source]").nth(2)).to_have_attribute(
        "aria-pressed", "true"
    )
    page.get_by_label("Tabelle", exact=True).click()
    expect(page.locator(".table")).to_be_visible()
    expect(page.get_by_role("table")).to_contain_text("Schaltaktor · Deckenlicht")


def edits(page: Page, fixture: Fixture) -> None:
    page.get_by_label("Diagramm", exact=True).click()
    sources = page.locator("[data-source]")
    targets = page.locator("[data-target]")
    sources.nth(2).drag_to(targets.first)
    dialog = page.locator("dialog")
    expect(dialog).to_contain_text("Wippe 3")
    dialog.get_by_text("Ändern").click()
    dialog.locator("select").first.select_option("new")
    dialog.locator("input").first.fill("1/1/1")
    dialog.locator("input").last.fill(MARKUP)
    dialog.get_by_text("Vorschau").click()
    expect(dialog.get_by_text("Übernehmen")).to_be_visible()
    expect(dialog.get_by_label("Name", exact=True)).to_have_value(MARKUP)
    expect(dialog.locator("img")).to_have_count(0)
    dialog.get_by_text("Übernehmen").click()
    own = page.locator(".ga").filter(has_text="1/1/1")
    expect(own).to_have_count(1)
    own.click()
    expect(page.locator("h1")).to_contain_text(MARKUP)
    page.get_by_label("Trennen", exact=True).first.click()
    expect(dialog.locator(".affected")).to_contain_text("Schaltaktor")
    dialog.get_by_text("Übernehmen").click()
    expect(page.locator(".work .option")).to_have_count(1)
    page.locator(".rail .undo").click()
    expect(page.locator(".work .option")).to_have_count(2)
    page.get_by_label("Zurück", exact=True).click()
    expect(own).to_have_count(1)
    page.locator(".rail .undo").click()
    expect(own).to_have_count(0)
    page.locator(".rail .redo").click()
    expect(own).to_have_count(1)
    pairs = page.get_by_role("button", name="Paarweise", exact=True)
    for paired in (False, True):
        clear(page)
        expect(page.locator(".picked")).to_be_hidden()
        for i in [0, 1]:
            expect(pairs).to_have_count(0)
            sources.nth(i).click()
            targets.nth(i).click()
        if paired:
            pairs.click()
            expect(pairs).to_have_attribute("aria-pressed", "true")
        page.locator(".picked .primary").click()
        expect(dialog.locator("h3")).to_have_count(2 if paired else 1)
        page.keyboard.press("Escape")
    page.locator(".picked .primary").click()
    expect(dialog).to_be_visible()
    fixture.sample.pending.clear()
    dialog.get_by_text("Übernehmen").click()
    expect(page.locator(".message")).to_contain_text("geändert")
    expect(page.locator("[aria-pressed=true].port")).to_have_count(4)
    open_device(page, "Taster Sofa")
    page.locator(".tab").nth(1).click()
    page.locator(".param select").select_option("2")
    expect(page.locator(".param select")).to_have_value("2")
    split(page)
    page.get_by_label("Ansicht fixieren").first.click()
    page.locator(".pane").nth(1).locator(".tab").first.click()
    page.locator(".deviceInfo, .face").first.click()
    expect(page.locator("h1")).to_have_text(["Taster Sofa", "Taster Eingang"])
    fixture.send("disconnect")
    expect(page.locator(".message")).to_have_text("Verbindung unterbrochen")
    expect(page.locator(".message")).to_have_text("Verbindung wiederhergestellt")
    fixture.sample.state["busy"] = "Import läuft"
    fixture.send("busy")
    expect(page.locator(".message")).to_have_text("Import läuft")
    fixture.sample.state.update(project=None, file=None, busy=None)
    fixture.send("closed")
    expect(page.locator(".files .option").first).to_be_visible()
    expect(page.locator(".message")).to_have_text("Projekt geschlossen")


def ingress(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    parent = fixture.url + "frame"
    page.route(
        parent,
        lambda route: route.fulfill(content_type="text/html", body="<main></main>"),
    )
    page.goto(parent)
    page.set_content(f'<iframe width="400" height="850" src="{fixture.url}"></iframe>')
    frame = page.frame_locator("iframe")
    require_password(page)
    frame.locator("input[type=file]").set_input_files(
        {
            "name": "Datei.xknx",
            "mimeType": "application/octet-stream",
            "buffer": b"test",
        }
    )
    expect(frame.locator("input[type=password]")).to_be_focused()
    frame.locator("input[type=password]").fill("demo")
    frame.locator(".open .primary").click()
    expect(frame.locator("h1")).to_have_text("Wohnzimmer")
    assert not fixture.sample.state["is_copy"]
    before = page.evaluate("history.length")
    frame.locator(".deviceInfo, .face").first.click()
    expect(frame.locator("h1")).to_have_text("Taster Eingang")
    frame.locator('[data-tab="parameters"]').click()
    expect(frame.locator(".param input").first).to_be_visible()
    assert page.evaluate("history.length") <= before + 1
    page.evaluate("history.back()")
    expect(frame.locator(".param input")).to_have_count(0)
    expect(frame.locator("h1")).to_have_text("Taster Eingang")
    page.evaluate("history.back()")
    expect(frame.locator("h1")).to_have_text("Wohnzimmer")
    assert page.url == parent
    frame.get_by_label("Bearbeiten …").click()
    frame.locator("dialog input").fill(" ")
    frame.locator("dialog .primary").click()
    expect(frame.locator(".message")).to_have_text("Name fehlt")
    expect(frame.locator("h1")).to_have_text("Wohnzimmer")
    frame.locator("dialog input").fill(MARKUP)
    frame.locator("dialog .primary").click()
    expect(frame.locator("h1")).to_have_text(MARKUP)
    expect(frame.locator("img")).to_have_count(0)
    fixture.sample.files.remove("Datei.xknx")


def campus(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(language="en", project=None, file=None)
    page.goto(fixture.url)
    expect(page.locator(".files")).to_contain_text("Import as a new .xknx file")
    page.get_by_text("Campus.knxproj").click()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    page.get_by_label("Cards", exact=True).click()
    expect(page.locator(".tree img,.cards img")).to_have_count(0)
    expect(page.locator(".cards")).to_contain_text(MARKUP)
    assert page.locator(".product").count() < 30
    print("Mounted campus device cards", page.locator(".product").count())
    work = page.locator(".work")
    work.evaluate("e=>e.scrollTop=12000")
    page.wait_for_timeout(150)
    pos = work.evaluate("e=>e.scrollTop")
    assert pos > 11000, pos
    start = time.perf_counter()
    page.locator(".product .face").nth(10).click()
    expect(page.locator(".work .cards")).to_have_count(0)
    expect(page.locator("h1")).to_be_visible()
    print("Campus room to device in ms", round((time.perf_counter() - start) * 1000))
    page.get_by_label("Back", exact=True).click()
    expect(page.locator(".cards")).to_be_visible()
    assert abs(work.evaluate("e=>e.scrollTop") - pos) < 2, (
        pos,
        work.evaluate("e=>e.scrollTop"),
    )
    for _ in range(3):
        fixture.send("changed")
    page.wait_for_timeout(400)
    assert abs(work.evaluate("e=>e.scrollTop") - pos) < 2
    work.evaluate("e=>e.scrollTop=0")
    page.locator(".product .producttools button").nth(7).click()
    page.get_by_role("button", name="As Target").click()
    page.locator("[data-target]").first.click()
    expect(page.locator("dialog")).to_contain_text("Choose Object")
    page.keyboard.press("Escape")
    page.locator(".banks button").last.click()
    page.keyboard.press("Enter")
    assert page.locator(".port").count() < 40
    work.evaluate("e=>e.scrollTop=e.scrollHeight")
    page.wait_for_timeout(200)
    assert page.locator(".port").count() < 40


def workshop(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.goto(fixture.url)
    page.get_by_role("button", name=re.compile("^" + re.escape(TRIAL))).press("Enter")
    expect(page.locator("h1")).to_have_text("Wohnzimmer")


def open_device(page: Page, name: str) -> None:
    if page.locator(".picked").get_by_label("Auswahl aufheben").first.is_visible():
        # The first press looks for a partner of what is picked, the second for anything.
        page.keyboard.press("Control+k")
        expect(page.locator("#query")).to_be_focused()
    page.keyboard.press("Control+k")
    page.locator("#query").fill(name)
    page.locator(".results button").first.press("Enter")
    expect(page.locator("h1")).to_have_text(name)


def clear(page: Page) -> None:
    expect(page.locator(".board")).to_be_visible()
    button = page.locator(".picked").get_by_label("Auswahl aufheben")
    if button.is_visible():
        button.click()


def propose(page: Page) -> None:
    """The preview of the first source with the second target."""
    clear(page)
    page.locator("[data-source]").first.click()
    page.locator("[data-target]").nth(1).click()
    page.locator(".picked .primary").click()


def banks(page: Page, left: int, right: int) -> None:
    for label, i in [("Quellen", left), ("Ziele", right)]:
        picker = page.get_by_role("button", name=label, exact=True)
        picker.click()
        if i:
            address = {4: "1.1.12", 6: "1.1.20", 9: "1.1.21"}.get(i, f"1.2.{i}")
            page.keyboard.type(address)
        page.keyboard.press("Enter")
        expect(picker).to_have_attribute("value", str(i))


def room_targets(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    devices = fixture.sample.data["devices"]
    for pt in devices[4]["points"]:
        pt["room_id"] = 3
    targets = devices[9]["points"]
    targets[1]["label"] = "Esstisch Süd"
    targets[2]["objects"][0]["function"] = "Esstisch"
    targets[1]["serves"] = [dict(room=3, via="name", text="Wohnzimmer")]
    targets[2]["serves"] = [dict(room=7, via="link", text="Küche")]
    targets[0]["objects"][0]["links"] = []
    page.reload()
    dialog = links_of(page, 4, 9)
    board = page.locator(".board")
    expect(board).to_contain_text("Für diesen Bereich")
    # On a phone the virtualized board mounts the next section on scroll.
    page.locator(".work").first.evaluate("e => e.scrollTop = e.scrollHeight")
    expect(board).to_contain_text("Noch frei")
    headings = board.locator(".roomSection")
    expect(headings).to_have_count(2)
    assert headings.evaluate_all("""items => items.every(heading =>
        Math.abs(heading.closest('.line').getBoundingClientRect().bottom -
                 heading.getBoundingClientRect().bottom) < 1)""")
    expect(board.locator("[data-target]").first).to_contain_text("Vermutung")
    other = board.get_by_role("button", name="Alle anderen (2)")
    other.scroll_into_view_if_needed()
    screen(page, shots, theme, "rooms")
    other.click()
    page.locator(".work").first.evaluate("e => e.scrollTop = e.scrollHeight")
    expect(board.locator("[data-target]")).to_have_count(4)
    board.locator("[data-source]").first.click()
    page.keyboard.press("Control+k")
    query = dialog.locator("#query")
    folded = dialog.locator(".others")
    expect(folded).to_have_attribute("aria-expanded", "false")
    query.fill("küchenaktor")
    expect(dialog).to_contain_text("Für diesen Bereich")
    expect(dialog).to_contain_text("Vermutung")
    expect(dialog.locator(".option")).to_have_count(4)
    screen(page, shots, theme, "room-search")
    query.fill("")
    expect(folded).to_have_attribute("aria-expanded", "false")
    page.keyboard.type("Esstisch")
    expect(dialog.locator(".option.cur b")).to_have_text("Esstisch")
    query.press("Enter")
    expect(dialog).not_to_be_visible()
    expect(page.locator(".picked")).to_contain_text("Esstisch")
    expect(page.locator(".picked")).not_to_contain_text("Esstisch Süd")


def name_channel(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    first, second = fixture.sample.data["devices"][4]["points"][:2]
    first.update(
        label="Channel 1 (...)", name_parameter=dict(ref_id="4:name", maximum=8)
    )
    second.update(label="Channel 2 (...)")
    page.reload()
    dialog = links_of(page)
    page.get_by_label("Details · Channel 2 (...)").click()
    expect(dialog).not_to_contain_text("Kanal benennen")
    page.keyboard.press("Escape")
    page.get_by_label("Details · Channel 1 (...)").click()
    dialog.get_by_role("button", name="Kanal benennen").click()
    field = dialog.locator("input")
    expect(field).to_be_focused()
    page.keyboard.type("Door top!")
    expect(field).to_have_value("Door top")
    screen(page, shots, theme, "name-channel")
    reload_board(page, fixture)
    expect(field).to_have_value("Door top")
    field.press("Enter")
    expect(dialog).not_to_be_visible()
    assert fixture.sample.data["values"]["4:name"] == "Door top"
    page.get_by_label("Details · Channel 1 (...)").click()
    dialog.get_by_role("button", name="Kanal benennen").click()
    field.fill("Other")
    fixture.sample.state["revision"] += 1
    reload_board(page, fixture)
    expect(field).to_have_value("Other")
    expect(dialog.locator(".primary")).to_be_disabled()
    field.press("Enter")
    expect(field).to_have_value("Other")
    page.keyboard.press("Escape")


def device_chooser(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    workshop(page, fixture)
    living = fixture.sample.data["spaces"][0]["children"][0]["children"][0]
    next(n for n in living["children"] if n["id"] == 6).update(
        device_class="switch", is_rail_mounted=True
    )
    page.reload()
    dialog = links_of(page, 4, 0)
    picker = page.get_by_role("button", name="Ziele", exact=True)
    picker.click()
    query = dialog.locator("input")
    expect(query).to_be_focused()
    expect(dialog.locator(".device-switch")).to_be_visible()
    expect(dialog).to_contain_text("REG")
    assert dialog.locator(".chooser .option > svg:first-child").evaluate_all(
        "icons => new Set(icons.map(i => getComputedStyle(i).color)).size === 1"
    )
    screen(page, shots, theme, "chooser")
    dialog.get_by_role("button", name="Schaltaktor", exact=True).click()
    expect(dialog.locator(".option")).to_have_count(1)
    query.fill("wohn schltaktor")
    reload_board(page, fixture)
    expect(query).to_have_value("wohn schltaktor")
    query.press("Enter")
    expect(picker).to_have_attribute("value", "6")
    reload_board(page, fixture)
    expect(picker).to_have_attribute("value", "6")
    page.get_by_role("button", name="Quellen", exact=True).click()
    query.fill("1.1.20")
    expect(dialog.locator(".option")).to_be_disabled()
    query.press("Escape")
    picker.click()
    query.press("ArrowDown")
    query.press("ArrowUp")
    query.press("Enter")
    expect(picker).to_have_attribute("value", "0")
    # Only the general search finds this transposition, after the local results.
    picker.click()
    page.route(
        "**/api/search?q=Schaltakotr",
        lambda route: route.fulfill(json=[dict(kind="device", id="6")]),
        times=2,
    )
    query.fill("Schaltakotr")
    expect(dialog.locator(".option.cur")).to_contain_text("Schaltaktor")
    query.press("Enter")
    expect(picker).to_have_attribute("value", "6")
    picker.click()
    query.fill("Schaltakotr")
    query.press("Enter")
    expect(dialog).not_to_be_visible()
    expect(picker).to_have_attribute("value", "6")


def directions(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    page.locator(".tab").nth(2).press("Enter")
    dialog = page.locator("dialog")
    source = page.locator("[data-source]")
    target = page.locator("[data-target]")

    def apply(ids: list[int]) -> None:
        expect(dialog.locator("#popTitle")).to_have_text("Vorschau")
        preview = next(reversed(fixture.sample.pending.values()))
        assert [x["object_id"] for x in preview[0]["added"]] == ids
        previous = page.locator(".banks").element_handle()
        dialog.get_by_text("Übernehmen").press("Enter")
        assert previous
        previous.wait_for_element_state("hidden")
        expect(dialog).not_to_be_visible()
        expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))

    def go() -> None:
        # Unlike a click, a key press doesn't wait until both sides are picked.
        expect(page.locator(".picked .primary")).to_be_enabled()
        page.locator(".picked .primary").press("Enter")

    banks(page, 4, 6)
    expect(page.locator(".wires path")).to_have_count(4)
    source.nth(2).press("Enter")
    expect(target.first).to_have_class(re.compile("fits"))
    target.first.press("Enter")
    go()
    apply([42])
    banks(page, 10, 10)
    expect(source).to_have_count(2)
    expect(target).to_have_count(2)
    # The channel hears its own address: no wire leads back to it.
    expect(page.locator(".wires path")).to_have_count(1)
    banks(page, 10, 11)
    source.first.press("Enter")
    target.first.press("Enter")
    choices = dialog.locator(".choice")
    expect(choices.first).to_contain_text("Slave")
    expect(choices.last).to_contain_text("Untertyp prüfen")
    expect(choices).to_have_count(2)
    expect(dialog).not_to_contain_text("false")
    screen(page, shots, theme, "slave")
    choices.first.press("Enter")
    go()
    apply([1000, 1102])
    banks(page, 13, 12)
    source.first.press("Enter")
    target.first.press("Enter")
    go()
    apply([1300])
    banks(page, 12, 13)
    source.first.press("Enter")
    expect(choices).to_have_count(1)
    choices.first.press("Enter")
    target.first.press("Enter")
    expect(choices.first).to_contain_text("Anzeige")
    choices.first.press("Enter")
    go()
    dialog.get_by_text("Ändern").press("Enter")
    dialog.locator("select").first.select_option("existing")
    dialog.locator("select").last.select_option("10")
    dialog.get_by_text("Vorschau").press("Enter")
    apply([1301])
    banks(page, 13, 14)
    source.nth(1).press("Enter")
    target.first.press("Enter")
    go()
    apply([1302, 1401])
    banks(page, 13, 12)
    source.nth(1).press("Enter")
    target.first.press("Enter")
    expect(choices.first).to_contain_text("Untertyp prüfen")
    expect(choices.last).to_be_disabled()
    expect(choices.last).to_contain_text("Andere Größe")
    expect(choices).to_have_count(4)
    expect(dialog).to_contain_text("Funktion unklar")
    screen(page, shots, theme, "mismatch")
    page.keyboard.press("Escape")
    clear(page)
    banks(page, 13, 15)
    expect(target.first).to_contain_text("Gruppe 1")
    expect(page.locator(".work")).to_contain_text("Wirkt auf mehrere Kanäle")
    source.first.press("Enter")
    target.last.press("Enter")
    choices.first.press("Enter")
    go()
    expect(dialog).to_contain_text("Wirkt auf mehrere Kanäle")
    screen(page, shots, theme, "central")
    page.keyboard.press("Escape")
    page.locator(".end:has([data-source]) .sq").first.press("Enter")
    dialog.get_by_text("Anderes Objekt wählen").first.press("Enter")
    expect(choices.first).to_contain_text("Schalten")


def devices(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    empty = page.locator("article").filter(has_text="Koppler")
    expect(empty).not_to_contain_text("Verbinden")
    open_device(page, "Koppler")
    expect(page.locator(".work")).to_contain_text(
        "Dieses Gerät hat zurzeit keine Kommunikationsobjekte"
    )
    expect(page.locator(".tab[aria-label=Verbindungen]")).to_have_count(0)
    expect(page.locator(".heading")).to_contain_text("Parameter")
    open_device(page, "DALI")
    expect(page.locator(".work")).to_contain_text("Nur lesbar")
    expect(page.locator(".work")).to_contain_text("Wirkt auf mehrere Kanäle")
    open_device(page, "Klimaanlage")
    expect(page.locator(".heading").first).not_to_contain_text("Parameter")
    unit = page.locator(".work .option")
    expect(unit).to_have_count(1)
    expect(unit).to_contain_text("Ein/Aus")
    expect(unit).to_contain_text("+ 1 weitere")
    unit.press("Enter")
    dialog = page.locator("dialog")
    expect(dialog).to_contain_text("2/0/9")
    expect(dialog).to_contain_text("2/0/10")
    expect(dialog.locator(".function h3").last).to_have_text("Sonstiges")
    expect(dialog.locator(".object small").last).to_contain_text(" · #4")
    expect(dialog).to_contain_text("MFG X")
    expect(dialog).to_contain_text("1.011")
    inferred = dialog.locator(".object small").filter(has_text="vermutet")
    expect(inferred).to_have_attribute(
        "title", "Datentyp aus der Beschreibung des Herstellers"
    )
    expect(dialog).to_contain_text("1.001")
    screen(page, shots, theme, "climate")
    page.keyboard.press("Escape")
    open_device(page, "Modul")
    page.locator(".heading .primary").press("Enter")
    expect(page.locator(".banks button").first).to_have_attribute("value", "0")
    expect(page.locator(".banks button").last).to_have_attribute("value", "0")
    page.get_by_role("button", name="Als Ziel", exact=True).press("Enter")
    expect(page.locator(".banks button").last).to_have_attribute("value", "17")


def project_list(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    sample = fixture.sample
    sample.state.update(project=None, file=None, language="de")
    before = sample.files
    try:
        sample.files = []
        page.goto(fixture.url)
        expect(page.locator(".files")).to_contain_text("Keine Einträge")
        expect(page.get_by_label("Neues Projekt", exact=True)).to_be_enabled()
        sample.files = [
            "West" * 48 + ".xknx",
            *[f"Campus {i}.xknx" for i in range(300)],
        ]
        page.reload()
        rows = page.locator(".files .option")
        expect(rows.first).to_contain_text("West" * 48)
        assert rows.count() < 20
        screen(page, shots, theme, "long-files")
        page.locator(".files").evaluate("e=>e.scrollTop=e.scrollHeight")
        expect(rows.last).to_contain_text("Campus 299")
        page.locator(".files .sq").last.press("Enter")
        page.get_by_role("menuitem", name="Als Kopie öffnen").press("Enter")
        expect(page.locator("h1")).to_have_text("Wohnzimmer")
        assert sample.last_open == {"name": "Campus 299.xknx", "copy": True}
    finally:
        sample.files = before


def trial(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="fr")
    page.goto(fixture.url)
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator(".files")).to_contain_text("Trial copy")
    page.get_by_text(TRIAL).click()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    assert fixture.sample.last_open == {"name": TRIAL, "copy": False}


def outage(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    parent = fixture.url + "wrapper"
    page.route(
        parent,
        lambda route: route.fulfill(content_type="text/html", body="<main></main>"),
    )
    page.goto(parent)
    page.set_content(f'<iframe width="400" height="850" src="{fixture.url}"></iframe>')

    page.evaluate(
        """() => window.addEventListener("message",e=>document.title=e.data.type)"""
    )
    frame = page.frame_locator("iframe")
    require_password(page)
    frame.locator(".files .option").first.click()
    password = frame.locator("input[type=password]")
    password.fill("keep this")
    page.route(
        "**/api/project/open",
        lambda route: route.fulfill(status=401, content_type="text/html", body="login"),
        times=1,
    )
    frame.locator("form .primary").click()
    expect(frame.locator(".message")).to_contain_text("Anmeldung abgelaufen")
    expect(page).to_have_title("xknx_editor/signed_out")
    expect(password).to_have_value("keep this")
    # The panel loads a new document after renewing its session.
    page.evaluate("() => {const f=document.querySelector('iframe'); f.src=f.src}")
    page.wait_for_timeout(350)
    expect(password).to_have_count(0)
    frame.locator(".files .option").first.click()
    expect(frame.locator("h1")).to_have_text("Wohnzimmer")
    frame.get_by_label("Bearbeiten …").click()
    frame.locator("dialog input").fill("Neuer Name")
    frame.locator("dialog textarea").last.fill("Notiz")
    page.route(
        "**/api/details",
        lambda route: route.fulfill(status=401, content_type="text/html", body="login"),
        times=1,
    )
    frame.locator("dialog .primary").click()
    expect(frame.locator(".message")).to_contain_text("Anmeldung abgelaufen")
    page.evaluate("() => {const f=document.querySelector('iframe'); f.src=f.src}")
    page.wait_for_timeout(350)
    expect(frame.locator("dialog input")).to_have_value("Neuer Name")
    page.route(
        "**/api/details",
        lambda route: route.fulfill(
            status=503, content_type="text/html", body="unavailable"
        ),
        times=1,
    )
    frame.locator("dialog .primary").click()
    expect(frame.locator(".message")).to_contain_text("Verbindung unterbrochen")
    expect(frame.locator("dialog input")).to_have_value("Neuer Name")
    expect(frame.locator("h1")).to_have_text("Wohnzimmer")
    expect(frame.locator(".message")).to_contain_text("wiederhergestellt", timeout=5500)
    expect(frame.locator("dialog input")).to_have_value("Neuer Name")
    expect(frame.locator("dialog textarea").last).to_have_value("Notiz")
    frame.locator("dialog .primary").click()
    expect(frame.locator("h1")).to_have_text("Neuer Name")
    expect(frame.locator(".work .note")).to_have_text(["Notiz"])
    frame.locator(".deviceInfo, .face").first.click()
    frame.get_by_label("Weitere Aktionen").click()
    frame.get_by_label("Kopieren …").click()
    frame.get_by_role("spinbutton").fill("3")
    frame.get_by_role("checkbox").check()
    page.route(
        "**/api/devices/4/copy",
        lambda route: route.fulfill(status=401, content_type="text/html", body="login"),
        times=1,
    )
    frame.locator("dialog .primary").click()
    expect(frame.locator(".message")).to_contain_text("Anmeldung abgelaufen")
    page.evaluate("() => {const f=document.querySelector('iframe'); f.src=f.src}")
    expect(frame.get_by_role("spinbutton")).to_have_value("3")
    expect(frame.get_by_role("checkbox")).to_be_checked()
    frame.locator("dialog").get_by_label("Schließen").click()
    frame.locator(".tab").nth(1).click()
    delay = frame.locator(".param input").last
    delay.fill("42")
    page.route(
        "**/api/devices/4/parameters",
        lambda route: route.fulfill(status=401, content_type="text/html", body="login"),
        times=1,
    )
    delay.press("Enter")
    expect(frame.locator(".message")).to_contain_text("Anmeldung abgelaufen")
    page.evaluate("() => {const f=document.querySelector('iframe'); f.src=f.src}")
    page.wait_for_timeout(350)
    expect(delay).to_have_value("42")
    expect(frame.locator(".draft:visible")).to_have_count(1)
    delay.press("Escape")


def classic(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.goto(fixture.url)
    expect(page.locator("form")).to_be_visible()
    page.route(
        "**/api/state",
        lambda route: route.fulfill(
            status=404, content_type="text/html", body="missing"
        ),
    )
    page.route(
        fixture.url,
        lambda route: route.fulfill(content_type="text/html", body="<h1>Classic</h1>"),
    )
    fixture.send("disconnect")
    expect(page.locator("h1")).to_have_text("Classic", timeout=6000)


def form(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.locator(".tab").nth(1).click()
    expect(page.locator(".param input")).to_have_count(2)


def dependent(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    first = page.locator('[data-ref-id="4:0A"]')
    first.fill("1")
    first.press("Enter")
    expect(page.locator('[data-ref-id="4:0C"]')).to_have_value("0")
    expect(first).to_be_focused()
    first.fill("7")
    page.locator(".param select").select_option("2")
    page.locator("dialog .primary").click()
    check = page.get_by_role("checkbox", name="Sperre")
    check.click()
    expect(page.locator('[data-ref-id="4:0D"]')).to_be_visible()
    expect(check).to_be_focused()
    expect(first).to_have_value("7")
    check.click()
    expect(page.locator('[data-ref-id="4:0D"]')).to_have_count(0)
    expect(first).to_have_value("7")
    first.press("Escape")


def value_conflict(
    page: Page, fixture: Fixture, shots: Path | None = None, theme: str = "light"
) -> None:
    form(page, fixture)
    field = page.locator(".param input").last
    field.focus()

    def change(value: str) -> None:
        fixture.sample.data["values"]["4:0B"] = value
        fixture.sample.state["revision"] += 1
        fixture.send("changed")

    change("33")
    expect(page.locator(".param").last).to_contain_text("33")
    expect(field).to_have_value("85")
    expect(field).to_be_focused()
    field.press("Shift+Tab")
    expect(field).to_have_value("33")
    field.fill("44")
    change("55")
    expect(page.locator(".draft:visible")).to_contain_text("55")
    expect(field).to_have_value("44")
    field.press("Enter")
    expect(page.locator("dialog[open]")).to_have_count(0)
    expect(field).to_be_focused()
    page.locator(".pending .outline").click()
    dialog = page.locator("dialog")
    expect(dialog).to_contain_text("55")
    screen(page, shots, theme, "conflict")
    assert fixture.sample.data["values"]["4:0B"] == "55"
    page.keyboard.press("Escape")
    field.press("Escape")
    expect(field).to_have_value("55")
    field.fill("66")
    change("77")
    expect(page.locator(".draft:visible")).to_contain_text("77")
    field.press("Enter")
    page.locator(".pending .outline").click()
    dialog.locator(".primary").click()
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert fixture.sample.data["values"]["4:0B"] == "66"


def tab_order(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    first = page.locator('[data-ref-id="4:0A"]')
    last = page.locator('[data-ref-id="4:0B"]')
    first.fill("2")
    first.press("Tab")
    expect(last).to_be_focused()
    page.keyboard.type("34")
    page.keyboard.press("Shift+Tab")
    expect(first).to_be_focused()
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert fixture.sample.data["values"] == {"4:0A": "2", "4:0B": "34"}


def queued(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.evaluate("""() => {
        const original=window.fetch
        window.posts=[]
        window.fetch=async (path,options)=>{
            if (path.endsWith("/parameters") && options.body) {
                window.posts.push(JSON.parse(options.body))
                await new Promise(resolve=>setTimeout(resolve,300))
                if(window.fail) return new Response(JSON.stringify({error:{code:"stale",text:"Ungültig"}}),{status:409,headers:{"Content-Type":"application/json"}})
            }
            return original(path,options)
        }
    }""")
    fields = page.locator(".param input")
    revision = fixture.sample.state["revision"]

    def enter(a: str, b: str) -> None:
        fields.first.fill(a)
        fields.first.press("Enter")
        fields.last.fill(b)
        fields.last.press("Enter")

    enter("23", "43")
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert fixture.sample.data["values"] == {"4:0A": "23", "4:0B": "43"}
    assert page.evaluate("posts.map(p=>p.revision)") == [revision, revision + 1]
    page.evaluate("window.fail=true")
    enter("24", "47")
    skipped = page.locator(".skipped")
    expect(skipped).to_contain_text("Sendeverzögerung")
    expect(skipped).not_to_contain_text("4:0B")
    expect(skipped).to_contain_text("47")
    expect(page.locator("dialog[open]")).to_have_count(0)
    expect(fields.last).to_be_focused()
    fields.first.press("Escape")
    fields.last.press("Escape")
    assert page.evaluate("posts.length") == 3
    assert fixture.sample.data["values"] == {"4:0A": "23", "4:0B": "43"}


def address_required(
    page: Page, fixture: Fixture, shots: Path | None = None, theme: str = "light"
) -> None:
    form(page, fixture)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    dialog = page.locator("dialog[open]")

    def choose() -> None:
        propose(page)

    page.route(
        "**/api/links/preview",
        lambda route: route.fulfill(
            json={
                "revision": fixture.sample.state["revision"],
                "rows": [],
                "unpaired": [],
                "token": None,
                "notes": [
                    {"severity": "error", "text": "Adresse auswählen · 1/0/1, 1/0/2"}
                ],
            }
        ),
        times=1,
    )
    choose()
    expect(dialog).to_contain_text("1/0/1, 1/0/2")
    screen(page, shots, theme, "address")
    expect(dialog.locator("select").first).to_have_value("")
    button = dialog.locator(".primary")
    expect(button).to_be_disabled()
    dialog.locator("select").first.select_option("new")
    expect(dialog).to_contain_text("Bitte gib eine Gruppenadresse ein.")
    expect(button).to_be_disabled()
    dialog.locator("input").first.fill("  ")
    expect(button).to_be_disabled()
    dialog.locator("input").first.fill("1/1/1")
    expect(button).to_be_enabled()
    dialog.locator("select").first.select_option("existing")
    expect(dialog.locator("select").last).to_have_value("")
    expect(button).to_be_disabled()
    dialog.locator("select").last.select_option("2")
    button.click()
    expect(dialog).to_contain_text("Übernehmen")


def preview_refused(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    dialog = page.locator("dialog[open]")

    def choose() -> None:
        propose(page)

    page.route(
        "**/api/links/preview",
        lambda route: route.fulfill(
            status=422, json={"error": {"code": "refused", "text": "Adresse gesperrt"}}
        ),
        times=1,
    )
    choose()
    expect(dialog).to_contain_text("Adresse gesperrt")
    expect(dialog.locator("select").first).to_have_value("")
    dialog.locator("select").first.select_option("new")
    dialog.locator("input").first.fill("1/1/1")
    dialog.locator("input").last.fill("Lampe")
    dialog.locator(".primary").click()
    expect(dialog).to_contain_text("Übernehmen")


def cancel_preview(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    dialog = page.locator("dialog[open]")

    def choose() -> None:
        propose(page)

    choose()
    dialog.get_by_label("Abbrechen").click()
    expect(page.locator("[data-target]").nth(1)).to_have_attribute(
        "aria-pressed", "true"
    )
    page.locator(".picked .primary").click()
    expect(dialog).to_contain_text("Übernehmen")


def leave_form(
    page: Page, fixture: Fixture, shots: Path | None = None, theme: str = "light"
) -> None:
    form(page, fixture)
    delay = page.locator(".param input").last
    delay.fill("88")
    page.locator(".tab").first.click()
    dialog = page.locator("dialog[open]")
    expect(dialog).to_contain_text("Entwurf")
    screen(page, shots, theme, "discard")
    dialog.get_by_label("Abbrechen").click()
    expect(delay).to_have_value("88")
    page.locator('.pages [data-page="1"]').click()
    page.keyboard.press("Escape")
    expect(page.locator(".pages [aria-current]")).to_have_attribute("data-page", "0")
    expect(delay).to_have_value("88")
    page.keyboard.press("Alt+ArrowLeft")
    dialog.get_by_label("Verwerfen").click()
    expect(page.locator(".deviceInfo, .face").first).to_be_visible()
    assert not fixture.sample.data["values"]


def page_list(page: Page, fixture: Fixture) -> None:
    pages = [dict(id="0", label="Allgemein", children=[])] + [
        dict(
            id=str(n),
            label=f"Kanal {n}",
            children=[dict(id=f"{n}-a", label="Schalten", children=[])],
        )
        for n in range(1, 40)
    ]
    pages[31] |= dict(changed=2)

    def many(route: Route) -> None:
        response = route.fetch()
        body = response.json()
        body["pages"] = pages
        route.fulfill(response=response, json=body)

    pattern = re.compile(r"/api/devices/\d+$")
    page.route(pattern, many)
    form(page, fixture)
    nav = page.locator(".pages")
    current = nav.locator("[aria-current]")
    expect(nav.locator("button")).to_have_count(79)
    # Shows where values differ from their default, without opening each page.
    expect(nav.locator(".changes")).to_have_text(["2"])
    expect(nav.locator('[data-page="31"]')).to_have_attribute(
        "aria-label", "Kanal 31 · 2 Werte weichen vom Standard ab"
    )
    expect(current).to_have_attribute("data-page", "0")
    nav.locator('[data-page="30-a"]').click()
    # Equal names stay distinguishable, and the chosen page stays in sight.
    expect(current).to_have_attribute("aria-label", "Kanal 30 · Schalten")
    expect(page.locator(".inner .heading")).to_contain_text("Kanal 30 · Schalten")
    expect(current).to_be_in_viewport()
    size = page.viewport_size
    assert size
    side = nav.bounding_box()
    param = page.locator(".param").first.bounding_box()
    assert side and param and side["x"] + side["width"] <= param["x"]
    page.set_viewport_size({"width": 400, "height": 850})
    wait_until(
        page,
        "() => document.querySelector('.pages').getBoundingClientRect().bottom"
        " <= document.querySelector('.param').getBoundingClientRect().top",
    )
    assert page.evaluate(
        "() => document.documentElement.scrollWidth <= innerWidth"
        " && [...document.querySelectorAll('.work')].every(w => w.scrollWidth <= w.clientWidth)"
    )
    page.set_viewport_size(size)
    # The resize reloads the view; let a running answer finish first.
    page.unroute_all(behavior="wait")


def steady_width(page: Page, fixture: Fixture) -> None:
    """Content keeps its place while a scrollbar comes and goes."""
    form(page, fixture)
    widths = page.locator(".work").evaluate(
        """work => {
          const filler = document.createElement("div")
          const measure = () => work.clientWidth
          work.replaceChildren(filler)
          const short = measure()
          filler.style.height = "9000px"
          return [short, measure(), work.offsetWidth]
        }"""
    )
    assert widths[0] == widths[1] < widths[2], widths


def dialog_width(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    size = page.viewport_size
    assert size
    page.keyboard.press("Control+k")
    dialog = page.locator("dialog[open]")
    expect(dialog.locator(".results")).to_be_attached()
    width = "d => d.getBoundingClientRect().width"
    assert dialog.evaluate(width) > 800
    page.set_viewport_size({"width": 400, "height": 850})
    assert dialog.evaluate(width) <= 400
    page.set_viewport_size(size)
    page.keyboard.press("Escape")
    # A short question stays small.
    page.locator(".param input").last.fill("88")
    page.locator(".tab").first.click()
    expect(dialog).to_contain_text("Entwurf")
    assert dialog.evaluate(width) <= 520
    dialog.get_by_label("Verwerfen").click()


def browser_leave(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    delay = page.locator(".param input").last
    delay.click()
    delay.fill("49")
    page.once("dialog", lambda prompt: prompt.dismiss())
    with page.expect_event("dialog", timeout=1700) as pending:
        page.evaluate("setTimeout(()=>location.reload(),10)")
    assert pending.value.type == "beforeunload"
    expect(delay).to_have_value("49")
    delay.press("Escape")
    page.reload()
    expect(page.locator(".deviceInfo, .face").first).to_be_visible()


def during_refresh(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    delay = page.locator(".param input").last
    delay.fill("44")
    page.evaluate("""() => {
        const original=window.fetch
        window.fetch=async (path,options)=>{
            if (path.includes("/parameters?") && !window.loading){
                document.body.dataset.loading="true";window.loading=true
                await new Promise(resolve=>setTimeout(resolve,700))
            }
            return original(path,options)
        }
    }""")
    fixture.sample.data["values"]["4:0B"] = "55"
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator("body")).to_have_attribute("data-loading", "true")
    with page.expect_response("**/api/devices/4/parameters") as reply:
        delay.press("Enter")
    assert reply.value.status == 409
    assert fixture.sample.data["values"]["4:0B"] == "55"
    expect(page.locator(".draft:visible")).to_contain_text("55")
    delay.press("Escape")


def fast_tab(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.evaluate("""() => {
        const original=window.fetch
        window.posts=[]
        window.fetch=async (path,options)=>{
            if (path.endsWith("/parameters") && options.body){
                posts.push(JSON.parse(options.body))
                await new Promise(resolve=>setTimeout(resolve,300))
            }
            return original(path,options)
        }
    }""")
    fields = page.locator(".param input")
    fields.first.fill("1")
    page.keyboard.press("Tab")
    assert fields.last.evaluate("e=>document.activeElement===e")
    page.keyboard.type("37")
    expect(page.locator(".unsaved")).to_contain_text("37")
    expect(fields.last).to_be_focused()
    expect(page.locator(".pending")).to_contain_text("Tab")
    page.keyboard.type("4")
    expect(fields.last).to_have_value("0")
    page.keyboard.press("Enter")
    page.keyboard.type("8")
    expect(fields.last).to_have_value("8")
    fields.last.press("Escape")
    expect(fields.last).to_have_value("0")
    expect(page.locator(".unsaved")).to_contain_text("Eingabe unvollständig")
    assert page.evaluate("posts.length") == 1
    assert fixture.sample.data["values"] == {"4:0A": "1"}


def refused_tab(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.evaluate("""() => {
      const original=window.fetch
      let first=true
      window.fetch=async(path,options)=>{
        if(first && path.endsWith("/parameters") && options.body){
          first=false
          await new Promise(resolve=>setTimeout(resolve,250))
          return new Response(JSON.stringify({error:{code:"refused",text:"Zu groß"}}),{status:422,headers:{"Content-Type":"application/json"}})
        }
        return original(path,options)
      }
    }""")
    fields = page.locator(".param input")
    fields.first.fill("88")
    page.keyboard.press("Tab")
    page.keyboard.type("7")
    page.keyboard.press("Enter")
    expect(page.locator(".draft:visible").first).to_contain_text("Zu groß")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    assert fixture.sample.data["values"] == {"4:0B": "7"}
    expect(fields.first).to_have_value("88")
    fields.first.press("Escape")


def preview_status(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    dialog = page.locator("dialog[open]")

    def choose() -> None:
        propose(page)

    def refuse(code: int) -> None:
        page.route(
            "**/api/links/preview",
            lambda route: route.fulfill(status=code, json={"detail": "Denied"}),
            times=1,
        )

    for status in (400, 409, 403):
        refuse(status)
        choose()
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text(
            "Anmeldung abgelaufen" if status == 403 else f"({status})"
        )
        page.keyboard.press("Escape")


def during_save(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    fields = page.locator(".param input")
    page.evaluate("""() => {
        const original=window.fetch
        window.loads=0
        window.fetch=async (path,options)=>{
            if(path.includes("/parameters?") && ++loads<=2)
                return new Response(JSON.stringify({error:{code:"refused",text:"Parameter werden geladen."}}),{status:422,headers:{"Content-Type":"application/json"}})
            return original(path,options)
        }
    }""")
    fields.first.fill("31")
    page.keyboard.press("Tab")
    field = fields.last.element_handle()
    page.keyboard.type("76")
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".message")).to_contain_text("geladen")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    assert field and field.evaluate("e=>document.activeElement===e")
    page.keyboard.type("4")
    expect(fields.last).to_have_value("746")
    page.keyboard.press("Enter")
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert fixture.sample.data["values"] == {"4:0A": "31", "4:0B": "746"}


def duplicate_save(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.evaluate("""() => {
        const original=window.fetch
        window.posts=[]
        window.fetch=async (path,options)=>{
            if (path.endsWith("/parameters") && options.body){
                posts.push(JSON.parse(options.body))
                await new Promise(resolve=>setTimeout(resolve,200))
            }
            return original(path,options)
        }
    }""")
    field = page.locator(".param input").last
    field.fill("5")
    field.press("Enter")
    page.keyboard.press("Enter")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert page.evaluate("posts.map(p=>p.value)") == ["5"]


def own_value(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.evaluate("""() => {
        const original=window.fetch
        window.posts=[]
        window.fetch=async (path,options)=>{
            if (path.endsWith("/parameters") && options.body){
                posts.push(JSON.parse(options.body))
                await new Promise(resolve=>setTimeout(resolve,200))
            }
            return original(path,options)
        }
    }""")
    field = page.locator(".param input").last
    field.fill("5")
    field.press("Enter")
    page.keyboard.type("7")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    expect(field).to_have_value("57")
    field.press("Enter")
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert fixture.sample.data["values"]["4:0B"] == "57"


def same_field_queue(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.evaluate("""() => {
        const original=window.fetch
        window.posts=[]
        window.fetch=async (path,options)=>{
            if (path.endsWith("/parameters") && options.body){
                posts.push(JSON.parse(options.body))
                await new Promise(resolve=>setTimeout(resolve,200))
            }
            return original(path,options)
        }
    }""")
    field = page.locator(".param input").last
    field.fill("5")
    field.press("Enter")
    page.keyboard.type("7")
    page.keyboard.press("Enter")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert page.evaluate("posts.map(p=>p.value)") == ["5", "57"]
    assert fixture.sample.data["values"]["4:0B"] == "57"


def address_rows(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    dialog = page.locator("dialog[open]")

    def choose() -> None:
        propose(page)

    people = [
        dict(
            object_id=i,
            device=f"Teilnehmer {i}",
            label="Licht",
            space="Zimmer",
            sends=False,
        )
        for i in range(20)
    ] + [
        dict(
            object_id=None,
            device="Busschnittstelle",
            label=f"1.0.{i}",
            space="",
            sends=False,
            interface=True,
        )
        for i in range(3)
    ]
    secure = {"severity": "warning", "text": "KNX Data Secure ist aktiv."}
    reason = "Das Ziel hat schon mehrere Adressen."
    rows = [
        dict(
            address=f"1/0/{g}",
            group_address_id=g,
            name="Licht",
            dpt="",
            added=[],
            removed=[],
            others=people,
            notes=[secure],
        )
        for g in (4, 7)
    ]
    for width in (1600, 390):
        page.set_viewport_size(
            {"width": width, "height": 850 if width == 390 else 1000}
        )
        if width == 390:
            # Wait for the breakpoint redraw. Otherwise clear() can see the old
            # board and then look for its selection while the new board loads.
            expect(page.locator(".side")).to_have_count(0)
        page.route(
            "**/api/links/preview",
            lambda route: route.fulfill(
                json={
                    "revision": fixture.sample.state["revision"],
                    "rows": rows,
                    "unpaired": [],
                    "token": None,
                    "choices": [
                        dict(
                            request=0, reason=reason, group_address_ids=[4, 7], new=None
                        )
                    ],
                    "notes": [{"severity": "error", "text": reason}],
                }
            ),
            times=1,
        )
        choose()
        # Every candidate is one line, what they have in common is said once.
        expect(dialog.locator(".choices .option")).to_have_count(2)
        expect(dialog.locator(".choices .option").first).to_contain_text(
            "20 Teilnehmer"
        )
        expect(dialog.locator(".participants,.affected")).to_have_count(0)
        expect(dialog.get_by_text("KNX Data Secure ist aktiv.")).to_have_count(1)
        expect(dialog.locator(".interfaces")).to_have_count(1)
        dialog.get_by_text("3 Busschnittstellen").click()
        expect(dialog.get_by_text("1.0.0, 1.0.1, 1.0.2")).to_be_visible()
        # The next step and its reason stay on screen, there is no dead button.
        expect(dialog.get_by_label("Übernehmen")).to_have_count(0)
        next_step = dialog.locator(".foot .primary")
        for top in (0, 9999):
            dialog.evaluate("(d, y) => (d.scrollTop = y)", top)
            expect(dialog.locator(".foot p")).to_have_text(reason)
            expect(dialog.locator(".foot p")).to_be_in_viewport(ratio=1)
            expect(next_step).to_be_in_viewport(ratio=1)
        next_step.click()
        expect(dialog.locator("h2")).to_have_text("Adresse wählen")
        expect(dialog.locator(".candidate").first).to_be_visible()
        # Closing the search leads back to where it was opened.
        page.keyboard.press("Escape")
        expect(dialog.locator("h2")).to_have_text("Vorschau")
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
    page.set_viewport_size({"width": 1600, "height": 1000})


def impossible(page: Page, fixture: Fixture) -> None:
    """A preview that cannot be applied says why beside the button that helps."""
    form(page, fixture)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    page.route(
        "**/api/links/preview",
        lambda route: route.fulfill(
            json={
                "revision": fixture.sample.state["revision"],
                "rows": [],
                "choices": [],
                "unpaired": [],
                "token": None,
                "notes": [
                    {"severity": "warning", "text": "Bitte prüfen"},
                    {"severity": "error", "text": "Gruppentabellen voll"},
                ],
            }
        ),
        times=1,
    )
    page.route(
        "**/api/links/preview",
        lambda route: route.fulfill(
            json={
                "revision": fixture.sample.state["revision"],
                "rows": [
                    dict(
                        address="1/0/4",
                        group_address_id=4,
                        name="Licht",
                        reason="",
                        request=0,
                        range_id=None,
                        dpt=None,
                        added=[],
                        removed=[],
                        others=[],
                        notes=[{"severity": "error", "text": "Zu groß"}],
                    )
                ],
                "choices": [],
                "unpaired": [],
                "token": None,
                "notes": [],
            }
        ),
        times=1,
    )
    propose(page)
    dialog = page.locator("dialog[open]")
    expect(dialog.locator(".foot p")).to_have_text("Zu groß")
    expect(dialog.get_by_label("Übernehmen")).to_have_count(0)
    expect(dialog.locator(".foot .primary")).to_have_text("Ändern")
    dialog.locator(".foot .primary").click()
    # The next try fails without any row: the reason leads the address choice.
    dialog.locator(".primary").click()
    expect(dialog.locator(".error")).to_contain_text("Gruppentabellen voll")


def shutters(page: Page, fixture: Fixture) -> None:
    """One push button and several channels that have addresses and side functions."""
    workshop(page, fixture)
    actuator = fixture.sample.data["devices"][6]
    for j, point in enumerate(actuator["points"]):
        (move,) = point["objects"]
        move.update(function="Auf/Ab", dpt="1.008")
        stop = dict(move, id=600 + j, function="Stopp", dpt="1.007", links=[])
        measure = dict(
            move,
            id=700 + j,
            function="Fahrzeitmessung starten",
            role="service",
            links=[],
        )
        point["objects"][:] = [measure, stop, move]
    fits = [
        dict(object_id=o["id"], fit="possible", reason="Untertyp prüfen")
        for point in actuator["points"]
        for o in point["objects"]
    ]
    page.route("**/api/links/candidates", lambda route: route.fulfill(json=fits))
    page.locator('[data-tab="links"]').click()
    banks(page, 4, 6)
    dialog = page.locator("dialog[open]")
    page.locator("[data-source]").nth(2).click()
    targets = page.locator("[data-target]")

    # The main object leads and is recommended; side functions stand apart.
    targets.first.click()
    choices = dialog.locator(".choice")
    expect(choices).to_have_count(3)
    expect(choices.nth(0)).to_contain_text("Auf/Ab")
    expect(choices.nth(0)).to_contain_text("Empfohlen")
    expect(choices.nth(1)).to_contain_text("Stopp")
    expect(dialog.locator("h4 ~ .choice")).to_have_text(re.compile("Fahrzeitmessung"))
    expect(dialog.get_by_text("Empfohlen")).to_have_count(1)
    choices.nth(0).click()

    # The next channels take the same object and say so; again removes one.
    targets.nth(1).click()
    expect(page.locator(".message")).to_have_text("Wie beim ersten gewählt · Auf/Ab")
    targets.nth(2).click()
    picked = page.locator(".picked")
    expect(picked).to_contain_text("Wippe 3 · Schalten → 3 Ziele · Auf/Ab")
    expect(picked.locator(".primary")).to_have_text("Vorschau · 3 Ziele")
    # In view however far the page is scrolled, and pairs need several sources.
    expect(picked.locator(".primary")).to_be_in_viewport(ratio=1)
    expect(picked).not_to_contain_text("Paarweise")
    targets.nth(2).click()
    expect(picked).to_contain_text("Wippe 3 · Schalten → 2 Ziele · Auf/Ab")
    expect(dialog).to_have_count(0)

    page.locator(".picked .primary").click()
    expect(dialog.locator(".party").last).to_contain_text("Auf/Ab")
    expect(dialog.locator(".foot p")).to_contain_text("schon verschiedene Adressen")
    options = dialog.locator(".choices .option")
    expect(options).to_have_count(3)
    expect(options.first).to_contain_text("Neue gemeinsame Adresse · 1/0/")
    expect(options.first).to_contain_text("hören zusätzlich")
    options.first.click()
    expect(dialog.locator("h3")).to_contain_text("Neu")
    dialog.get_by_text("Übernehmen").click()
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    objects = fixture.sample.objects()
    for i in (60, 61):
        assert len(objects[i][1]["links"]) == 2

    # A side function that was chosen on purpose is named as one.
    page.locator("[data-source]").nth(2).click()
    targets.first.click()
    dialog.locator(".choice").last.click()
    page.locator(".picked .primary").click()
    expect(dialog.locator(".parties .badge")).to_have_text("Nebenfunktion")
    badge = dialog.locator(".parties .badge").bounding_box()
    assert badge and badge["height"] < 30 and badge["width"] < 130, badge
    expect(dialog.locator(".parties")).to_contain_text("Fahrzeitmessung starten")
    page.unroute("**/api/links/candidates")


def same_warnings(page: Page, fixture: Fixture) -> None:
    """What is true of several channels is one warning that lists them on demand."""
    form(page, fixture)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    row = dict(
        address="1/0/9",
        group_address_id=None,
        name="Auf/Ab",
        reason="",
        request=None,
        range_id=None,
        dpt="1.001",
        added=[],
        removed=[],
        others=[],
        notes=[
            dict(
                severity="warning",
                text="DPT 1.008 ≠ 1.001",
                about=[f"Aktor · Kanal {x}" for x in "ABCD"],
            ),
            dict(severity="warning", text="DPT 5 ≠ 1.001", about=["Aktor · Kanal E"]),
        ],
    )
    page.route(
        "**/api/links/preview",
        lambda route: route.fulfill(
            json=dict(
                revision=fixture.sample.state["revision"],
                rows=[row],
                choices=[],
                unpaired=[],
                token="x",
                notes=[],
            )
        ),
        times=1,
    )
    propose(page)
    warnings = page.locator("dialog[open] .warning")
    expect(warnings).to_have_count(2)
    expect(warnings.first).to_contain_text("DPT 1.008 ≠ 1.001 · 4 Kanäle")
    expect(warnings.last).to_contain_text("Aktor · Kanal E · DPT 5 ≠ 1.001")
    expect(page.get_by_text("Aktor · Kanal C")).to_be_hidden()
    warnings.first.locator("summary").press("Enter")
    expect(page.get_by_text("Aktor · Kanal C")).to_be_visible()


def further_addresses(page: Page, fixture: Fixture) -> None:
    """ "+1" lists the addresses by function and leaves the tile alone."""
    workshop(page, fixture)
    dialog = page.locator("dialog[open]")
    objects = fixture.sample.objects()
    objects[60][1]["links"] += [
        fixture.sample.link(5, False),
        fixture.sample.link(6, True),
    ]
    page.locator('[data-tab="links"]').click()
    banks(page, 0, 6)
    target = page.locator(".end:has([data-target])").filter(has_text="Deckenlicht")
    more = target.locator(".more")
    expect(more).to_have_text("+2")
    expect(more).to_have_accessible_name(
        "2 weitere Gruppenadressen · Deckenlicht · Schaltaktor"
    )
    assert more.evaluate("e => !e.closest('[draggable=true]')")
    more.focus()
    more.press("Enter")
    # All addresses, each below the function that uses it.
    options = dialog.locator(".use .line")
    expect(dialog.locator("h2")).to_have_text("Deckenlicht")
    expect(options.filter(has_text="1/0/5")).to_have_count(1)
    expect(options.filter(has_text="1/0/6")).to_have_count(1)
    functions = dialog.locator(".use > b").all_inner_texts()
    assert "Schalten" in functions
    for way in dialog.locator(".uses").all():
        names = way.locator(".use > b").all_inner_texts()
        assert len(names) == len(set(names)), names
    page.keyboard.press("Escape")
    expect(target.locator(".port")).to_have_attribute("aria-pressed", "false")
    more.click()
    options.filter(has_text="1/0/6").click()
    expect(page.locator("h1")).to_contain_text(fixture.sample.data["groups"][6]["name"])


def preview_target_sends(page: Page, fixture: Fixture) -> None:
    """A receiving target that also sends must say so before applying the link."""
    workshop(page, fixture)
    target = fixture.sample.data["devices"][6]["points"][1]["objects"][0]
    target.update(can_send=True, flags="C-WT-")
    dialog = links_of(page)
    propose(page)
    expect(dialog.locator(".party").last).to_contain_text("Sendet")
    page.keyboard.press("Escape")


def preview_device_identity(page: Page, fixture: Fixture) -> None:
    """Equal device/channel names still identify each address, room and object."""
    workshop(page, fixture)
    for device, object_name in [(6, "Ausgang A"), (9, "Ausgang B")]:
        point = fixture.sample.data["devices"][device]["points"][0]
        point.update(device_name="Aktor", label="Licht")
        point["objects"][0].update(name=object_name, links=[])
    dialog = links_of(page, 4, 0)
    page.locator("[data-source]").filter(has_text="Wippe 3").click()
    for address in ["1.1.20", "1.1.21"]:
        page.get_by_role(
            "button", name=f"Licht · Aktor · {address}", exact=True
        ).click()
    page.locator(".picked .primary").click()
    target = dialog.locator(".party").last
    for address, room, object_name in [
        ("1.1.20", "Wohnzimmer", "Ausgang A"),
        ("1.1.21", "Küche", "Ausgang B"),
    ]:
        participant = target.locator("small").filter(has_text=address)
        expect(participant).to_have_count(1)
        for text in ["Aktor", "Licht", room, object_name]:
            expect(participant).to_contain_text(text)
    page.keyboard.press("Escape")


def partner_refresh(page: Page, fixture: Fixture) -> None:
    """A partner search expires with its board; a fresh search updates the new board."""
    for source in [True, False]:
        workshop(page, fixture)
        links_of(page)
        side, other = ("source", "target") if source else ("target", "source")
        page.locator(f"[data-{side}]").first.click()
        page.locator(".picked").get_by_label(
            "Ziel suchen" if source else "Quelle suchen", exact=True
        ).click()
        dialog = page.locator("dialog[open]")
        expect(dialog.locator(".option").first).to_be_visible()
        old = page.locator(".board").element_handle()
        fixture.sample.state["revision"] += 1
        fixture.send("changed")
        assert old
        old.wait_for_element_state("hidden")
        expect(dialog).to_have_count(0)
        page.locator(".picked").get_by_label(
            "Ziel suchen" if source else "Quelle suchen", exact=True
        ).click()
        dialog.locator("input").fill(
            "1.1.20 Deckenlicht" if source else "1.1.12 Wippe 1"
        )
        dialog.locator(".option").first.click()
        expect(dialog).to_have_count(0)
        expect(page.locator(f'[data-{other}][aria-pressed="true"]')).to_have_count(1)
        expect(page.locator(".picked .primary")).to_be_enabled()


def address_actions(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    workshop(page, fixture)
    page.locator(".deviceInfo, .face").first.click()
    page.get_by_label("Ganzen Pfad anzeigen").press("Enter")
    expect(page.locator(".crumb button").first).to_have_text("Wohnhaus")
    page.locator(".crumb button").last.press("Enter")
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    page.locator(".crumb button").last.press("Enter")
    expect(page.locator("h1")).to_have_text("Erdgeschoss")
    fixture.sample.data["groups"].update(
        {
            i: dict(
                id=i,
                address=f"1/0/{i}",
                name=f"Reserve {i}",
                dpt=None,
                range=["Licht", "Erdgeschoss"],
                links=0,
                uses=["Zentral"] if i == 12 else [],
            )
            for i in [12, 13, 14]
        }
    )
    page.locator('[data-tab="groups"]').click()
    only = page.get_by_role("button", name=re.compile("^Nicht verbunden"))
    only.press("Enter")
    query = page.locator(".addressSearch")
    query.fill("reserve")
    hits = page.locator(".folders .option")
    expect(hits).to_have_count(3)
    expect(hits.first).to_contain_text("Verwendet")
    expect(page.locator(".folder")).to_have_count(2)
    hits.first.press("Enter")
    expect(page.locator("h1")).to_have_text("Reserve 12")
    page.locator(".crumb button").last.click()
    expect(page.locator(".folder[aria-current=true]")).to_be_focused()
    page.get_by_label("Zurück", exact=True).click()
    page.get_by_label("Zurück", exact=True).click()
    expect(only).to_have_attribute("aria-pressed", "true")
    expect(query).to_have_value("reserve")
    fixture.sample.state["revision"] += 1
    with page.expect_response("**/api/group-addresses"):
        fixture.send("changed")
    expect(only).to_have_attribute("aria-pressed", "true")
    expect(query).to_have_value("reserve")
    hits.first.click(button="right")
    menu = page.get_by_role("menu")
    expect(menu).to_be_in_viewport()
    assert menu.evaluate(
        """e=>Math.abs(e.getBoundingClientRect().x-Number(e.dataset.x))<2 && Math.abs(e.getBoundingClientRect().y-Number(e.dataset.y))<2"""
    )
    page.get_by_role("menuitem", name="Löschen …").click()
    dialog = page.locator("dialog[open]")
    expect(dialog).to_contain_text("Zentral")
    page.keyboard.press("Escape")
    hits.last.press("Shift+F10")
    page.get_by_role("menuitem").press("Enter")
    expect(dialog).to_contain_text("Reserve 14")
    page.keyboard.press("Escape")
    hits.last.press("Delete")
    expect(dialog).to_contain_text("Reserve 14")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Auswählen", exact=True).click()
    page.get_by_role("button", name="Alle Treffer", exact=True).click()
    expect(page.locator(".folders :checked")).to_have_count(3)
    tick = page.locator(".folders :checked").first
    expect(tick).to_have_css("width", "20px")
    expect(tick).to_have_css("height", "20px")
    target = tick.locator("..")
    expect(target).to_have_css("width", "44px")
    expect(target).to_have_css("height", "44px")
    target.click(position={"x": 4, "y": 4})
    expect(page.locator(".folders :checked")).to_have_count(2)
    page.get_by_role("button", name="Alle Treffer", exact=True).click()
    page.mouse.move(0, 0)
    assert page.locator(".folders .sq").evaluate_all(
        "buttons=>buttons.length && buttons.every(b=>Number(getComputedStyle(b).opacity)>=0.5)"
    )
    screen(page, shots, theme, "address-selection")
    page.locator(".addressTools .removeSelected").click()
    expect(dialog).to_contain_text("3 Gruppenadressen")
    expect(dialog).to_contain_text("Reserve 13")
    screen(page, shots, theme, "address-removal")
    dialog.locator(".removeConfirm").press("Enter")
    expect(hits).to_have_count(0)
    expect(page.locator(".folders")).to_contain_text("Keine Treffer")
    query.fill("")
    only.click()
    hits.first.click()
    page.locator(".hero").get_by_label("Bearbeiten …").click()
    dialog.get_by_label("Name", exact=True).fill("Pending")
    dialog.get_by_label("Löschen …").click()
    expect(dialog).to_contain_text("Deckenlicht")
    page.keyboard.press("Escape")
    expect(dialog.get_by_label("Name", exact=True)).to_have_value("Pending")
    dialog.get_by_label("Schließen").click()
    page.locator(".hero [aria-haspopup]").click()
    page.get_by_role("menuitem").click()
    expect(dialog).to_contain_text("2 Verbindungen")
    expect(dialog).to_contain_text("Taster Eingang")
    fixture.sample.state["revision"] += 1
    fixture.sample.data["groups"][1]["name"] = "Revised"
    fixture.send("changed")
    expect(dialog).to_contain_text("Revised")
    expect(dialog.locator(".cancel")).to_be_focused()
    dialog.locator(".removeConfirm").press("Enter")
    expect(page.locator(".folder[aria-current=true]")).to_be_focused()
    expect(hits.first).to_contain_text("Stehlampe")
    page.locator(".folder").first.press("Shift+F10")
    expect(page.get_by_role("menuitem")).to_be_disabled()
    page.keyboard.press("Escape")
    hits.first.press("Delete")
    expect(dialog).to_contain_text("Stehlampe")
    dialog.locator(".removeConfirm").press("Enter")
    expect(hits.first).to_be_focused()
    expect(hits.first).to_contain_text("Leselicht")
    fixture.sample.data["ranges"] = [*RANGES, (99, "7", "Garage", None)]
    fixture.sample.state["revision"] += 1
    with page.expect_response("**/api/group-ranges"):
        fixture.send("changed")
    query.fill("Garage")
    empty = page.locator(".folder").filter(has_text="Garage")
    empty.locator("..").locator(".sq").click()
    page.get_by_role("menuitem").click()
    expect(dialog).to_contain_text("Garage")
    dialog.locator(".removeConfirm").press("Enter")
    expect(empty).to_have_count(0)


def address_panes(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.locator('[data-tab="groups"]').click()
    page.locator(".folders .option").first.click()
    expect(page.locator("h1")).to_have_text("Deckenlicht")
    split(page)
    expect(page.locator("h1")).to_have_text(["Deckenlicht", "Deckenlicht"])
    right = page.locator(".pane").last
    right.locator('[data-tab="groups"]').click()
    right.locator(".folders .option").first.press("Delete")
    expect(page.locator("dialog[open]")).to_contain_text("Deckenlicht")
    page.locator("dialog[open] .removeConfirm").press("Enter")
    expect(page.locator(".folders")).to_have_count(2)
    expect(right.locator(".folders .option").first).to_be_focused()
    right.get_by_label("Zurück", exact=True).click()
    expect(right.locator(".folder[aria-current=true]")).to_be_focused()
    expect(page.locator(".folders")).to_have_count(2)


def address_tree(page: Page, fixture: Fixture) -> None:
    """Main and middle groups fold, a search opens what it finds, thousands stay fast."""
    workshop(page, fixture)
    page.locator('[data-tab="groups"]').click()
    folders = page.locator(".folder")
    addresses = page.locator(".folders .option")
    expect(folders).to_have_text(
        [re.compile("^1 · Licht"), re.compile("^1/0 · Erd"), re.compile("^2/0 · Tech")]
    )
    expect(folders.first).to_contain_text("8 Adressen")
    folders.nth(1).press("Enter")
    expect(folders.nth(1)).to_have_attribute("aria-expanded", "false")
    expect(folders.nth(1)).to_be_focused()
    expect(addresses.first).to_contain_text("2/0/")
    query = page.get_by_label("Adresse, Name, DPT oder Gruppe")
    query.fill("steh 1.001")
    expect(addresses).to_have_count(1)
    expect(addresses).to_contain_text("1/0/2 · Stehlampe")
    # The name of a group finds everything in it.
    query.fill("erdgeschoss")
    expect(addresses.first).to_contain_text("1/0/1")
    query.fill("steh")
    addresses.click()
    expect(page.locator("h1")).to_have_text("Stehlampe")
    page.get_by_label("Zurück", exact=True).click()
    expect(query).to_have_value("steh")
    expect(addresses).to_have_count(1)
    query.fill("")
    expect(folders.nth(1)).to_have_attribute("aria-expanded", "false")
    expect(
        page.locator(".folders .pencil, .folders [aria-label=Umbenennen]")
    ).to_have_count(0)

    # Two levels, free groups without a number and addresses in no group at all.
    groups = fixture.sample.data["groups"]
    before = dict(groups)
    fixture.sample.data["ranges"] = [(7, "1", "Haus", None), (8, "", "Frei", None)]
    groups.clear()
    for i in range(1, 6001):
        groups[i] = dict(
            before[1],
            id=i,
            address=f"1/{i}" if i <= 3000 else str(i),
            name=f"Adresse {i}",
            range=["Haus"] if i <= 3000 else ["Frei"] if i < 6000 else [],
            range_id=7 if i <= 3000 else 8 if i < 6000 else None,
        )
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(folders).to_have_text(
        [re.compile("^1 · Haus.*3000"), re.compile("^Frei.*2999")]
    )
    expect(addresses).to_have_count(1)
    expect(addresses).to_contain_text("6000 · Adresse 6000")
    page.get_by_text("Alle aufklappen").click()
    assert addresses.count() < 40
    times = page.evaluate("""() => {
        const query = document.querySelector(".addressSearch")
        return ["a", "adresse 29", "2999", ""].map(text => {
            const start = performance.now()
            query.value = text
            query.dispatchEvent(new Event("input"))
            document.body.offsetHeight
            return Math.round(performance.now() - start)
        })
    }""")
    print("Search in 6000 addresses in ms", times)
    assert max(times) < 300, times
    filtered = page.evaluate("""() => {
        const start = performance.now()
        document.querySelector(".addressFilter").click()
        document.body.offsetHeight
        return Math.round(performance.now()-start)
    }""")
    print("Filter in 6000 addresses in ms", filtered)
    assert filtered < 300
    assert addresses.count() < 40
    page.get_by_role("button", name="Auswählen", exact=True).click()
    page.get_by_role("button", name="Alle Treffer", exact=True).click()
    page.locator(".removeSelected").click()
    expect(page.locator("dialog[open] .affected")).to_contain_text("Adresse 6000")
    page.keyboard.press("Escape")
    groups.clear()
    groups.update(before)
    del fixture.sample.data["ranges"]


def connection_symbol(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    workshop(page, fixture)
    living = fixture.sample.data["spaces"][0]["children"][0]["children"][0]
    next(n for n in living["children"] if n["id"] == 6)["device_class"] = "switch"
    fixture.sample.data["devices"][6]["card"]["device_class"] = "switch"
    page.reload()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    links_of(page)
    expect(
        page.locator("[data-target]").first.locator(".tile svg.device-switch")
    ).to_be_visible()
    screen(page, shots, theme, "connection-symbol")


def links_of(page: Page, left: int = 4, right: int = 6) -> Locator:
    """The connections of the workshop between two devices; the dialog over them."""
    page.locator('[data-tab="links"]').first.click()
    banks(page, left, right)
    return page.locator("dialog[open]")


def new_address(page: Page) -> Locator:
    """The preview of a free source on a new address."""
    dialog = links_of(page)
    page.locator("[data-source]").nth(2).click()
    page.locator(".partners").get_by_label("Mit Gruppenadresse verbinden …").click()
    dialog.get_by_text("Neue Gruppenadresse anlegen").click()
    expect(dialog.locator(".newAddress")).to_be_visible()
    return dialog


def write(control: Locator, text: str) -> None:
    """With the keys of a person: fill() sets a value even where typing does nothing."""
    page = control.page
    control.click()
    page.keyboard.press("Control+a")
    page.keyboard.press("Backspace")
    expect(control).to_have_value("")
    page.keyboard.type(text + "x")
    page.keyboard.press("Backspace")
    expect(control).to_have_value(text)


def beside(page: Page) -> None:
    page.mouse.click(5, 5)


def typing(page: Page, fixture: Fixture) -> None:
    """Every field takes real keys, and Tab and Escape do what they always do."""
    workshop(page, fixture)
    dialog = page.locator("dialog[open]")
    page.keyboard.press("Control+k")
    write(page.locator("#query"), "Taster")
    dialog.get_by_label("Schließen").click()
    expect(page.locator(".side").get_by_label("Neues Projekt")).to_have_count(0)
    page.locator(".logo").click()
    page.get_by_role("button", name="Neues Projekt", exact=True).click()
    write(dialog.locator("input"), "Haus")
    page.keyboard.press("Escape")
    page.get_by_label("Fortsetzen", exact=True).click()
    page.locator(".hero").get_by_label("Bearbeiten …").click()
    for control in dialog.locator("input[type=text],textarea").all():
        write(control, "Raum 1")
    page.keyboard.press("Escape")
    page.locator('[data-tab="groups"]').click()
    write(page.locator(".addressSearch"), "licht")

    links_of(page)
    page.locator("[data-source]").nth(2).click()
    page.locator(".partners").get_by_label("Mit Gruppenadresse verbinden …").click()
    write(dialog.locator("input[type=search]"), "sofa")
    dialog.get_by_text("Neue Gruppenadresse anlegen").click()
    address = dialog.get_by_label("Gruppenadresse", exact=True)
    name = dialog.get_by_label("Name", exact=True)
    write(address, "1/2/3")
    page.keyboard.press("Tab")
    expect(name).to_be_focused()
    write(name, "Licht Flur")
    expect(dialog.get_by_label("Vorschau aktualisieren")).to_be_visible()
    page.keyboard.press("Enter")
    expect(dialog.get_by_label("Übernehmen")).to_be_visible()
    expect(address).to_have_value("1/2/3")
    expect(name).to_have_value("Licht Flur")
    name.click()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)

    clear(page)
    propose(page)
    dialog.get_by_text("Ändern").click()
    dialog.locator("select").first.select_option("new")
    write(dialog.get_by_label("Gruppenadresse", exact=True), "1/2/4")
    write(dialog.get_by_label("Name", exact=True), "Diele")
    page.keyboard.press("Escape")
    page.locator(".tab").nth(3).click()
    page.locator(".work .option").first.click()
    page.get_by_label("Objekt hinzufügen …").click()
    write(dialog.locator("input[type=search]"), "wippe 4")
    dialog.get_by_label("Schließen").click()


def vanished(page: Page, fixture: Fixture) -> None:
    """What was picked may be gone, by an edit in the other pane, an undo or somebody else."""
    workshop(page, fixture)
    open_device(page, "Taster Eingang")
    links_of(page)
    split(page)
    page.locator(".pane").nth(1).locator('[data-tab="parameters"]').click()
    left = page.locator(".pane").first
    fields = page.locator(".pane").nth(1).locator(".param input")
    expect(fields.first).to_be_visible()
    device = {i: fixture.sample.data["devices"][i] for i in (4, 6)}
    texts = iter(("11", "12", "13", "14"))

    def saves() -> None:
        value = next(texts)
        fields.first.fill(value)
        fields.first.press("Enter")
        expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
        assert value in fixture.sample.data["values"].values()

    left.locator("[data-target]").nth(1).click()
    expect(left.locator(".picked")).to_contain_text("1 Ziel")
    point = next(
        p
        for p in device[6]["points"]
        if p["label"] in left.locator("[data-target][aria-pressed=true]").inner_text()
    )
    device[6]["points"].remove(point)
    saves()
    expect(left.locator(".picked")).to_be_hidden()
    expect(left.locator("[data-target]")).to_have_count(3)
    saves()

    left.locator("[data-source]").first.click()
    left.locator("[data-target]").first.click()
    expect(left.locator(".picked .primary")).to_have_text("Vorschau · 1 Ziel")
    device[4]["points"].pop(0)
    saves()
    expect(left.locator(".picked")).to_contain_text("Wähle die Quelle.")
    left.locator("[data-source]").first.click()
    expect(left.locator(".picked .primary")).to_be_enabled()

    # Nothing is left of the device chosen above the diagram.
    device[6]["points"].clear()
    saves()
    expect(left.get_by_role("button", name="Ziele", exact=True)).to_have_attribute(
        "value", "0"
    )
    expect(left.locator(".picked")).to_contain_text("0 Ziele")


def view_fails(page: Page, fixture: Fixture) -> None:
    """An error of one view stays in its pane."""
    workshop(page, fixture)
    open_device(page, "Taster Eingang")
    links_of(page)
    split(page)
    page.locator(".pane").nth(1).locator('[data-tab="parameters"]').click()
    fields = page.locator(".pane").nth(1).locator(".param input")
    expect(fields.first).to_be_visible()
    page.route("**/api/points", lambda route: route.fulfill(json=[{"id": "1:1"}]))
    for value in ("21", "22"):
        fields.first.fill(value)
        fields.first.press("Enter")
        expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
        assert value in fixture.sample.data["values"].values()
        expect(page.locator(".pane").first).to_contain_text(
            "Diese Ansicht kann gerade nicht angezeigt werden."
        )
    page.unroute("**/api/points")
    page.locator(".pane").first.get_by_label("Erneut laden").click()
    expect(page.locator(".pane").first.locator("[data-source]").first).to_be_visible()


def menu_above_panel(page: Page, fixture: Fixture) -> None:
    page.set_viewport_size({"width": 390, "height": 780})
    workshop(page, fixture)
    links_of(page)
    expect(page.locator(".partners")).to_be_visible()
    page.get_by_label("Gebäude", exact=True).last.click()
    undo = page.locator(".side .undo")
    expect(undo).to_be_visible()
    # What is painted there, also where nothing can be clicked.
    assert undo.evaluate("""e => {
        document.querySelector(".desktop").inert = false
        const {x, y, width, height} = e.getBoundingClientRect()
        const at = [[x + width / 2, y + height / 2], [innerWidth - 5, y + height / 2]]
        const [button, dimmed] = at.map(([x, y]) => document.elementFromPoint(x, y))
        document.querySelector(".desktop").inert = true
        return e.contains(button) && dimmed.matches(".scrim")
    }""")
    page.set_viewport_size({"width": 1600, "height": 1000})


def full_range(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    fixture.sample.data["full"] = [2]
    dialog = new_address(page)
    name = dialog.get_by_label("Name", exact=True)
    write(name, "Licht Flur")
    bereich = dialog.get_by_label("Bereich", exact=True)
    first = bereich.input_value()
    bereich.select_option("2")
    expect(dialog).to_contain_text("Dieser Gruppenbereich ist voll.")
    expect(dialog.locator("h2")).to_have_text("Vorschau")
    expect(bereich).to_have_value("2")
    expect(name).to_have_value("Licht Flur")
    expect(dialog.locator("h3")).to_have_text("Neue Gruppenadresse")
    expect(dialog.get_by_label("Übernehmen")).to_have_count(0)
    bereich.select_option(first)
    expect(dialog.get_by_label("Übernehmen")).to_be_visible()
    expect(name).to_have_value("Licht Flur")
    # In a main group, but in none of its middle groups.
    write(dialog.get_by_label("Gruppenadresse", exact=True), "1/7/1")
    page.keyboard.press("Enter")
    expect(dialog.get_by_label("Übernehmen")).to_be_visible()
    expect(dialog.get_by_label("Gruppenadresse", exact=True)).to_have_value("1/7/1")
    expect(bereich.locator("option:checked")).to_have_text("Ohne Bereich")


def two_pairs(page: Page) -> Locator:
    dialog = links_of(page)
    clear(page)
    for i in (2, 3):
        page.locator("[data-source]").nth(i).click()
    for i in (0, 1):
        page.locator("[data-target]").nth(i).click()
    page.get_by_role("button", name="Paarweise", exact=True).click()
    page.locator(".picked .primary").click()
    dialog.get_by_text("Ändern").click()
    expect(dialog.locator("h2")).to_have_text("Gruppenadressen")
    return dialog


def entered_stays(page: Page, fixture: Fixture) -> None:
    """What was typed for an address survives every way on and back."""
    workshop(page, fixture)
    fixture.sample.objects()[63][1]["links"].clear()
    dialog = new_address(page)
    name = dialog.get_by_label("Name", exact=True)
    address = dialog.get_by_label("Gruppenadresse", exact=True)
    write(address, "1/2/3")
    write(name, "Licht Flur")
    # Back to the addresses of one object: its new one is still the typed one.
    dialog.get_by_text("Ändern").click()
    dialog.get_by_text("Neue Gruppenadresse anlegen").click()
    expect(address).to_have_value("1/2/3")
    expect(name).to_have_value("Licht Flur")
    # It isn't applied yet, so a click beside the dialog doesn't take it away.
    beside(page)
    expect(dialog.locator(".message")).to_contain_text("nicht gespeichert")
    write(address, "99/9/999")
    page.keyboard.press("Enter")
    expect(dialog).to_contain_text("ist keine Gruppenadresse")
    beside(page)
    expect(address).to_have_value("99/9/999")
    dialog.get_by_label("Schließen").click()
    expect(dialog).to_have_count(0)

    clear(page)
    page.locator("[data-source]").nth(2).click()
    page.locator("[data-target]").nth(3).click()
    page.locator(".picked .primary").click()
    dialog.get_by_text("Ändern").click()
    dialog.locator("select").first.select_option("new")
    write(address, "1/2/5")
    dialog.locator(".primary").click()
    expect(dialog.get_by_label("Übernehmen")).to_be_visible()
    expect(address).to_have_value("1/2/5")
    write(name, "Diele")
    dialog.get_by_text("Ändern").click()
    expect(dialog.locator("select").first).to_have_value("new")
    expect(address).to_have_value("1/2/5")
    expect(name).to_have_value("Diele")
    # Looking at another way to choose the address forgets nothing either.
    dialog.locator("select").first.select_option("existing")
    dialog.locator("select").first.select_option("new")
    expect(address).to_have_value("1/2/5")
    expect(name).to_have_value("Diele")
    page.keyboard.press("Escape")

    # A name alone, for the suggested address.
    clear(page)
    page.locator("[data-source]").nth(3).click()
    page.locator("[data-target]").filter(has_text="Wandleuchte").click()
    page.locator(".picked .primary").click()
    write(name, "Nur ein Name")
    dialog.get_by_text("Ändern").click()
    expect(dialog.locator("select").first).to_have_value("suggest")
    expect(name).to_have_value("Nur ein Name")
    dialog.locator(".primary").click()
    expect(dialog.get_by_label("Übernehmen")).to_be_visible()
    expect(name).to_have_value("Nur ein Name")
    page.keyboard.press("Escape")


def search_leads_back(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = two_pairs(page)
    kinds = dialog.get_by_label("Adressvergabe", exact=True)
    kinds.first.select_option("new")
    address = dialog.locator("input").first
    write(address, "0/0/200")
    write(dialog.locator("input").last, "Flur")
    kinds.last.select_option("existing")
    for leave in (
        lambda: beside(page),
        lambda: page.keyboard.press("Escape"),
        lambda: dialog.get_by_label("Schließen").click(),
    ):
        dialog.get_by_text("Adresse suchen …").click()
        expect(dialog.locator(".candidate").first).to_be_visible()
        page.keyboard.press("Control+k")
        expect(dialog.locator(".candidate").first).to_be_visible()
        leave()
        expect(kinds.last).to_have_value("existing")
        expect(address).to_have_value("0/0/200")
        expect(dialog.locator("input").last).to_have_value("Flur")
    beside(page)
    expect(address).to_have_value("0/0/200")
    # Closed on purpose and opened again, an unfinished choice is asked for once more.
    dialog.get_by_label("Schließen").click()
    expect(dialog).to_have_count(0)


def linked_only(page: Page, fixture: Fixture) -> None:
    """An output that no longer sends on an address doesn't receive there either."""
    workshop(page, fixture)
    (point, output), _ = [fixture.sample.objects()[i] for i in (40, 60)]
    assert not output["can_receive"]
    output["links"][0]["sending"] = False
    output["links"].append(fixture.sample.link(5, True))
    people = fixture.sample.participants
    fixture.sample.participants = lambda: {  # type: ignore[method-assign]
        i: dict(p, sends=p["sends"] and i != 40) for i, p in people().items()
    }
    try:
        dialog = links_of(page, 0, 0)
        text = "Verbunden, sendet hier nicht"
        tile = page.locator(".end:has([data-source])").filter(has_text=point["label"])
        tile = tile.filter(has_text=point["device_name"]).first
        tile.locator(".port").click()
        first = page.locator(".partners section").filter(has_text="1/0/1")
        expect(first).to_contain_text(text)
        page.locator(".partners").get_by_label("Mit Gruppenadresse verbinden …").click()
        dialog.locator("input").fill("1/0/3")
        dialog.locator(".candidate:enabled").first.click()
        expect(dialog.locator(".parties")).to_be_visible()
        page.keyboard.press("Escape")
        page.locator('[data-tab="groups"]').click()
        page.locator(".work .option").first.click()
        row = page.locator(".work .option").filter(has_text=point["label"]).first
        expect(row).to_contain_text(text)
        expect(row).not_to_contain_text("Empfängt")
    finally:
        del fixture.sample.participants


def named_source(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    links_of(page)
    bar = page.locator(".picked")
    page.locator("[data-source]").nth(2).click()
    expect(bar).to_contain_text("Wippe 3 · Schalten → 0 Ziele")
    for i in range(2):
        page.locator("[data-target]").nth(i).click()
    expect(bar).to_contain_text("Wippe 3 · Schalten → 2 Ziele")
    page.locator("[data-source]").nth(3).click()
    expect(bar).to_contain_text("2 Quellen → 2 Ziele")


def slow_preview(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    dialog = page.locator("dialog[open]")

    def choose() -> None:
        propose(page)

    page.evaluate("""() => {
        const original=window.fetch
        window.fetch=async (path,options)=>{
            if (path.endsWith("links/preview")) await new Promise(resolve=>setTimeout(resolve,900))
            return original(path,options)
        }
    }""")
    choose()
    expect(page.locator(".message")).to_have_text(
        "Vorschau wird erstellt …", timeout=700
    )
    expect(dialog).to_be_visible()
    expect(page.locator(".message")).not_to_contain_text("Vorschau wird erstellt")


def preview_warnings(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    dialog = page.locator("dialog[open]")

    def choose() -> None:
        propose(page)

    page.route(
        "**/api/links/preview",
        lambda route: route.fulfill(
            json={
                "revision": fixture.sample.state["revision"],
                "rows": [],
                "unpaired": [],
                "token": None,
                "notes": [
                    {"severity": "warning", "text": "Bitte prüfen"},
                    {"severity": "info", "text": "Hinweistext"},
                ],
            }
        ),
        times=1,
    )
    choose()
    expect(
        dialog.get_by_text("Bitte prüfen", exact=False).locator("svg")
    ).to_be_visible()
    expect(dialog.get_by_text("Hinweistext", exact=False).locator("svg")).to_have_count(
        0
    )


def skip_field(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.locator(".param select").select_option("2")
    page.locator("dialog .primary").click()
    page.get_by_role("checkbox", name="Sperre").click()
    fields = page.locator('.param input[type="number"]')
    expect(fields).to_have_count(3)
    fields.first.fill("31")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    page.keyboard.type("7")
    page.keyboard.press("Tab")
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert fixture.sample.data["values"]["4:0A"] == "31"
    assert fixture.sample.data["values"]["4:0B"] == "7"
    assert "4:0D" not in fixture.sample.data["values"]


def unavailable_after_save(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    # Shorten retry backoff only. The server stays unavailable until we click Retry.
    page.evaluate("""() => {
        const original=window.fetch, schedule=window.setTimeout
        window.setTimeout=(fn,ms,...args)=>schedule(fn,ms>=80 && ms<=500?0:ms,...args)
        window.loading=true
        window.fetch=async (path,options)=>{
            if (path.includes("/parameters?") && window.loading) return new Response(JSON.stringify({error:{code:"refused",text:"Parameter werden geladen."}}),{status:422,headers:{"Content-Type":"application/json"}})
            return original(path,options)
        }
    }""")
    fields = page.locator(".param input")
    fields.first.fill("1")
    page.keyboard.press("Enter")
    retry = page.get_by_role("button", name="Erneut laden")
    expect(retry).to_be_visible(timeout=2200)
    expect(fields.first).to_be_focused()
    fields.first.fill("6")
    page.keyboard.press("Enter")
    expect(page.locator(".draft:visible")).to_contain_text("Erneut laden")
    assert fixture.sample.data["values"] == {"4:0A": "1"}
    page.evaluate("window.loading=false")
    retry.click()
    expect(fields.last).to_have_value("0")
    expect(fields.first).to_have_value("6")
    fields.first.press("Escape")


def split_while_saving(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.evaluate("""() => {
        const original=window.fetch
        window.reads=0
        window.fetch=async (path,options)=>{
            if (path==="api/state" && !window.reads++){
                document.body.dataset.reading="true"
                await new Promise(resolve=>setTimeout(resolve,300))
            }
            return original(path,options)
        }
    }""")
    page.locator(".param input").last.fill("41")
    page.keyboard.press("Enter")
    expect(page.locator("body")).to_have_attribute("data-reading", "true")
    split(page)
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    fixture.send("disconnect")
    expect(page.locator(".message")).to_have_text("Verbindung unterbrochen")
    page.wait_for_timeout(1950)
    expect(page.locator(".message")).to_have_text("Verbindung wiederhergestellt")


def selected_foreign(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    fields = page.locator(".param input")
    fields.first.press("Tab")
    field = fields.last
    fixture.sample.data["values"]["4:0B"] = "31"
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator(".message")).to_contain_text("geändert")
    expect(field).to_have_value("85")
    expect(page.locator(".param").last).to_contain_text("31")
    page.keyboard.type("5")
    expect(field).to_have_value("5")
    page.keyboard.press("Tab")
    expect(page.locator("dialog[open]")).to_have_count(0)
    page.locator(".pending .outline").click()
    expect(page.locator("dialog[open]")).to_contain_text("31")
    assert fixture.sample.data["values"]["4:0B"] == "31"
    page.keyboard.press("Escape")
    field.press("Escape")


def loading_device(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    fields = page.locator(".param input")
    page.evaluate("""() => {
        const original=window.fetch
        window.requests=0
        window.fetch=async (path,options)=>{
            if(path==="api/devices/4" && ++requests<=2){
                const result=await (await original(path,options)).json()
                result.card.loaded=false
                result.card.problem=requests===1?"Produktdaten werden geladen…":"Loading product data…"
                result.pages=[]
                return Response.json(result)
            }
            return original(path,options)
        }
    }""")
    fields.first.fill("6")
    page.keyboard.press("Tab")
    field = fields.last.element_handle()
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    assert field and field.evaluate("e=>document.activeElement===e")
    assert page.evaluate("requests") >= 3
    page.keyboard.type("7")
    page.keyboard.press("Enter")
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert fixture.sample.data["values"] == {"4:0A": "6", "4:0B": "7"}


def focused_choice(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    control = page.locator(".param select")
    control.focus()
    element = control.element_handle()
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator(".message")).to_contain_text("geändert")
    assert element and element.evaluate("e=>e===document.activeElement")


def position_after_change(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    fields = page.locator(".param input")
    fields.first.fill("1")
    page.keyboard.press("Tab")
    expect(fields.last).to_have_value("0")
    expect(fields.last).to_be_focused()
    expect(page.locator(".unsaved")).to_have_count(0)
    page.keyboard.type("24")
    page.keyboard.press("Enter")
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert fixture.sample.data["values"] == {"4:0A": "1", "4:0C": "24"}


def leave_after_enter(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.evaluate("""() => {
        const original=window.fetch
        window.fetch=async (path,options)=>{
            if (path.endsWith("/parameters") && options.body)
                await new Promise(resolve=>setTimeout(resolve,350))
            return original(path,options)
        }
    }""")
    delay = page.locator(".param input").last
    delay.fill("48")
    delay.press("Enter")
    page.locator(".tab").first.click()
    expect(page.locator("dialog[open]")).to_have_count(0)
    expect(page.locator(".deviceInfo, .face").first).to_be_visible()
    assert fixture.sample.data["values"]["4:0B"] == "48"


def reload_failure(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.route("**/api/state", lambda route: route.abort(), times=1)
    page.goto(fixture.url)
    expect(page.locator(".message")).to_have_text(
        re.compile("Connection lost|Verbindung unterbrochen")
    )
    expect(page.locator(".files .option").first).to_be_visible(timeout=5000)
    page.locator(".files .option").first.click()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    page.route("**/api/state", lambda route: route.fulfill(status=503), times=1)
    fixture.sample.state["busy"] = "Daten einlesen"
    fixture.send("busy")
    expect(page.locator(".message")).to_have_text("Verbindung unterbrochen")
    expect(page.locator(".side")).to_contain_text("Daten einlesen", timeout=3500)
    page.route("**/api/state", lambda route: route.fulfill(status=502), times=1)
    fixture.sample.state.update(project=None, file=None, busy=None)
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator(".message")).to_have_text("Verbindung unterbrochen")
    expect(page.locator(".files .option").first).to_be_visible(timeout=5000)


def require_password(page: Page) -> None:
    page.route(
        "**/api/project/open",
        lambda r: r.fulfill(
            status=422,
            json={"error": {"code": "password_required", "text": "Passwort"}},
        ),
        times=1,
    )


def switch_file(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.goto(fixture.url)
    secret = page.locator("input[type=password]")
    require_password(page)
    page.locator(".files .option").first.click()
    expect(secret).to_be_focused()
    secret.fill("first file only")
    page.get_by_text(TRIAL).click()
    expect(secret).to_have_count(0)
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    assert fixture.sample.last_open == {"name": TRIAL, "copy": False}


def server_error(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.goto(fixture.url)
    for reason in ("Archiv nicht lesbar", "Fehler beim Öffnen"):
        page.route(
            "**/api/project/open",
            lambda route, *, text=reason: (
                route.fulfill(
                    status=500, json={"error": {"code": "internal", "text": text}}
                )
                if text.startswith("Archiv")
                else route.fulfill(status=500, content_type="text/plain", body=text)
            ),
            times=1,
        )
        page.locator(".files .option").first.click()
        expect(
            page.locator(
                "form [role=alert]" if reason.startswith("Fehler") else ".message"
            )
        ).to_have_text(reason)


def phone_check(page: Page, fixture: Fixture) -> None:
    page.set_viewport_size({"width": 400, "height": 850})
    workshop(page, fixture)
    problem = "Die Gruppenadresse ist mit mehreren Sendern verbunden."
    page.route(
        "**/api/check",
        lambda route: route.fulfill(
            json=[
                {
                    "severity": "warning",
                    "device_id": 4,
                    "text": "Wandtaster mit langem Namen im Wohnzimmer: " + problem,
                },
                {
                    "severity": "error",
                    "device_id": 4,
                    "text": "Wandtaster: " + problem * 6,
                },
            ]
        ),
        times=1,
    )
    page.get_by_role("button", name="Projekt prüfen").last.click()
    label = page.locator(".work .option b").last
    expect(label).to_have_text(problem)
    assert label.evaluate(
        "e=>e.scrollWidth<=e.clientWidth && e.scrollHeight<=e.clientHeight"
    )
    page.locator(".work .option").first.click()
    expect(page.locator("dialog")).to_contain_text(problem * 6)
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 1600, "height": 1000})


def open_refusal(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.goto(fixture.url)
    submit = page.locator(".files .option").first
    reason = page.locator("form [role=alert]")
    page.route(
        "**/api/project/open",
        lambda route: route.fulfill(
            status=422, json={"error": {"code": "refused", "text": MARKUP}}
        ),
        times=1,
    )
    submit.click()
    expect(reason).to_have_text(MARKUP)
    expect(page.locator("form img")).to_have_count(0)
    page.get_by_text(TRIAL).click()
    expect(reason).to_be_hidden()


def initial_language(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="en")
    page.add_init_script("""(() => {
        const original=window.fetch
        window.fetch=async (...args)=>{
            if (args[0]==="api/state") window.initial ??=document.querySelector("#app").textContent
            return original(...args)
        }
    })()""")
    page.goto(fixture.url)
    expect(page.locator(".files .option").first).to_be_visible()
    assert page.evaluate("window.initial") == "…", repr(page.evaluate("window.initial"))


def room_copy(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.goto(fixture.url)
    expect(page.locator(".files")).to_contain_text("Probekopie")
    page.locator(".files .sq").first.click()
    page.get_by_role("menuitem", name="Als Kopie öffnen").click()
    expect(page.locator(".project")).to_contain_text("Probekopie")
    expect(page.locator(".side .saveNote")).to_contain_text(
        "Original bleibt unverändert"
    )
    expect(page.locator(".work")).to_contain_text("Steuerung")


def narrow_views(page: Page, fixture: Fixture) -> None:
    """Long names keep clear of the picture, text stays legible, a phone shows targets."""
    workshop(page, fixture)
    size = page.viewport_size
    assert size
    living = fixture.sample.data["spaces"][0]["children"][0]["children"][0]
    name = "Glastaster II Smart mit Temperatursensor"
    living["children"][0]["name"] = name
    fixture.sample.data["devices"][living["children"][0]["id"]]["card"]["name"] = name
    page.reload()
    node(page, name).click()
    art = page.locator(".hero .art")
    expect(art).to_be_visible()
    split(page)
    expect(page.locator(".hero.long .art").first).to_be_hidden()
    page.set_viewport_size({"width": 400, "height": 850})
    page.locator('[data-tab="links"]:visible').first.click()
    page.locator("[data-source]:visible").first.click()
    wait_until(
        page,
        """()=>[...document.querySelectorAll(".port.target:not(.ison)")].some(e=>{
          const box=e.getBoundingClientRect(), dock=e.closest(".pane").querySelector(".dock").getBoundingClientRect()
          return box.height && box.bottom<=dock.top && box.top>=0
        })""",
    )
    assert page.evaluate(
        """()=>[...document.querySelectorAll(".work *")].every(e=>!e.offsetWidth ||
          ![...e.childNodes].some(n=>n.nodeType===3&&n.data.trim()) ||
          parseFloat(getComputedStyle(e).fontSize)>=12)"""
    )
    page.set_viewport_size(size)


def port_height(page: Page, fixture: Fixture) -> None:
    page.set_viewport_size({"width": 1500, "height": 950})
    workshop(page, fixture)
    fixture.sample.data["devices"][4]["points"][0]["label"] = (
        "Drei lange Zeilen für die Beleuchtung im Eingangsbereich und im Treppenhaus"
    )
    page.locator('[data-tab="links"]').click()
    banks(page, 4, 6)
    split(page)
    for width in (1500, 400):
        page.set_viewport_size({"width": width, "height": 950})
        port = page.locator("[data-source]:visible").first
        expect(port).to_contain_text("Drei lange")
        # On resize, the pane and its virtual rows update in separate frames.
        wait_until(
            page,
            """()=>{
            const e=[...document.querySelectorAll("[data-source]")].find(node=>node.offsetWidth)
            if (!e || !e.textContent.includes("Drei lange")) return false
            const label=e.querySelector("b"), card=e.getBoundingClientRect()
            const text=e.querySelector(".grow").getBoundingClientRect()
            return text.top>=card.top && text.bottom<=card.bottom &&
                card.height<=e.closest(".line").clientHeight &&
                label.clientHeight>=2.9*parseFloat(getComputedStyle(label).lineHeight)
        }""",
        )
    page.set_viewport_size({"width": 1600, "height": 1000})


def initial_server_error(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.route(
        "**/api/state",
        lambda route: route.fulfill(
            status=500, json={"error": {"code": "refused", "text": "State unavailable"}}
        ),
        times=1,
    )
    page.goto(fixture.url)
    expect(page.locator("#app")).to_contain_text("State unavailable")
    page.locator("#app button").click()
    expect(page.locator(".files .option").first).to_be_visible()


def choice_refresh(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    values = fixture.sample.data["values"]
    values["4:1"] = "5"

    def options(ids: list[int]) -> None:
        fixture.sample.data["choices"] = {
            "4:1": [
                {"value": str(n), "label": f"Stufe {n} der Helligkeit"} for n in ids
            ]
        }

    options([4, 5, 6])
    page.locator('.pages [data-page="1"]').click()
    field = page.locator('[data-ref-id="4:1"]')
    field.focus()
    for own in (False, True):
        if own:
            field.press("ArrowUp")
            field.press("Enter")
            expect(page.locator(".draft:visible")).to_have_count(0)
            assert values["4:1"] == "4"
        selected = values["4:1"]
        for ids in ([4, 5, 6, 32], [4, 5, 32], [32, 4, 5], [6, 32], [4, 5, 6]):
            options(ids)
            fixture.sample.state["revision"] += 1
            fixture.send("changed")
            expect(field.locator("option:enabled")).to_have_text(
                [f"Stufe {n} der Helligkeit" for n in ids]
            )
            expect(field).to_be_focused()
            expect(field).to_have_value(selected)
            expect(field.locator("option:checked")).to_have_text(
                f"Stufe {selected} der Helligkeit"
            )
            assert values["4:1"] == selected


def choice_conflict(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.locator('.pages [data-page="1"]').click()
    field = page.locator('[data-ref-id="4:1"]')
    field.focus()
    values = fixture.sample.data["values"]
    values["4:1"] = "1"
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator(".project-value:visible")).to_contain_text(
        "Im Projekt · Einschalten"
    )
    field.select_option("2")
    expect(page.locator(".draft:visible")).to_contain_text("Im Projekt · Einschalten")
    expect(page.locator("dialog[open]")).to_have_count(0)
    assert values["4:1"] == "1"
    # The draft must survive even if the option is withdrawn after tabbing away.
    field.press("Tab")
    fixture.sample.data["choices"] = {"4:1": [{"value": "1", "label": "Einschalten"}]}
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(field.locator("option:checked:disabled")).to_have_text("Ausschalten")
    expect(page.locator(".draft:visible")).to_contain_text("Im Projekt · Einschalten")
    del fixture.sample.data["choices"]
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(field.locator("option:checked:enabled")).to_have_text("Ausschalten")
    page.locator(".pending .outline").click()
    dialog = page.locator("dialog[open]")
    expect(dialog).to_contain_text("Im Projekt · Einschalten")
    expect(dialog).to_contain_text("Entwurf · Ausschalten")
    dialog.locator(".primary").click()
    expect(page.get_by_role("checkbox")).to_be_visible()
    assert values["4:1"] == "2"


def conflict_sequence(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    values = fixture.sample.data["values"]
    values.update({"4:1": "2", "4:1X": "1"})
    page.locator('.pages [data-page="1"]').click()
    fields = page.locator('.param input[type="number"]')
    expect(fields).to_have_count(3)
    fields.first.press("Control+a")
    values["4:1A"] = "42"
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator(".project-value:visible")).to_contain_text("42")
    for value in ("11", "21", "31"):
        page.keyboard.type(value)
        page.keyboard.press("Tab")
    expect(page.locator("dialog[open]")).to_have_count(0)
    expect(page.locator("[aria-busy=true]")).to_have_count(0)
    expect(fields.first).to_have_value("11")
    expect(page.locator(".draft:visible")).to_contain_text("42")
    assert [values["4:1" + key] for key in "ADB"] == ["42", "21", "31"]
    page.locator(".pending .outline").click()
    expect(page.locator("dialog[open]")).to_contain_text("11")
    page.locator("dialog .primary").click()
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert values["4:1A"] == "11"


def checkbox_conflict(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    values = fixture.sample.data["values"]
    values["4:1"] = "2"
    page.locator('.pages [data-page="1"]').click()
    check = page.get_by_role("checkbox", name="Sperre")
    check.focus()
    values["4:1X"] = "1"
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator('[data-ref-id="4:1D"]')).to_be_visible()
    expect(check).not_to_be_checked()
    expect(page.locator(".project-value:visible")).to_contain_text("Aktiviert")
    previous = fixture.sample.state["revision"]
    check.press("Space")
    expect(check).to_be_checked()
    expect(
        page.locator(".project-value:visible,.draft:visible,dialog[open]")
    ).to_have_count(0)
    assert fixture.sample.state["revision"] == previous


def refresh(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    field = page.locator(".param input").last
    field.fill("7")
    element = field.element_handle()
    with page.expect_response("**/api/tree"):
        fixture.send("changed")
    page.wait_for_timeout(200)
    assert not fixture.sample.data["values"], fixture.sample.data["values"]
    assert element and element.evaluate("e=>e===document.activeElement")
    expect(page.locator(".param").last).to_contain_text("Nicht gespeichert")
    field.press("5")
    field.press("Enter")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    assert fixture.sample.data["values"] == {"4:0B": "75"}


def duplicate(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    split(page)
    fields = page.locator(".param input")
    expect(fields).to_have_count(4)
    fields.last.fill("1")
    fixture.sample.state["revision"] += 7
    fixture.send("changed")
    page.wait_for_timeout(500)
    expect(fields.last).to_be_focused()
    expect(fields.nth(2)).to_have_value("85")
    expect(fields.first).to_have_value("85")
    expect(page.locator(".param").last).to_contain_text("Nicht gespeichert")
    fields.last.press("2")
    fields.last.press("Tab")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    assert fixture.sample.data["values"] == {"4:0B": "12"}


def losses(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    delay = page.locator(".param input").last
    delay.fill("99")
    delay.press("Enter")
    expect(page.locator("dialog li")).to_have_count(2)
    page.keyboard.press("Escape")
    expect(delay).to_have_value("85")
    field = page.locator(".param select")
    for action in ["Escape", "Schließen", "Abbrechen"]:
        field.select_option("1")
        dialog = page.locator("dialog[open]")
        expect(dialog).to_contain_text("Stehlampe")
        if action == "Escape":
            page.keyboard.press("Escape")
        else:
            dialog.get_by_label(action).click()
        expect(field).to_have_value("0")
        expect(page.locator(".message")).to_have_text("")
    field.select_option("1")
    expect(dialog.locator("li")).to_have_count(2)
    fixture.sample.state["revision"] += 3
    with page.expect_response("**/api/devices/4/parameters?*"):
        fixture.send("changed")
    expect(dialog).not_to_be_visible()
    expect(page.locator(".message")).to_contain_text("geändert")
    expect(field).to_have_value("0")
    assert not fixture.sample.data["values"]
    delay.fill("99")
    delay.press("Enter")
    dialog.locator(".primary").click()
    expect(delay).to_have_value("99")


def foreign(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.get_by_label("Bearbeiten …").click()
    page.locator("dialog input").fill("Neuer Raum")
    fixture.sample.state["revision"] += 4
    fixture.send("changed")
    page.wait_for_timeout(450)
    expect(page.locator("dialog input")).to_have_value("Neuer Raum")
    page.locator("dialog .primary").click()
    expect(page.locator("h1")).to_have_text("Neuer Raum")


def conflict(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.get_by_label("Bearbeiten …").click()
    dialog = page.locator("dialog")
    dialog.locator("input").fill("Neuer Raum")
    room = fixture.sample.data["spaces"][0]["children"][0]["children"][0]
    room["name"] = "Wohnbereich"
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(dialog).to_contain_text("Wohnbereich")
    expect(dialog.locator("input").first).to_have_value("Neuer Raum")
    dialog.locator("input").first.press("Enter")
    assert room["name"] == "Wohnbereich"
    dialog.get_by_role("checkbox").check()
    dialog.locator(".primary").click()
    expect(page.locator("h1")).to_have_text("Neuer Raum")


def rapid(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.evaluate("""() => {
        const original=window.fetch
        window.fetch=async (path,options)=>{
            if (path==="api/devices/5" && !window.slow) {
                window.slow=true
                await new Promise(resolve=>setTimeout(resolve,700))
            }
            return original(path,options)
        }
    }""")
    page.locator(".deviceInfo, .face").nth(2).click()
    page.locator(".tab").nth(1).click()
    expect(page.locator("h1")).to_have_text("Taster Sofa")
    page.wait_for_timeout(800)
    page.locator(".tab").nth(2).click()
    expect(page.locator("h1")).to_have_text("Taster Sofa")


def partial(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.route(
        "**/api/devices/4/parameters?*",
        lambda route: route.fulfill(
            status=422,
            json={"error": {"code": "refused", "text": "Parameter werden geladen."}},
        ),
        times=1,
    )
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    page.wait_for_timeout(450)
    expect(page.locator(".param input")).to_have_count(2)
    page.locator(".tab").nth(2).click()
    banks(page, 4, 6)
    page.route("**/api/points", lambda route: route.fulfill(json=[]), times=1)
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    page.wait_for_timeout(450)
    expect(page.locator(".banks button").last).to_have_attribute("value", "6")
    expect(page.locator("[data-target]")).to_have_count(4)
    fixture.send("changed")
    page.wait_for_timeout(450)
    expect(page.locator(".banks button").last).to_have_attribute("value", "6")


def partners(page: Page, fixture: Fixture) -> None:
    """Pointing at a tile names all its partners without a request or a shift."""
    workshop(page, fixture)
    fixture.sample.data["unlisted"] = {
        1: [
            dict(
                object_id=None,
                device_id=None,
                device="Home Assistant",
                space="",
                label="Licht",
                role="unknown",
                sends=True,
            )
        ]
    }
    page.locator('[data-tab="links"]').click()
    # The target of the first source is hidden by the filter.
    banks(page, 4, 14)
    panel = page.locator(".partners")
    if panel.get_by_label("Aufklappen").is_visible():
        panel.get_by_label("Aufklappen").click()
    expect(panel).to_contain_text("gemeinsame Leitung")
    expect(page.locator(".ga").first).to_contain_text("+2 ausgeblendet")
    requests: list[str] = []
    page.on("request", lambda x: requests.append(x.url))
    source = page.locator("[data-source]")
    before = source.first.bounding_box(), panel.bounding_box()
    source.first.hover()
    expect(panel).to_contain_text("1/0/1 · Deckenlicht")
    expect(panel).to_contain_text("Schaltaktor · Deckenlicht · Schalten · Wohnzimmer")
    expect(panel).to_contain_text("Home Assistant · Licht")
    expect(panel).to_contain_text("1/0/2 · Stehlampe")
    expect(page.locator(".ga.on")).to_have_count(2)
    expect(source.nth(2)).not_to_have_class(re.compile(r"\bon\b"))
    assert before == (source.first.bounding_box(), panel.bounding_box())
    source.nth(2).hover()
    expect(panel).to_contain_text("Noch mit keiner Gruppenadresse verbunden.")
    page.locator(".ga").first.hover()
    expect(panel.get_by_label("Objekt hinzufügen …")).to_be_visible()
    # What was read last stays, also when the way to the panel leads over other tiles.
    source.first.hover()
    expect(panel).to_contain_text("Home Assistant · Licht")
    page.locator("h1").hover()
    page.wait_for_timeout(700)
    expect(panel).to_contain_text("Home Assistant · Licht")
    source.first.hover()
    source.nth(2).hover()
    page.wait_for_timeout(150)
    expect(source.first).not_to_have_class(re.compile(r"\bon\b"))
    panel.hover()
    page.wait_for_timeout(700)
    expect(panel).to_contain_text("Home Assistant · Licht")
    expect(source.first).to_have_class(re.compile(r"\bon\b"))
    assert not requests, requests
    # Tiles step back only while the pointer is on one.
    expect(page.locator(".lit")).to_have_count(1)
    expect(page.locator(".hovering")).to_have_count(0)
    source.nth(1).hover()
    expect(page.locator(".hovering")).to_have_count(1)
    # A selected tile stays when the pointer leaves, and again deselects it.
    source.first.click()
    source.nth(2).hover()
    page.wait_for_timeout(700)
    expect(panel).to_contain_text("Schaltaktor")
    expect(source.first).to_have_attribute("aria-pressed", "true")
    # Also when the keyboard passes others.
    source.first.focus()
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    page.wait_for_timeout(200)
    expect(panel.locator(".title")).to_contain_text("Wippe 1")
    source.first.click()
    expect(source.first).to_have_attribute("aria-pressed", "false")
    source.nth(2).focus()
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Shift+Tab")
    expect(panel).to_contain_text("1/0/2 · Stehlampe")
    panel.get_by_label("Zuklappen").click()
    page.reload()
    expect(page.locator("h1")).to_be_visible()
    page.locator('[data-tab="links"]').click()
    expect(page.locator(".partners.folded")).to_have_count(1)
    page.locator(".partners").get_by_label("Aufklappen").click()
    expect(page.locator(".partners.folded")).to_have_count(0)


def rows_belong_together(page: Page, fixture: Fixture) -> None:
    """Above the divider a row is source, address, target; below nothing is linked."""
    workshop(page, fixture)
    page.locator('[data-tab="links"]').click()
    banks(page, 0, 6)
    line = page.locator(".diagram")
    for i, name in enumerate(["Deckenlicht", "Stehlampe", "Leselicht", "Wandleuchte"]):
        expect(line.nth(i).locator(".ga")).to_contain_text(f"1/0/{i + 1}")
        expect(line.nth(i).locator("[data-target]")).to_contain_text(name)
    banks(page, 4, 6)
    apart = page.locator(".apart")
    expect(apart).to_contain_text("Quellen und Ziele zum Verbinden")
    loose = page.locator(".line:has(.apart) ~ .line")
    expect(loose.locator("[data-source]")).to_have_count(2)
    expect(loose.locator("[data-source]").first).to_contain_text("Frei")
    # Linked to another source: not free, and its tile says so.
    expect(loose.locator("[data-target]").first).to_contain_text("1/0/3")
    expect(loose.locator(".ga")).to_have_count(0)
    page.get_by_label(re.compile("^Zum Verbinden · 2 freie Quellen$")).click()
    expect(apart).to_be_in_viewport()
    # Only a target device chosen: whoever has nothing to do with it steps back.
    banks(page, 0, 9)
    expect(page.locator(".ga")).to_have_count(4)
    expect(line.first.locator("[data-target]")).to_contain_text("Küchenaktor")


def reload_board(page: Page, fixture: Fixture) -> None:
    old = page.locator(".board").element_handle()
    assert old
    # The old board intentionally stays interactive until the new points arrive.
    with page.expect_response("**/api/points", timeout=10_000) as points:
        fixture.send("changed")
    assert points.value.ok, points.value.status
    old.wait_for_element_state("hidden")
    expect(page.locator(".board")).to_be_visible()


def picker_reload(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page, 10, 11)
    page.locator("[data-source]").first.click()
    target = page.locator("[data-target]").first
    target.click()
    choice = dialog.locator(".choice").first
    expect(choice).to_contain_text("Slave")
    reload_board(page, fixture)
    choice.click()
    expect(target).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".picked .primary")).to_be_enabled()


def details_reload(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page)
    page.locator(".end:has([data-source]) .sq").first.click()
    other = dialog.get_by_text("Anderes Objekt wählen").first
    expect(other).to_be_visible()
    reload_board(page, fixture)
    other.click()
    choice = dialog.locator(".choice").first
    expect(choice).to_contain_text("Schalten")
    reload_board(page, fixture)
    choice.click()
    expect(page.locator("[data-source]").first).to_have_attribute(
        "aria-pressed", "true"
    )


def picker_missing(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page)
    page.locator(".end:has([data-source]) .sq").first.click()
    dialog.get_by_text("Anderes Objekt wählen").first.click()
    choice = dialog.locator(".choice").first
    expect(choice).to_be_visible()
    fixture.sample.data["devices"][4]["points"].pop(0)
    reload_board(page, fixture)
    choice.click()
    expect(page.locator(".message")).to_contain_text("Auswahl wurde nicht übernommen")
    expect(page.locator(".picked")).to_be_hidden()


def partner_reload(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page)
    page.locator("[data-source]").first.click()
    page.keyboard.press("Control+k")
    query = dialog.locator("#query")
    query.fill("1.1.20 Leselicht")
    query.press("ArrowLeft")
    query.press("Shift+ArrowLeft")
    caret = query.evaluate(
        "e => [e.selectionStart, e.selectionEnd, e.selectionDirection]"
    )
    reload_board(page, fixture)
    expect(query).to_be_focused()
    expect(query).to_have_value("1.1.20 Leselicht")
    assert (
        query.evaluate("e => [e.selectionStart, e.selectionEnd, e.selectionDirection]")
        == caret
    )
    query.press("Enter")
    expect(page.locator(".picked .primary")).to_be_enabled()
    expect(page.locator("[data-target][aria-pressed=true]")).to_contain_text(
        "Leselicht"
    )


def pending_reload(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page)
    pending: list[Route] = []
    page.route("**/api/links/candidates", lambda route: pending.append(route), times=1)
    page.locator("[data-source]").first.click()
    page.keyboard.type("wand licht")
    reload_board(page, fixture)
    pending.pop().continue_()
    query = dialog.locator("#query")
    expect(query).to_be_focused()
    expect(query).to_have_value("wand licht")
    query.press("End")
    page.keyboard.type("a")
    expect(query).to_have_value("wand lichta")


def pair_next(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    objects = fixture.sample.objects()
    for i in (42, 62):
        objects[i][1]["size"] = "1 byte"
    dialog = links_of(page)
    for i in range(2):
        page.locator("[data-source]").nth(i).click()
        page.locator("[data-target]").nth(i).click()
    page.get_by_label("Paarweise", exact=True).click()
    for i in (2, 3):
        page.locator("[data-source]").nth(i).click()
    page.keyboard.press("Control+k")
    query = dialog.locator("#query")
    query.fill("1.1.20 Leselicht")
    expect(dialog.locator(".option").first).to_be_enabled()
    query.press("Control+Enter")
    expect(dialog.locator(".hint").first).to_contain_text("Wippe 4")
    expect(dialog.locator(".option").first).to_be_disabled()
    query.fill("1.1.20 Wandleuchte")
    expect(dialog.locator(".option").first).to_be_enabled()
    query.press("Enter")
    expect(page.locator(".picked .primary")).to_have_text("Vorschau · 4 Ziele")


def drag_detached(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    points = fixture.sample.data["devices"][4]["points"]
    for i in range(40):
        obj = dict(points[2]["objects"][0], id=20000 + i)
        points.append(
            dict(
                points[2],
                id=f"4:new{i}",
                label=f"Extra {i}",
                objects=[obj],
                main_source_id=obj["id"],
            )
        )
    links_of(page, 4, 0)
    source = page.locator("[data-source]").first
    old = source.element_handle()
    lift_port(page, source)
    expect(page.locator(".target.fits").first).to_be_visible()
    page.locator(".work").evaluate("e => e.scrollTop = e.scrollHeight")
    assert old
    old.wait_for_element_state("hidden")
    # Chromium can still notify a detached node. Simulate a lost dragend after
    # a real drag has removed the source from the virtual window.
    old.evaluate("""e => e.addEventListener("dragend", ev => ev.stopImmediatePropagation(),
        {capture: true, once: true})""")
    page.mouse.up()
    page.locator("[data-source]").filter(has_text="Extra 38").click()
    expect(page.locator(".picked")).to_contain_text("mögliche Ziele")
    expect(page.locator("[data-target]").first).to_be_visible()


def search_listener(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page)
    session = page.context.new_cdp_session(page)
    identity = session.send(
        "Runtime.evaluate", {"expression": "document.querySelector('dialog')"}
    )["result"]["objectId"]

    def listeners() -> int:
        found = session.send("DOMDebugger.getEventListeners", {"objectId": identity})
        return sum(event["type"] == "close" for event in found["listeners"])

    before = listeners()
    page.locator("[data-source]").first.click()
    page.locator(".picked").get_by_label("Ziel suchen").press("Enter")
    expect(dialog.locator("#query")).to_be_focused()
    page.keyboard.press("Control+k")
    expect(dialog.locator("h2")).to_have_text("Suche")
    assert listeners() == before
    session.detach()
    page.keyboard.press("Escape")


def shared_blocks(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    objects = fixture.sample.objects()
    for i, g in [(40, 2), (41, 3)]:
        objects[i][0]["objects"].append(
            dict(objects[i][1], id=9000 + i, links=[fixture.sample.link(g, True)])
        )
    for i in [63, 90]:
        objects[i][1]["links"] = [fixture.sample.link(3, False)]
    links_of(page, 4, 0)
    expect(page.locator(".ga")).to_have_count(3)
    expect(page.locator("[data-target]")).to_have_count(5)


def delayed_search(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    links_of(page)
    pending: list[Route] = []
    page.route("**/api/links/candidates", lambda route: pending.append(route), times=1)
    source = page.locator("[data-source]").first
    source.click()
    page.keyboard.type("wand licht")
    pending.pop().continue_()
    expect(page.locator("#query")).to_have_value("wand licht")
    expect(source).to_have_attribute("aria-pressed", "true")


def stale_search(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page)
    pending: list[Route] = []
    page.route("**/api/links/candidates", lambda route: pending.append(route), times=1)
    source = page.locator("[data-source]").first
    source.click()
    page.keyboard.press("Control+k")
    source.click()
    pending.pop().continue_()
    page.wait_for_timeout(250)
    expect(dialog).to_have_count(0)


def retry_search(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page)

    def offline(route: Route) -> None:
        route.fulfill(status=502)

    page.route("**/api/links/candidates", offline)
    page.locator("[data-source]").first.click()
    page.keyboard.press("Control+k")
    page.wait_for_timeout(300)
    expect(dialog.locator(".fits")).to_have_count(0)
    page.unroute("**/api/links/candidates", offline)
    page.keyboard.press("Escape")
    page.keyboard.press("Control+k")
    expect(dialog.locator(".option").first).to_be_enabled()
    page.keyboard.press("Enter")
    expect(page.locator(".picked .primary")).to_be_enabled()


def search_focus(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page)
    page.locator("[data-source]").first.click()
    opener = page.locator(".picked").get_by_label("Ziel suchen")
    opener.press("Enter")
    dialog.locator(".option").nth(2).click(modifiers=["Control"])
    expect(dialog.locator("#query")).to_be_focused()
    expect(dialog.locator(".option").nth(2)).to_have_class(re.compile("cur"))
    page.keyboard.press("Escape")
    expect(opener).to_be_focused()


def search_return(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    links_of(page)
    page.locator("[data-source]").first.click()
    opener = page.locator(".picked").get_by_label("Ziel suchen")
    opener.press("Enter")
    page.locator("#query").press("Control+Enter")
    expect(page.locator(".picked .primary")).to_be_enabled()
    page.keyboard.press("Escape")
    expect(opener).to_be_focused()


def source_multi(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    dialog = links_of(page)
    page.locator("[data-target]").first.click()
    page.keyboard.press("Control+k")
    query = dialog.locator("#query")
    query.fill("1.1.12 Wippe 1")
    pending: list[Route] = []
    page.route("**/api/links/candidates", lambda route: pending.append(route), times=1)
    query.press("Control+Enter")
    page.keyboard.press("Escape")
    if pending:
        pending.pop().continue_()
    expect(page.locator(".picked .primary")).to_be_enabled()


def pair_search(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    objects = fixture.sample.objects()
    for i in (42, 62):
        objects[i][1]["size"] = "1 byte"
    dialog = links_of(page)
    for i in range(2):
        page.locator("[data-source]").nth(i).click()
        page.locator("[data-target]").nth(i).click()
    page.get_by_label("Paarweise", exact=True).click()
    page.locator("[data-source]").nth(2).click()
    page.keyboard.press("Control+k")
    dialog.locator("#query").fill("1.1.20 Leselicht")
    expect(dialog.locator(".option").first).to_be_enabled()


def panel_side(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    point, obj = fixture.sample.objects()[60]
    point["objects"].append(
        dict(
            obj, id=99060, can_receive=False, can_send=True, function="Status", links=[]
        )
    )
    point["main_source_id"] = 99060
    dialog = links_of(page)
    page.locator("[data-target]").first.click()
    banks(page, 0, 6)
    page.locator(".partners").get_by_label("Mit Gruppenadresse verbinden …").click()
    expect(dialog.locator(".hint").first).to_contain_text("Schalten")


def lift_port(page: Page, port: Locator) -> None:
    x, y = centre(port)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 24, y, steps=6)


def drag_restore(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    links_of(page)
    first = page.locator("[data-source]").first
    lift_port(page, first)
    expect(page.locator(".target.fits").first).to_be_visible()
    page.mouse.up()
    expect(page.locator(".target.fits")).to_have_count(0)


def drag_sort(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    links_of(page)
    pending: list[Route] = []
    page.route("**/api/links/candidates", lambda route: pending.append(route), times=1)
    page.locator("[data-source]").first.click()
    second = page.locator("[data-source]").nth(1)
    old = second.element_handle()
    lift_port(page, second)
    pending.pop().continue_()
    page.wait_for_timeout(250)
    assert old and old.evaluate("e => e.isConnected")
    page.mouse.up()


def filtered_start(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    points = fixture.sample.data["devices"][4]["points"]
    for i in range(50):
        obj = dict(points[2]["objects"][0], id=20000 + i)
        points.append(
            dict(
                points[2],
                id=f"4:new{i}",
                label=f"Extra {i}",
                objects=[obj],
                main_source_id=obj["id"],
            )
        )
    links_of(page, 4, 6)
    page.locator(".work").evaluate("e => e.scrollTop = e.scrollHeight")
    page.locator("[data-source]").filter(has_text="Extra 48").click()
    expect(page.locator(".picked")).to_contain_text("mögliche")
    banks(page, 4, 9)
    page.locator(".jump").click()
    expect(page.locator("[data-target]").first).to_be_in_viewport()


def focus_sort(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    links_of(page)
    pending: list[Route] = []
    page.route("**/api/links/candidates", lambda route: pending.append(route), times=1)
    page.locator("[data-source]").first.click()
    details = page.locator(".end .sq").first
    details.focus()
    pending.pop().continue_()
    page.wait_for_timeout(250)
    expect(details).to_be_focused()


def command_first(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    devices = fixture.sample.data["devices"]
    for device in devices.values():
        for point in device["points"]:
            for o in point["objects"]:
                if o["can_receive"]:
                    o.update(role="unknown", dpt=None)
    source = devices[4]["points"][2]
    devices[5]["points"][0]["objects"][0].update(can_receive=True, role="unknown")
    source["objects"][0]["can_receive"] = True
    blind = devices[6]["points"][2]
    blind.update(label="Ausgang A", side="unknown", main_target_id=None)
    move = blind["objects"][0]
    move.update(function="Behang Auf-Ab fahren", links=[])
    blind["objects"].insert(0, dict(move, id=99001, function="Windalarm Nr. 1"))
    page.locator('[data-tab="links"]').click()
    banks(page, 4, 0)
    page.locator("[data-source]").filter(has_text="Wippe 3").click()
    page.keyboard.press("Control+k")
    options = page.locator("dialog .option")
    expect(options.first).to_be_visible()
    expect(options.filter(has_text="Wippe 3")).to_have_count(0)
    expect(options.first).to_contain_text("Prüfen")
    expect(options.first).to_contain_text("Ausgang A")
    page.keyboard.press("Enter")
    expect(page.locator("dialog .choice").first).to_contain_text("fahren")
    expect(page.locator("dialog h4 + p ~ .choice")).to_contain_text(["Windalarm"])


def central_targets(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    devices = fixture.sample.data["devices"]
    for i in [6, 9]:
        for point in devices[i]["points"]:
            point["objects"][0]["links"] = [fixture.sample.link(1, False)]
    devices[4]["points"][0]["kind"] = "central"
    for point in devices[6]["points"]:
        point["objects"][0]["links"].append(fixture.sample.link(2, False))
    fixture.sample.data["groups"][1]["name"] = "Wohnzimmer " * 8 + "Auf-Ab fahren"
    page.locator('[data-tab="links"]').click()
    banks(page, 4, 0)
    toggle = page.get_by_role("button", name="8 Ziele", exact=True)
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(page.locator(".ga").first).to_contain_text("1/0/2")
    expect(page.locator(".board")).to_contain_text("Zentral")
    central = page.locator(".ga").filter(has_text="Auf-Ab fahren")
    expect(central).to_be_visible()
    page.locator("[data-source]").filter(has_text="Wippe 3").drag_to(central)
    expect(page.locator("dialog .affected .row b")).to_have_count(9)
    page.keyboard.press("Escape")
    toggle.press("Enter")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(page.locator("[data-target]").first).to_be_visible()
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    page.get_by_label("Ganzer Text", exact=True).click()
    page.reload()
    page.locator('[data-tab="links"]').click()
    expect(page.get_by_label("Kompakt", exact=True)).to_be_visible()
    name = page.locator(".ga").filter(has_text="Auf-Ab fahren").locator("span").first
    expect(name).to_be_visible()
    assert name.evaluate("e => e.scrollHeight <= e.clientHeight")
    page.get_by_label("Kompakt", exact=True).click()


def free_targets(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.locator('[data-tab="links"]').click()
    banks(page, 4, 0)
    loose = page.locator(".line:has(.apart) ~ .line")
    expect(loose.locator("[data-target]")).to_have_count(0)
    page.get_by_label("Neue Verbindung …", exact=True).press("Enter")
    expect(page.locator("dialog h2")).to_have_text("Quelle suchen")
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 400, "height": 850})
    loose.locator("[data-source]").first.click()
    expect(page.locator(".partners.folded")).to_be_visible()
    target = loose.locator("[data-target]").first
    expect(target).to_be_in_viewport(ratio=1)
    assert target.evaluate("""e => e.getBoundingClientRect().bottom <=
        document.querySelector(".dock").getBoundingClientRect().top""")
    page.set_viewport_size({"width": 1600, "height": 1000})


def compact_board(page: Page, fixture: Fixture) -> None:
    page.set_viewport_size({"width": 1600, "height": 900})
    workshop(page, fixture)
    page.evaluate("try {localStorage.removeItem('concept-connect-folded')} catch {}")
    page.locator('[data-tab="links"]').click()
    expect(page.locator(".partners:not(.folded)")).to_be_visible()
    page.reload()
    page.locator('[data-tab="links"]').click()
    expect(page.locator(".partners.folded")).to_be_visible()
    banks(page, 0, 6)
    fourth = page.locator("[data-target]").nth(3)
    expect(fourth).to_be_in_viewport(ratio=1)
    assert fourth.evaluate("""e => e.getBoundingClientRect().bottom <=
        document.querySelector(".dock").getBoundingClientRect().top""")
    page.get_by_label("Tabelle", exact=True).click()
    expect(page.locator(".table .line").nth(4)).to_be_in_viewport(ratio=1)
    page.set_viewport_size({"width": 1600, "height": 1000})


def suitable_first(page: Page, fixture: Fixture) -> None:
    """A click sorts the free tiles opposite, typing narrows both sides down."""
    # Only rows in view are drawn; here all of them are.
    size = page.viewport_size
    assert size
    page.set_viewport_size({"width": 1600, "height": 2600})
    workshop(page, fixture)
    page.locator('[data-tab="links"]').click()
    banks(page, 4, 0)
    loose = page.locator(".line:has(.apart) ~ .line")
    source = loose.locator("[data-source]").first
    targets = loose.locator("[data-target]")
    fold = page.locator(".fold")

    objects = fixture.sample.objects()

    def rate(route: Route) -> None:
        answer = route.fetch().json()
        for x in answer:
            if objects[x["object_id"]][0]["device_name"] == "Küchenaktor":
                x["fit"] = "no"
        route.fulfill(json=answer)

    page.route("**/api/links/candidates", rate)
    source.scroll_into_view_if_needed()
    expect(fold).to_have_count(0)
    before = targets.all_text_contents()
    place = source.bounding_box()
    source.click()
    expect(fold).to_have_attribute("aria-expanded", "false")
    expect(targets.first).to_have_class(re.compile("fits"))
    # What was clicked stays under the pointer and keeps the focus.
    now = source.bounding_box()
    assert place and now and abs(place["y"] - now["y"]) < 1, (place, now)
    expect(source).to_be_focused()
    fitting = targets.all_text_contents()
    assert fitting and not before
    fold.click()
    expect(fold).to_have_attribute("aria-expanded", "true")
    expect(fold).to_be_focused()
    assert len(targets.all_text_contents()) > len(fitting)
    fold.click()
    # The order stays while targets are collected, and ends with the selection.
    lamp = targets.filter(has_text="Leselicht")
    lamp.click()
    expect(lamp).to_have_attribute("aria-pressed", "true")
    assert targets.all_text_contents() == fitting
    clear(page)
    expect(fold).to_have_count(0)
    assert targets.all_text_contents() == before
    # The other way round the sources are sorted.
    banks(page, 4, 6)
    lamp.click()
    expect(page.locator(".picked")).to_contain_text(re.compile("mögliche Quelle"))
    expect(loose.locator("[data-source]").first).to_be_visible()
    clear(page)
    # The shortcut searches for a partner of what is picked, suitable ones first.
    banks(page, 4, 0)
    source.click()
    dialog = page.locator("dialog[open]")
    page.keyboard.press("Control+k")
    expect(dialog.locator("h2")).to_have_text("Ziel suchen")
    expect(dialog).to_contain_text("Wippe 3")
    options = dialog.locator(".option")
    expect(options.first).to_be_enabled()
    expect(options.last).to_be_disabled()
    # Letters in order are enough, without umlauts and in any field.
    page.keyboard.type("lesl", delay=20)
    expect(options.first).to_contain_text("Leselicht")
    page.keyboard.press("Enter")
    expect(dialog).to_have_count(0)
    expect(page.locator(".picked")).to_contain_text("1 Ziel")
    page.keyboard.press("Control+k")
    page.keyboard.type("kuche", delay=20)
    expect(options.first).to_contain_text("Küchenaktor")
    expect(options.first).to_be_disabled()
    page.keyboard.press("Enter")
    expect(dialog).to_have_count(1)
    # Several in a row without closing it.
    dialog.locator("#query").fill("schaltaktor")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Control+Enter")
    expect(page.locator(".picked")).to_contain_text("2 Ziele")
    expect(dialog).to_have_count(1)
    # Once more leads to the search of the whole project.
    page.keyboard.press("Control+k")
    expect(dialog.locator("h2")).to_have_text("Suche")
    page.keyboard.press("Escape")
    clear(page)
    # Typing on the picked tile starts it as well.
    source.click()
    page.keyboard.type("wand", delay=60)
    expect(dialog.locator("#query")).to_have_value("wand")
    expect(options.first).to_contain_text("Wandleuchte")
    page.keyboard.press("Escape")
    clear(page)
    page.keyboard.press("Control+k")
    expect(dialog.locator("h2")).to_have_text("Suche")
    page.keyboard.press("Escape")
    page.set_viewport_size(size)


def other_objects(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    en = theme.endswith("dark")
    fixture.sample.state.update(language="en" if en else "de")
    fixture.sample.open("Haus.xknx", False)
    point, obj = fixture.sample.objects()[40]
    obj.update(role="unknown", dpt_from_text=True)
    point["objects"].append(
        dict(obj, role="other", id=5001, number=2, links=[], function="Mode")
    )
    point["functions"].append(dict(label="Mode", objects=[5001]))
    page.goto(fixture.url)
    page.locator(".deviceInfo, .face").first.click()
    page.locator(".work .option").first.click()
    dialog = page.locator("dialog[open]")
    expect(dialog.locator(".object")).to_have_count(2)
    expect(dialog.locator(".function")).to_have_count(1)
    expect(dialog.locator("h3")).to_have_count(0)
    mark = "assumed" if en else "vermutet"
    expect(dialog.locator(".object small").first).to_contain_text(f"1.001 ({mark})")
    screen(page, shots, theme, "other-objects")
    dialog.locator(".outline").first.click()
    expect(dialog.locator(".choice small")).to_have_count(2)
    for line in dialog.locator(".choice small").all():
        expect(line).to_have_text(re.compile("^#.*" + mark))
        expect(line).to_have_attribute("title", re.compile("manufacturer|Herstellers"))
    page.keyboard.press("Escape")


def object_rows(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    size = page.viewport_size
    assert size
    if theme.startswith("mobile"):
        page.set_viewport_size(dict(width=360, height=size["height"]))
    point, obj = fixture.sample.objects()[40]
    objects = [
        dict(
            obj,
            id=5000 + i,
            number=i + 1,
            name="Taster 4",
            links=obj["links"][:1] if i % 2 else [],
        )
        for i in range(8)
    ]
    objects[0].update(
        name="Taster 4 · " + "Treppenhausbeleuchtung" * 3,
        dpt_name="Langer Datenpunkttyp " * 4 + "Treppenhausbeleuchtungsschaltwert DPT",
        dpt_from_text=True,
    )
    objects[2].update(dpt_name="Langer Datenpunkttyp " * 4, dpt_from_text=True)
    point.update(
        label="Taster 4",
        objects=objects,
        main_source_id=5000,
        functions=[dict(label="Licht", objects=[o["id"] for o in objects])],
    )
    open_device(page, "Taster Eingang")
    if theme == "dark":
        split(page)
    page.locator(".work .option").first.click()
    dialog = page.locator("dialog[open]")
    rows = dialog.locator(".object")
    expect(rows).to_have_count(8)
    screen(page, shots, theme, "objects")
    assert rows.evaluate_all("""rows => rows.every(e => {
      const button = e.querySelector('[aria-label^="Mit Gruppenadresse verbinden"]').getBoundingClientRect()
      const box = e.getBoundingClientRect()
      if (e.scrollWidth > e.clientWidth + 1) return false
      return [...e.querySelectorAll("b, small, .hint")].every(node => {
        const r = node.getBoundingClientRect()
        return (
          r.left >= box.left - 1 && r.right <= box.right + 1 &&
          r.top >= box.top && r.bottom <= box.bottom &&
          (r.right <= button.left || r.left >= button.right ||
           r.bottom <= button.top || r.top >= button.bottom))
      })
    })""")
    connect = rows.get_by_role(
        "button", name=re.compile("^Mit Gruppenadresse verbinden")
    )
    expect(connect).to_have_count(8)
    labels = connect.evaluate_all("buttons => buttons.map(b => b.ariaLabel)")
    assert len(set(labels)) == 8
    for i, label in enumerate(labels):
        assert label.endswith(f" · #{i + 1}")
        expect(connect.nth(i)).to_have_attribute("title", label)
    full = objects[0]["name"] + " · Schalten"
    expect(rows.first).to_have_accessible_name(full)
    expect(rows.first).to_have_attribute("title", full)
    expect(rows.nth(1).locator("b")).to_have_text("Schalten")
    expect(rows.nth(1).locator("small")).to_contain_text("Sendet · Befehl · #2 · 1 bit")
    connect.first.press("Enter")
    expect(dialog.locator("h2")).to_have_text("Mit Gruppenadresse verbinden")
    page.keyboard.press("Escape")
    expect(connect.first).to_be_focused()
    connect.first.press("Enter")
    dialog.get_by_text("Neue Gruppenadresse anlegen").click()
    dialog.get_by_text("Abbrechen").click()
    expect(connect.first).to_be_focused()
    separate = rows.nth(1).get_by_role("button", name=re.compile("^Trennen"))
    separate.press("Enter")
    expect(dialog.locator("h2")).to_have_text("Vorschau")
    dialog.get_by_text("Abbrechen").click()
    expect(separate).to_be_focused()
    page.keyboard.press("Escape")
    page.set_viewport_size(size)


def one_object(page: Page, fixture: Fixture) -> None:
    """An object by itself: from its tile, a function row, its details and the address."""
    workshop(page, fixture)
    dialog = page.locator("dialog[open]")
    page.locator('[data-tab="links"]').click()
    banks(page, 4, 6)
    page.locator("[data-source]").nth(2).click()
    page.locator(".partners").get_by_label("Mit Gruppenadresse verbinden …").click()
    expect(dialog.locator(".candidate").first).to_contain_text("Taster Eingang")
    dialog.locator("input").fill("lesel sofa")
    expect(dialog.locator(".candidate")).to_have_count(1)
    dialog.locator(".candidate").click()
    expect(dialog.locator(".why")).to_have_text("Weil es passt.")
    expect(dialog.locator(".affected")).to_contain_text("Taster Sofa")
    (preview,) = fixture.sample.pending.values()
    assert [x["object_id"] for x in preview[0]["added"]] == [42]
    dialog.get_by_text("Übernehmen").click()
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    # The tile that was linked still shows its connections.
    expect(page.locator(".partners")).to_contain_text("1/0/3 · Leselicht")

    open_device(page, "Taster Eingang")
    page.get_by_label("Mit Gruppenadresse verbinden … · Wippe 4").click()
    dialog.get_by_text("Neue Gruppenadresse anlegen").click()
    expect(dialog.locator(".why")).to_have_text("Nächste freie Adresse.")
    page.keyboard.press("Escape")
    page.locator(".work .option").first.click()
    dialog.get_by_label("Mit Gruppenadresse verbinden …").click()
    dialog.locator("input").fill("1/0/1 decken")
    linked = dialog.locator(".candidate:disabled")
    expect(linked).to_contain_text("Bereits verbunden")
    dialog.get_by_label("Schließen").click()
    page.keyboard.press("Escape")

    page.locator(".tab").nth(3).click()
    page.locator(".work .option").first.click()
    page.get_by_label("Objekt hinzufügen …").click()
    dialog.locator("input").fill("wippe 4 eingang")
    dialog.locator(".candidate").click()
    expect(dialog.locator(".parties")).to_contain_text("Wippe 4")
    dialog.get_by_text("Ändern").click()
    expect(dialog.locator("h2")).to_have_text("Objekt hinzufügen")
    dialog.locator("input").fill("wippe 4 eingang")
    dialog.locator(".candidate").click()
    dialog.get_by_text("Übernehmen").click()
    expect(page.locator(".work .option")).to_have_count(3)
    page.locator(".rail .undo").click()
    expect(page.locator(".work .option")).to_have_count(2)


def edit_new_address(page: Page, fixture: Fixture) -> None:
    """Whatever is typed in the preview must be previewed before it can be applied."""
    workshop(page, fixture)
    dialog = page.locator("dialog[open]")
    page.locator('[data-tab="links"]').click()
    banks(page, 4, 6)
    page.locator("[data-source]").nth(2).click()
    page.locator(".partners").get_by_label("Mit Gruppenadresse verbinden …").click()
    dialog.get_by_text("Neue Gruppenadresse anlegen").click()
    apply = dialog.get_by_label("Übernehmen")
    renew = dialog.get_by_label("Vorschau aktualisieren")
    name = dialog.get_by_label("Name", exact=True)
    address = dialog.get_by_label("Gruppenadresse", exact=True)
    expect(apply).to_be_visible()
    old = name.input_value()
    name.fill("Leuchte")
    expect(apply).to_be_hidden()
    name.fill(old)
    expect(apply).to_be_visible()
    name.fill("Leuchte")
    renew.click()
    expect(apply).to_be_visible()
    expect(name).to_have_value("Leuchte")
    address.fill("4/4/4")
    address.press("Enter")
    expect(apply).to_be_visible()
    expect(address).to_have_value("4/4/4")
    expect(name).to_have_value("Leuchte")
    requests: list[dict[str, object]] = []
    page.on(
        "request",
        lambda x: (
            requests.append(x.post_data_json) if "links/preview" in x.url else None
        ),
    )
    dialog.locator("select").select_option("2")
    expect(address).not_to_have_value("4/4/4")
    expect(dialog.locator("select")).to_have_value("2")
    expect(name).to_have_value("Leuchte")
    assert requests[-1]["addresses"] == [
        {"kind": "suggest", "range_id": 2, "name": "Leuchte"}
    ]
    shown = address.input_value(), name.input_value()
    apply.click()
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    group = max(fixture.sample.data["groups"].values(), key=lambda g: g["id"])
    assert (group["address"], group["name"]) == shown


def drop_on_address(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.locator('[data-tab="links"]').click()
    banks(page, 4, 6)
    page.locator("[data-source]").nth(2).drag_to(page.locator(".ga").first)
    dialog = page.locator("dialog[open]")
    expect(dialog.locator(".parties")).to_contain_text("Wippe 3")
    expect(dialog.locator("h3")).to_contain_text("1/0/1")
    # A change from elsewhere closes the dialog: it shows an outdated project.
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator("dialog[open]")).to_have_count(0)


def table_text(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.locator(".tab").nth(2).click()
    page.get_by_label("Tabelle", exact=True).click()
    expect(page.locator(".table")).not_to_contain_text("false")
    page.locator("[data-source]").first.press("Enter")
    page.get_by_role("button", name="Ziel auswählen", exact=True).press("Enter")
    page.locator("dialog").get_by_role(
        "button", name="Anderes Objekt wählen"
    ).first.press("Enter")
    expect(page.locator("dialog .choice").first).to_contain_text("Deckenlicht")


def split(page: Page, direction: str = "Nebeneinander") -> None:
    page.get_by_label("Arbeitsfläche teilen …").click()
    page.locator("dialog[open]").get_by_role("button", name=direction).click()
    expect(page.locator(".pane")).to_have_count(2)


def node(page: Page, name: str) -> Locator:
    return page.locator(".side .node").filter(has_text=name)


def backdrop(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    dialog = page.locator("dialog[open]")

    def drag(start: tuple[float, float], end: tuple[float, float]) -> None:
        page.mouse.move(*start)
        page.mouse.down()
        page.mouse.move(*end)
        page.mouse.up()

    page.keyboard.press("Control+k")
    page.locator("#query").fill("Taster")
    expect(page.locator(".results button").first).to_be_visible()
    box = dialog.bounding_box()
    assert box
    padding = (box["x"] + 5, box["y"] + 5)
    outside = (box["x"] - 40, box["y"] + 5)
    page.mouse.click(*padding)
    drag(padding, outside)
    drag(outside, padding)
    dialog.evaluate("""d => {
        for (const node of [d, d.querySelector("h2")])
            node.dispatchEvent(new MouseEvent("click", {bubbles: true, detail: 1}))
    }""")
    expect(dialog).to_be_visible()
    page.mouse.click(*outside)
    expect(dialog).to_have_count(0)
    # An unchanged name may go, a typed one may not.
    page.locator(".hero").get_by_label("Bearbeiten …").click()
    page.mouse.click(5, 5)
    expect(dialog).to_have_count(0)
    page.locator(".hero").get_by_label("Bearbeiten …").click()
    dialog.locator("input").fill("Neuer Name")
    page.mouse.click(5, 5)
    expect(dialog.locator(".message")).to_contain_text("nicht gespeichert")
    expect(dialog.locator("input")).to_have_value("Neuer Name")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    # Closing a question is never its confirmation, and blocks nothing after it.
    delay = page.locator(".param input").last
    delay.fill("88")
    page.locator(".tab").first.click()
    expect(dialog).to_contain_text("Entwurf")
    page.mouse.click(5, 5)
    expect(dialog).to_have_count(0)
    expect(delay).to_have_value("88")
    delay.press("Escape")
    choice = page.locator(".param select")
    choice.select_option("1")
    expect(dialog).to_contain_text("Stehlampe")
    page.mouse.click(5, 5)
    expect(dialog).to_have_count(0)
    expect(choice).to_have_value("0")
    assert not fixture.sample.data["values"]
    delay.fill("12")
    delay.press("Enter")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    assert fixture.sample.data["values"] == {"4:0B": "12"}


def edit_dialog(page: Page) -> Locator:
    page.locator(".hero:visible").get_by_label("Bearbeiten …").click()
    return page.locator("dialog[open]")


def edit_space_type(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    workshop(page, fixture)
    dialog = edit_dialog(page)
    kind = dialog.get_by_label("Typ", exact=True)
    expect(kind.locator("option")).to_have_text(["Raum", "Flur"])
    kind.select_option("Corridor")
    dialog.get_by_label("Standort").select_option("1")
    name = dialog.get_by_label("Name", exact=True)
    name.fill("Gang")
    screen(page, shots, theme, "edit-space")
    dialog.get_by_label("Entfernen …").click()
    expect(dialog.locator("strong")).to_have_text("Wohnzimmer")
    page.keyboard.press("Escape")
    expect(name).to_have_value("Gang")
    expect(kind).to_have_value("Corridor")
    expect(dialog.get_by_label("Standort")).to_have_value("1")
    with page.expect_request("**/api/details") as sent:
        dialog.locator(".primary").click()
    data = sent.value.post_data_json
    assert (data["name"], data["space_type"], data["parent_id"]) == (
        "Gang",
        "Corridor",
        1,
    )
    expect(page.locator("h1")).to_have_text("Gang")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    page.keyboard.press("Control+z")
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    open_device(page, "Taster Eingang")
    edit_dialog(page)
    name.fill("Entwurf")
    dialog.get_by_label("Entfernen …").click()
    expect(dialog.locator("strong")).to_have_text("Taster Eingang")
    page.keyboard.press("Escape")
    expect(name).to_have_value("Entwurf")
    page.keyboard.press("Escape")


def details_dialog(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    workshop(page, fixture)
    texts = fixture.sample.data["texts"]
    texts["device:4"] = dict(
        description="Neben der Tür",
        comment="Zeile eins\n" + MARKUP + "\n" + "Lange Notiz. " * 200,
        comment_formatted=True,
    )
    open_device(page, "Taster Eingang")
    notes = page.locator(".work .note")
    expect(notes).to_have_count(2)
    expect(notes.last).to_contain_text(MARKUP)
    expect(page.locator(".work img")).to_have_count(0)
    lines = notes.last.inner_text().splitlines()
    assert lines[:2] == ["Zeile eins", MARKUP], lines[:2]
    box = notes.last.bounding_box()
    assert box and box["height"] < 150, box
    screen(page, shots, theme, "comment")
    dialog = edit_dialog(page)
    expect(dialog.get_by_label("Name")).to_be_focused()
    expect(dialog).to_contain_text("Formatierung verloren")
    room = dialog.get_by_label("Standort")
    expect(room.locator("option")).to_have_text(
        [re.compile("^Ohne Standort$")]
        + [
            re.compile(rf"^{x} \(Wohnhaus . Erdgeschoss\)$")
            for x in ("Wohnzimmer", "Küche")
        ]
    )
    expect(room).to_have_value("3")
    screen(page, shots, theme, "edit")
    # Nothing typed: nothing to send, and a click beside the dialog closes it.
    revision = fixture.sample.state["revision"]
    dialog.locator(".primary").click()
    expect(dialog).to_have_count(0)
    assert fixture.sample.state["revision"] == revision
    for change in ("comment", "room"):
        edit_dialog(page)
        if change == "room":
            room.select_option("7")
        else:
            dialog.get_by_label("Kommentar").fill("Neu")
        page.mouse.click(3, 3)
        expect(dialog.locator(".message")).to_contain_text("nicht gespeichert")
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
    edit_dialog(page)
    dialog.get_by_label("Kommentar").fill("eins\n\nzwei")
    room.select_option("null")
    with page.expect_request("**/api/details") as sent:
        dialog.locator(".primary").click()
    assert sent.value.post_data_json == dict(
        revision=revision, kind="device", id=4, comment="eins\n\nzwei", space_id=None
    )
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    expect(notes.last).to_have_text("eins\n\nzwei")
    expect(notes.first).to_have_text("Neben der Tür")
    assert not fixture.sample.room_of(4)
    # Spaces can be moved too, group addresses have no location.
    for kind, path in (("space", 3), ("group_address", 1)):
        page.keyboard.press("Control+k")
        page.locator("#query").fill("Wohnzimmer" if kind == "space" else "1/0/1")
        page.locator(".results button").first.click()
        expect(page.locator("h1")).to_have_text(
            "Wohnzimmer" if kind == "space" else "Deckenlicht"
        )
        edit_dialog(page)
        expect(room).to_have_count(int(kind == "space"))
        dialog.get_by_label("Beschreibung").fill(MARKUP)
        dialog.locator(".primary").click()
        expect(notes).to_have_text([MARKUP])
        page.wait_for_timeout(300)  # The save ends shortly after.
        assert texts_of(fixture, kind, path)["description"] == MARKUP
    expect(page.locator(".work img")).to_have_count(0)


def texts_of(fixture: Fixture, kind: str, id: int) -> dict[str, str]:
    return fixture.sample.data["texts"][f"{kind}:{id}"]


def details_conflict(page: Page, fixture: Fixture) -> None:
    """Somebody else's change is taken over, except where both changed the same field."""
    workshop(page, fixture)
    sample = fixture.sample
    open_device(page, "Taster Eingang")
    dialog = edit_dialog(page)
    description = dialog.get_by_label("Beschreibung")
    comment = dialog.get_by_label("Kommentar")
    room = dialog.get_by_label("Standort")
    comment.fill("Meiner")

    def other(**change: str | int | None) -> None:
        sample.details(dict(kind="device", id=4, **change))
        sample.state["revision"] += 1
        with page.expect_response("**/api/devices/4"):
            fixture.send("changed")

    other(name="Taster Diele", description="Von dort", space_id=7)
    expect(dialog.get_by_label("Name")).to_have_value("Taster Diele")
    expect(description).to_have_value("Von dort")
    expect(room).to_have_value("7")
    expect(comment).to_have_value("Meiner")
    expect(dialog.get_by_role("checkbox")).to_have_count(0)
    other(comment="Deren")
    expect(dialog.locator("form .note")).to_contain_text("Deren")
    expect(comment).to_have_value("Meiner")
    dialog.locator(".primary").click()  # Not agreed yet.
    expect(dialog).to_be_visible()
    assert texts_of(fixture, "device", 4)["comment"] == "Deren"
    # Another change elsewhere keeps the consent, one to this field asks again.
    dialog.get_by_role("checkbox").check()
    other(description="Wieder anders")
    expect(description).to_have_value("Wieder anders")
    expect(dialog.get_by_role("checkbox")).to_be_checked()
    other(comment="Noch einer")
    expect(dialog.get_by_role("checkbox")).not_to_be_checked()
    # Typing what the project has settles the conflict.
    comment.fill("Noch einer")
    expect(dialog.get_by_role("checkbox")).to_have_count(0)
    comment.fill("Meiner")
    room.select_option("3")
    other(space_id=None)
    expect(dialog.locator("form .note")).to_contain_text("Ohne Standort")
    dialog.get_by_role("checkbox").check()
    revision = sample.state["revision"]
    with page.expect_request("**/api/details") as sent:
        dialog.locator(".primary").click()
    assert sent.value.post_data_json == dict(
        revision=revision,
        kind="device",
        id=4,
        comment="Meiner",
        space_id=3,
    )
    expect(dialog).to_have_count(0)
    expect(page.locator(".work .note").last).to_have_text("Meiner")


def slow_posts(page: Page, delay: int = 600) -> None:
    """Answer edits late, as a large project does."""
    page.evaluate(
        """delay => {
        const original=window.fetch
        window.fetch=async (path,options)=>{
            const answer=await original(path,options)
            if (options?.method==="POST") await new Promise(resolve=>setTimeout(resolve,delay))
            return answer
        }
    }""",
        delay,
    )


def refused_status(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    open_device(page, "Taster Eingang")
    dialog = edit_dialog(page)
    dialog.get_by_label("Beschreibung").fill("Test")
    page.route(
        "**/api/details",
        lambda route: route.fulfill(
            status=422, json={"error": {"code": "refused", "text": "Abgelehnt"}}
        ),
        times=1,
    )
    dialog.locator(".primary").click()
    expect(page.locator(".message")).to_have_text("Abgelehnt")
    status = page.locator(".side .saveStatus")
    expect(status).to_have_text("Nicht gespeichert")
    page.keyboard.press("Escape")
    expect(status).to_have_text("Alle Änderungen gespeichert")


def lost_queue(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    split(page)
    pane = page.locator(".pane").last
    fields = pane.locator(".param input")
    held: list[Route] = []
    page.route("**/api/devices/4/parameters", lambda route: held.append(route), times=1)
    fields.first.fill("88")
    with page.expect_request("**/api/devices/4/parameters"):
        fields.first.press("Enter")
    fields.last.fill("77")
    fields.last.press("Enter")
    pane.get_by_label("Teilansicht schließen").click()
    held[0].abort()
    status = page.locator(".side .saveStatus")
    expect(page.locator(".message")).to_have_text("Verbindung unterbrochen")
    expect(status).to_have_text("Nicht gespeichert")
    expect(pane.locator(".draft:visible")).to_have_count(2)
    expect(page.locator(".pane")).to_have_count(2)
    # A different session removes the device before we can retry.
    fixture.sample.reply("devices/4/remove", {}, {})
    fixture.send("changed")
    expect(page.locator("h1")).to_have_text(["Wohnzimmer", "Wohnzimmer"])
    expect(status).to_have_text("Nicht gespeichert")
    expect(pane.locator(".unsaved").first).to_contain_text("88")
    expect(pane.locator(".unsaved").last).to_contain_text("77")
    pane.get_by_label("Ansicht fixieren").click()
    expect(pane.locator(".unsaved")).to_have_count(2)
    expect(status).to_have_text("Nicht gespeichert")
    pane.get_by_label("Teilansicht schließen").click()
    page.locator("dialog[open]").get_by_label("Verwerfen").click()
    expect(page.locator(".pane")).to_have_count(1)
    expect(status).to_have_text("Alle Änderungen gespeichert")


def edit_during_save(page: Page, fixture: Fixture) -> None:
    """A save that ends closes only the dialog it came from."""
    workshop(page, fixture)
    open_device(page, "Taster Eingang")
    message = page.locator(".message")
    dialog = edit_dialog(page)
    dialog.get_by_label("Beschreibung").fill("eins")
    dialog.locator(".primary").click()
    expect(message).to_have_text(re.compile("Gespeichert$"))
    slow_posts(page)
    # An undo ends while the dialog is open: it shows the older text, and keeps the typed one.
    page.locator(".rail .undo").click()
    edit_dialog(page)
    comment = dialog.get_by_label("Kommentar")
    comment.fill("getippt")
    expect(message).to_have_text(re.compile("Gespeichert$"))
    expect(comment).to_have_value("getippt")
    expect(dialog.get_by_label("Beschreibung")).to_have_value("")
    # So does the save of a dialog left meanwhile.
    dialog.locator(".primary").click()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    edit_dialog(page)
    dialog.get_by_label("Name").fill("Neuer Name")
    expect(comment).to_have_value("getippt")
    expect(dialog.get_by_label("Name")).to_have_value("Neuer Name")
    # What is being saved can no longer be typed into, until it is refused.
    page.route(
        "**/api/details",
        lambda route: route.fulfill(
            status=422, json={"error": {"code": "refused", "text": "Abgelehnt"}}
        ),
        times=1,
    )
    dialog.get_by_label("Name").press("Enter")
    page.keyboard.type("verloren")
    expect(message).to_have_text("Abgelehnt")
    expect(dialog.get_by_label("Name")).to_have_value("Neuer Name")
    expect(dialog.get_by_label("Name")).to_be_focused()
    dialog.locator(".primary").click()
    expect(dialog).to_have_count(0)
    expect(page.locator("h1")).to_have_text("Neuer Name")
    # A link opened during a save waits for it, but not against a dialog in use.
    page.locator(".tab").nth(1).click()
    page.locator(".param input").last.fill("12")
    page.keyboard.press("Enter")
    page.locator(".tab").first.click()
    edit_dialog(page)
    comment.fill("bleibt")
    expect(message).to_have_text(re.compile("Gespeichert$"))
    page.wait_for_timeout(200)
    expect(comment).to_have_value("bleibt")
    page.keyboard.press("Escape")


def typed_details(page: Page, fixture: Fixture) -> None:
    """Neither the search nor leaving the page discards typed text without a question."""
    workshop(page, fixture)
    open_device(page, "Taster Eingang")
    dialog = edit_dialog(page)
    page.keyboard.press("Control+k")
    expect(page.locator("#query")).to_be_focused()
    page.keyboard.press("Control+k")
    expect(page.locator("#query")).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    edit_dialog(page)
    comment = dialog.get_by_label("Kommentar")
    comment.press_sequentially("getippt")
    page.keyboard.press("Control+k")
    expect(dialog.locator(".message")).to_contain_text("nicht gespeichert")
    expect(comment).to_have_value("getippt")
    page.once("dialog", lambda prompt: prompt.dismiss())
    with page.expect_event("dialog", timeout=1700) as pending:
        page.evaluate("setTimeout(()=>location.reload(),10)")
    assert pending.value.type == "beforeunload"
    expect(comment).to_have_value("getippt")
    # The message lies below the dialog, not on its fields.
    comment.press("Control+k")
    box, message = dialog.bounding_box(), dialog.locator(".message").bounding_box()
    assert box and message
    assert message["y"] >= box["y"] + box["height"], (box, message)
    comment.fill("")
    # Blanks around a name are no change: the server drops them.
    revision = fixture.sample.state["revision"]
    dialog.get_by_label("Name").fill(" Taster Eingang  ")
    dialog.locator(".primary").click()
    expect(dialog).to_have_count(0)
    assert fixture.sample.state["revision"] == revision
    page.reload()
    expect(page.locator("h1")).to_be_visible()


def details_retry(page: Page, fixture: Fixture) -> None:
    """One failed refresh of the dialog does not block it for good."""
    workshop(page, fixture)
    open_device(page, "Taster Eingang")
    dialog = edit_dialog(page)
    comment = dialog.get_by_label("Kommentar")
    comment.fill("getippt")
    failures: list[Callable[[Route], None]] = [
        lambda route: route.abort(),
        lambda route: route.fulfill(
            status=423, json={"error": {"code": "busy", "text": "Projekt belegt."}}
        ),
    ]
    for i, fail in enumerate(failures):
        page.route("**/api/devices/4", fail, times=1)
        fixture.sample.details(dict(kind="device", id=4, description=f"Neu {i}"))
        fixture.sample.state["revision"] += 1
        fixture.send("changed")
        expect(dialog.get_by_label("Beschreibung")).to_have_value(f"Neu {i}")
        expect(dialog.locator(".primary")).to_be_enabled()
        expect(comment).to_have_value("getippt")
        expect(page.locator(".work .note").first).to_have_text(f"Neu {i}")
    dialog.locator(".primary").click()
    expect(dialog).to_have_count(0)
    assert texts_of(fixture, "device", 4)["comment"] == "getippt"


def centre(target: Locator) -> tuple[float, float]:
    box = target.bounding_box()
    assert box
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def lift(page: Page, source: Locator) -> None:
    source.scroll_into_view_if_needed()
    x, y = centre(source)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 8, y + 3, steps=3)
    expect(page.locator(".dragging")).to_have_count(1)


def over(page: Page, target: Locator) -> None:
    x, y = centre(target)
    page.mouse.move(x, y, steps=4)
    # Entering an element is one event, being over it the next one.
    page.mouse.move(x + 1, y)


def overview_after_removal(page: Page, fixture: Fixture) -> None:
    """A device vanished while the visible cards were in flight."""
    workshop(page, fixture)
    expect(page.locator(".deviceRow .linkedCount").first).to_have_text("2/4")
    sample = fixture.sample

    def stale(route: Route) -> None:
        assert "4" in route.request.url.split("ids=")[1].split(",")
        room = sample.room_of(4)
        assert room
        room["children"].remove(next(n for n in room["children"] if n["id"] == 4))
        del sample.data["devices"][4]
        sample.state["revision"] += 1
        route.fulfill(
            status=404, json={"error": {"code": "not_found", "text": "Fehlt"}}
        )

    page.route("**/api/cards?ids=*", stale, times=1)
    with page.expect_response("**/api/cards?ids=*") as batch:
        node(page, "Wohnhaus").click()
    assert batch.value.status == 404
    counts = page.locator(".deviceRow .linkedCount")
    expect(counts.first).to_have_text("—")
    fixture.send("changed")
    expect(page.locator(".hero .summary")).to_have_text("Gebäude · 12 Geräte")
    expect(page.locator(".deviceRow").first).to_contain_text("Koppler")
    expect(counts.first).to_have_text("0/0")
    expect(counts.nth(1)).to_have_text("2/4")


def large_overview(page: Page, fixture: Fixture) -> None:
    sample = fixture.sample
    sample.state.update(language="de")
    sample.open("Campus.knxproj", False)
    floor = sample.data["spaces"][0]["children"][0]
    floor["children"].append(sample.data["unplaced"].pop())
    page.goto(fixture.url)
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    page.get_by_label("Liste", exact=True).click()
    expect(page.locator(".deviceRow").first).to_be_visible()
    work = page.locator(".work")
    rows = work.locator(".deviceRow")
    requested: list[str] = []

    def record(request: Request) -> None:
        if "/api/cards?ids=" in request.url:
            requested.extend(request.url.split("ids=")[1].split(","))

    page.on("request", record)
    try:
        start = time.perf_counter()
        node(page, "Wohnhaus").click()
        expect(work.locator(".summary")).to_have_text("Gebäude · 300 Geräte")
        expect(rows.first.locator(".modelName")).not_to_be_empty()
        elapsed = round((time.perf_counter() - start) * 1000)
        print(
            "300 devices, building click to first product (ms)",
            elapsed,
            len(requested),
            "requested",
        )
        assert 0 < len(requested) < 32
        assert rows.count() < 32
        expect(rows.first).not_to_contain_text("undefined")
        expect(rows.first).not_to_contain_text("false")
        work.evaluate("e => e.scrollTop = 8500")
        expect(rows.first).to_contain_text("Gerät")
        rows.nth(5).locator(".deviceInfo").click()
        expect(page.locator("h1")).to_contain_text("Gerät")
        page.get_by_label("Zurück", exact=True).first.click()
        expect(work).to_have_js_property("scrollTop", 8500)
        expect(rows.nth(5).locator(".deviceInfo")).to_be_focused()
        with page.expect_response("**/api/spaces/1?cards=0"):
            fixture.send("changed")
        expect(rows.nth(5).locator(".modelName")).not_to_be_empty()
        expect(work).to_have_js_property("scrollTop", 8500)
        expect(rows.nth(5).locator(".deviceInfo")).to_be_focused()
        toggle = work.get_by_role("button", name="Steuerung")
        toggle.scroll_into_view_if_needed()
        start = time.perf_counter()
        toggle.click()
        expect(work.locator(".reach").first).to_be_visible()
        print(
            "300 devices, opening controls (ms)",
            round((time.perf_counter() - start) * 1000),
        )
        assert work.locator(".reach").count() < 32
        toggle.click()
        expect(toggle).to_have_attribute("aria-expanded", "false")
    finally:
        page.remove_listener("request", record)


def device_headings(page: Page, fixture: Fixture) -> None:
    for language, heading in (("de", "Funktionen"), ("en", "Functions")):
        fixture.sample.state.update(language=language)
        fixture.sample.open("Haus.xknx", False)
        page.goto(fixture.url)
        for name in ("Taster Eingang", "Schaltaktor"):
            node(page, name).click()
            expect(page.locator("h1")).to_have_text(name)
            expect(
                page.get_by_role("heading", name=heading, exact=True)
            ).to_be_visible()


def remove_space(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    mobile = theme.startswith("mobile")
    en = theme.endswith("dark")
    fixture.sample.state.update(language="en" if en else "de")
    fixture.sample.open("Haus.xknx", False)
    floor = fixture.sample.data["spaces"][0]["children"][0]
    floor["children"].insert(0, space_node(88, "Flur", "Corridor"))
    floor["children"][1]["children"].extend(
        [
            space_node(89, "A", "DistributionBoard"),
            space_node(90, "B", "DistributionBoard"),
        ]
    )
    page.goto(fixture.url)
    dialog = page.locator("dialog[open]")

    def tree() -> None:
        if mobile:
            page.locator(".tabs .mobile").first.click()
        expect(node(page, "Flur")).to_be_visible()

    tree()
    node(page, "Flur").press("Delete")
    expect(dialog.locator("strong")).to_have_text("Flur")
    screen(page, shots, theme, "remove-empty")
    page.keyboard.press("Escape")
    node(page, "Erdgeschoss").click()
    expect(page.locator("h1")).to_have_text("Erdgeschoss")
    if theme == "light":
        split(page)
        node(page, "Wohnzimmer").first.click()
    page.locator(".spaceActions [aria-haspopup]").first.click()
    page.get_by_role("menuitem").click()
    expect(dialog).to_contain_text(
        "4 spaces and 2 cabinets will be removed."
        if en
        else "4 Bereiche und 2 Schaltschränke werden entfernt."
    )
    expect(dialog).to_contain_text("5 devices" if en else "5 Geräte")
    screen(page, shots, theme, "remove-tree")
    page.keyboard.press("Enter")
    expect(dialog).to_have_count(0)
    page.locator(".spaceActions [aria-haspopup]").first.click()
    page.get_by_role("menuitem").click()
    with page.expect_response("**/api/spaces/2/remove"):
        dialog.locator(".primary").dblclick()
    expect(page.locator("h1").first).to_have_text("Wohnhaus")
    if theme == "light":
        expect(page.locator("h1").last).to_have_text("Wohnhaus")
    assert len(fixture.sample.data["unplaced"]) >= 5
    with page.expect_response("**/api/undo"):
        page.keyboard.press("Control+z")
    tree()
    node(page, "Wohnhaus").press("Delete")
    dialog.locator(".primary").click()
    expect(page.locator(".work h2").first).to_have_text("Haus")


def add_element(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    mobile = theme.startswith("mobile")
    en = theme.endswith("dark")
    fixture.sample.state.update(language="en" if en else "de")
    side = page.locator(".side")
    trigger = side.get_by_label("Add Element" if en else "Element hinzufügen")
    items = page.get_by_role("menuitem")
    dialog = page.locator("dialog[open]")

    def show() -> None:
        if mobile and not side.is_visible():
            page.locator(".tabs").get_by_label(
                "Building" if en else "Gebäude", exact=True
            ).click()
        expect(trigger).to_be_visible()

    fixture.sample.open("First.xknx", False)
    page.goto(fixture.url)
    show()
    new = "New Project" if en else "Neues Projekt"
    expect(side.get_by_label(new)).to_have_count(0)
    page.locator(".project" if mobile else ".logo").click()
    page.locator(".start").get_by_label(new).click()
    dialog.get_by_label("Name").fill("Empty")
    dialog.locator(".primary").click()
    expect(page.locator(".work h2").first).to_have_text("Empty")
    show()
    trigger.press("Enter")
    expect(items.nth(1)).to_be_disabled()
    expect(items.nth(2)).to_be_disabled()
    items.first.press("ArrowDown")
    expect(items.last).to_be_focused()
    items.last.press("Enter")
    expect(page.locator(".catalog")).to_be_visible()
    if mobile:
        expect(side).to_be_hidden()
    fixture.sample.open("Haus.xknx", False)
    room = fixture.sample.room_of(4)
    assert room
    room["children"].insert(0, space_node(88, "Schrank", "DistributionBoard"))
    page.goto(fixture.url)
    show()
    trigger.press("Space")
    expect(items).to_have_count(4)
    expect(items).to_have_text(
        ["Building…", "Space…", "Cabinet…", "Device…"]
        if en
        else ["Gebäude …", "Bereich …", "Schaltschrank …", "Gerät …"]
    )
    expect(page.get_by_role("menu")).to_be_in_viewport(ratio=1)
    expect(items.first).to_be_focused()
    screen(page, shots, theme, "add-element")
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    if theme == "light":
        split(page)
        page.locator(".pane").last.locator("h1").click()
    for name, parent in [
        ("Wohnhaus", 1),
        ("Erdgeschoss", 2),
        ("Wohnzimmer", 3),
        ("Schrank", 3),
        ("Taster Eingang", 3),
    ]:
        show()
        node(page, name).first.click()
        expect(page.locator(".pane").last.locator("h1")).to_have_text(name)
        show()
        trigger.click()
        items.first.click()
        expect(dialog.locator("select")).to_have_count(0)
        page.keyboard.press("Escape")
        trigger.press("Enter")
        items.first.press("ArrowDown")
        items.nth(1).press("Enter")
        kind, location = dialog.locator("select").all()
        expect(kind).to_have_value("Room")
        expect(kind.locator("option")).to_have_count(5)
        expect(kind.locator("[value=DistributionBoard]")).to_have_count(0)
        expect(location).to_have_value(str(min(parent, 2)))
        expect(location.locator("option")).to_have_count(2)
        kind.select_option("Stairway")
        expect(location.locator("option")).to_have_count(1)
        expect(location).to_have_value("1")
        page.keyboard.press("Escape")
        trigger.click()
        items.nth(2).click()
        expect(dialog.locator("select")).to_have_value("3")
        expect(dialog.locator("option")).to_have_count(2)
        if name == "Schrank":
            screen(page, shots, theme, "add-cabinet")
        page.keyboard.press("Escape")
        trigger.click()
        items.last.click()
        expect(page.locator(".pane").last.locator(".catalog")).to_be_visible()
        if mobile:
            expect(side).to_be_hidden()
        if parent == 3:
            expect(page.locator(".catalog")).to_contain_text(
                "Schrank" if name == "Schrank" else "Wohnzimmer"
            )


def menu_during_navigation(page: Page, fixture: Fixture) -> None:
    """The other pane finishes loading while the menu is in use."""
    held: list[Route] = []
    for device in (False, True):
        workshop(page, fixture)
        if device:
            page.locator(".deviceInfo, .face").first.click()
        else:
            node(page, "Erdgeschoss").click()
        name = "Taster Eingang" if device else "Erdgeschoss"
        expect(page.locator("h1")).to_have_text(name)
        split(page)
        left, right = page.locator(".pane").all()
        expect(right.locator("h1")).to_have_text(name)
        path = "**/spaces/3?cards=0"
        page.route(path, lambda r: held.append(r), times=1)
        with page.expect_request(path):
            node(page, "Wohnzimmer").first.click()
        trigger = left.get_by_label("Weitere Aktionen")
        trigger.click()
        remove = page.get_by_role("menuitem", name="Entfernen …")
        remove.focus()
        held.pop().continue_()
        expect(right.locator("h1")).to_have_text("Wohnzimmer")
        expect(remove).to_be_focused()
        check_menu(page, trigger)
        remove.press("Enter")
        expect(page.locator("dialog[open] strong")).to_have_text(name)
        page.keyboard.press("Escape")
        expect(trigger).to_be_focused()


def menu_during_refresh(page: Page, fixture: Fixture) -> None:
    """Refresh the tree and both kinds of pane without losing a menu or its target."""
    workshop(page, fixture)
    room = fixture.sample.room_of(4)
    assert room
    trigger = page.locator(".side").get_by_label("Element hinzufügen")
    trigger.press("Enter")
    space = page.get_by_role("menuitem", name="Bereich …")
    space.focus()
    room["name"] = "Salon"
    fixture.send("changed")
    expect(node(page, "Salon")).to_be_visible()
    expect(space).to_be_focused()
    space.press("Enter")
    expect(page.locator("dialog[open] select").last).to_have_value("2")
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()

    more = page.get_by_label("Weitere Aktionen")
    more.click()
    room["children"].insert(0, space_node(88, "Schrank", "DistributionBoard"))
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(node(page, "Schrank")).to_be_visible()
    remove = page.get_by_role("menuitem", name="Entfernen …")
    expect(remove).to_be_focused()
    remove.click()
    expect(page.locator("dialog[open]")).to_contain_text(
        "1 Bereich und 1 Schaltschrank werden entfernt."
    )
    page.keyboard.press("Escape")

    card = fixture.sample.data["devices"][4]["card"]
    card["loaded"] = False
    node(page, "Taster Eingang").first.click()
    expect(page.locator("h1")).to_have_text("Taster Eingang")
    more.click()
    copy = page.get_by_role("menuitem", name="Kopieren …")
    expect(copy).to_have_count(0)
    expect(remove).to_be_focused()
    card["loaded"] = True
    fixture.send("changed")
    expect(copy).to_be_visible()
    expect(remove).to_be_focused()
    fixture.sample.reply("devices/4/remove", {}, {})
    fixture.send("changed")
    expect(page.locator("h1")).to_have_text("Salon")
    expect(page.get_by_role("menu")).to_have_count(0)

    for button, removed, parent in [(more, 3, "Erdgeschoss"), (trigger, 2, "Wohnhaus")]:
        button.click()
        expect(page.get_by_role("menu")).to_be_visible()
        fixture.sample.reply(f"spaces/{removed}/remove", {}, {})
        fixture.send("changed")
        expect(page.locator("h1")).to_have_text(parent)
        expect(page.get_by_role("menu")).to_have_count(0)


def menu_after_scroll(page: Page, fixture: Fixture) -> None:
    size = page.viewport_size
    assert size
    page.set_viewport_size(dict(width=390, height=360))
    try:
        workshop(page, fixture)
        trigger = page.locator(".spaceActions [aria-haspopup]")
        # Scrolling before opening queues a scroll event for the next frame.
        trigger.evaluate("""b => {
            const work = b.closest(".work")
            work.scrollTop = 30
            b.click()
            return new Promise(resolve => requestAnimationFrame(() => resolve()))
        }""")
        work = page.locator(".work")
        expect(work).to_have_js_property("scrollTop", 30)
        expect(page.get_by_role("menuitem")).to_be_focused()
        work.evaluate("e => e.scrollTop += 30")
        expect(page.get_by_role("menu")).to_have_count(0)
    finally:
        page.set_viewport_size(size)


def check_menu(page: Page, trigger: Locator, *, above: bool = False) -> None:
    menu = page.get_by_role("menu")
    expect(menu).to_be_in_viewport(ratio=1)
    expect(trigger).to_have_attribute("aria-expanded", "true")
    # A redraw can replace the trigger between locator resolution and measurement.
    # Read the open menu and its current anchor in the same frame.
    a, b = menu.evaluate("""m => [m.ariaLabelledByElements[0], m].map(
        e => e.getBoundingClientRect().toJSON()
    )""")
    assert abs(a["x"] + a["width"] - b["x"] - b["width"]) < 1
    gap = a["y"] - b["y"] - b["height"] if above else b["y"] - a["y"] - a["height"]
    assert 0 <= gap <= 6, (a, b)


def device_actions(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    mobile = theme.startswith("mobile")
    en = theme.endswith("dark")
    fixture.sample.state.update(language="en" if en else "de")
    fixture.sample.open("Haus.xknx", False)
    device = fixture.sample.data["devices"][4]
    device["same_count"] = 5
    label = "More Actions" if en else "Weitere Aktionen"
    copy = "Copy…" if en else "Kopieren …"
    remove = "Remove…" if en else "Entfernen …"
    dialog = page.locator("dialog[open]")
    page.goto(fixture.url)
    page.locator(".deviceInfo, .face").first.click()
    heading = page.locator(".work .heading").first
    buttons = heading.get_by_role("button")
    more = heading.get_by_label(label)
    expect(more).to_have_attribute("title", label)
    expect(buttons).to_have_text(
        ["Parameters", "Connect", ""] if en else ["Parameter", "Verbinden", ""]
    )
    assert buttons.evaluate_all(
        "bs => new Set(bs.map(b => Math.round(b.offsetTop + b.offsetHeight / 2))).size === 1"
    )
    same = page.get_by_role(
        "button", name="5 matching devices" if en else "5 gleiche Geräte"
    )
    expect(same.locator("small")).to_have_text(
        "Compare settings and change them together"
        if en
        else "Einstellungen vergleichen und gemeinsam ändern"
    )
    expect(page.locator(".deviceActions + .hint button")).to_have_count(0)
    expect(page.locator(".work .line").first).to_be_in_viewport()
    if mobile:
        assert same.evaluate("e => e.offsetHeight >= 44")
    screen(page, shots, theme, "device-more")
    viewport = page.viewport_size
    assert viewport
    if mobile:
        page.set_viewport_size(dict(viewport, width=390))
    menu = page.get_by_role("menu")
    expect(more).to_have_attribute("aria-haspopup", "menu")
    more.press("Space")
    check_menu(page, more)
    first = page.get_by_role("menuitem", name=copy)
    last = page.get_by_role("menuitem", name=remove)
    expect(first).to_be_focused()
    first.press("ArrowDown")
    expect(last).to_be_focused()
    last.press("ArrowUp")
    expect(first).to_be_focused()
    first.press("End")
    expect(last).to_be_focused()
    last.press("Home")
    expect(first).to_be_focused()
    screen(page, shots, theme, "device-menu")
    page.keyboard.press("Escape")
    expect(more).to_be_focused()
    more.press("Enter")
    first.press("Enter")
    expect(dialog.get_by_role("spinbutton")).to_be_visible()
    page.keyboard.press("Escape")
    expect(more).to_be_focused()
    more.click()
    expect(last).to_be_visible()
    page.mouse.click(2, 2)
    expect(menu).to_have_count(0)
    expect(more).to_have_attribute("aria-expanded", "false")
    more.click()
    more.click()
    expect(menu).to_have_count(0)
    more.press("Enter")
    first.press("Tab")
    expect(menu).to_have_count(0)
    more.click()
    with page.expect_response("**/api/devices/4"):
        fixture.send("changed")
    page.wait_for_timeout(100)
    check_menu(page, more)
    device["card"]["name"] = "Refresh"
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator("h1")).to_have_text("Refresh")
    expect(menu).to_have_count(0)
    more.click()
    page.set_viewport_size(dict(width=360, height=320))
    expect(menu).to_have_count(0)
    more.click()
    check_menu(page, more, above=True)
    page.locator(".work").evaluate("e => e.scrollTop += 30")
    expect(menu).to_have_count(0)
    page.set_viewport_size(viewport)
    if theme == "light":
        split(page)
        left = page.locator(".pane").first.get_by_label(label)
        left.click()
        check_menu(page, left)
        screen(page, shots, theme, "menu-split")
        page.keyboard.press("Control+k")
        expect(dialog).to_be_visible()
        expect(menu).to_have_count(0)
        page.keyboard.press("Escape")
        page.evaluate("localStorage.removeItem('concept-split')")

    device.update(points=[], pages=[])
    device["card"].update(points=0, linked_points=0)
    for loaded in (True, False):
        device["same_count"] = 1 if loaded else 5
        device["card"].update(
            loaded=loaded, problem=None if loaded else "Produktdaten fehlen"
        )
        page.goto(fixture.url)
        page.locator(".deviceInfo, .face").first.click()
        expect(buttons).to_have_count(1)
        expect(page.locator(".compareDevices")).to_have_count(0 if loaded else 1)
        more.click()
        expect(first).to_have_count(int(loaded))
        expect(last).to_be_visible()
        last.click()
        expect(dialog.locator("#popTitle")).to_have_text(
            "Remove Device?" if en else "Gerät entfernen?"
        )
        page.keyboard.press("Escape")
        expect(more).to_be_focused()


def space_pages(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    """One layout and two shared preferences, including spaces without devices."""
    sample = fixture.sample
    requests: list[str] = []

    def record(request: Request) -> None:
        if "/api/points?" in request.url:
            requests.append(request.url)

    page.on("request", record)
    for en in (False, True):
        sample.state.update(language="en" if en else "de")
        sample.open("Haus.xknx", False)
        house = sample.data["spaces"][0]
        floor = house["children"][0]
        living = floor["children"][0]
        cabinet = space_node(
            90, "Schrank", "DistributionBoard", living["children"].pop(0)
        )
        living["children"].append(cabinet)
        floor["children"].extend(
            [
                space_node(91, "Leer", "Room"),
                space_node(92, "Gang", "Corridor"),
            ]
        )
        house["children"] = [
            space_node(
                93, "West", "BuildingPart", floor, space_node(94, "Treppe", "Stairway")
            )
        ]
        page.goto(fixture.url)
        work = page.locator(".work")
        control = "Controls" if en else "Steuerung"
        devices = "Devices" if en else "Geräte"
        add = "Add Device…" if en else "Gerät hinzufügen …"
        cabinet = "Add Cabinet…" if en else "Schaltschrank hinzufügen …"
        child = "Add Space…" if en else "Bereich hinzufügen …"
        switch = ["Cards", "List"] if en else ["Karten", "Liste"]
        toggle = work.get_by_role("button", name=control)
        requests.clear()

        def building(en: bool = en, work: Locator = work) -> None:
            if theme.startswith("mobile"):
                page.get_by_label(
                    "Building" if en else "Gebäude", exact=True
                ).last.click()
            node(page, "Wohnhaus").click()
            expect(work.locator("h1")).to_have_text("Wohnhaus")

        building()
        for name, kind, total, actions, shot in [
            ("Wohnhaus", "Building" if en else "Gebäude", 5, [child], "building"),
            ("West", "Building Part" if en else "Gebäudeteil", 5, [child], "part"),
            ("Erdgeschoss", "Floor" if en else "Stockwerk", 5, [child], "floor"),
            ("Wohnzimmer", "Room" if en else "Raum", 3, [add, cabinet], "room"),
            ("Schrank", "Cabinet" if en else "Schaltschrank", 1, [add], "cabinet"),
            ("Küche", "Room" if en else "Raum", 2, [add, cabinet], "kitchen"),
            ("Leer", "Room" if en else "Raum", 0, [add, cabinet], "empty"),
            ("Gang", "Corridor" if en else "Flur", 0, [add, cabinet], "corridor"),
            (
                "Treppe",
                "Stairway" if en else "Treppenhaus",
                0,
                [add, cabinet],
                "stairs",
            ),
        ]:
            if name != "Wohnhaus":
                building()
                if name in ("Leer", "Gang", "Treppe"):
                    work.evaluate("e => e.scrollTop = e.scrollHeight")
                work.locator(".roomHeading .clip").filter(
                    has_text=re.compile(name + "$")
                ).click()
            expect(work.locator("h1")).to_have_text(name)
            noun = ("Device" if en else "Gerät") if total == 1 else devices
            expect(work.locator(".summary")).to_have_text(f"{kind} · {total} {noun}")
            expect(work.locator(".hero .crumb")).not_to_be_empty()
            expect(work.locator(".hero .sq")).to_be_visible()
            assert work.locator(".spaceActions button").evaluate_all(
                "buttons => buttons.map(b => b.ariaLabel)"
            ) == actions + (switch if total else []) + [
                "More Actions" if en else "Weitere Aktionen"
            ]
            expect(work.get_by_label(add, exact=True)).to_have_count(
                int(add in actions)
            )
            expect(work.locator("h2")).to_have_text(
                [devices, control] if total else [devices]
            )
            if total:
                expect(work.locator(".deviceRow").first).to_be_visible()
                expect(toggle).to_have_attribute("aria-expanded", "false")
                expect(
                    work.get_by_role(
                        "button", name="Check Project" if en else "Projekt prüfen"
                    )
                ).to_be_visible()
            else:
                expect(work.locator(".deviceRow")).to_have_count(0)
                expect(
                    work.get_by_text("No devices yet" if en else "Noch keine Geräte")
                ).to_have_count(1)
            if name == "Wohnzimmer":
                expect(
                    work.locator(".deviceRow, .roomHeading").nth(2)
                ).to_have_accessible_name(f"Schrank · 1 {'Device' if en else 'Gerät'}")
            screen(page, shots, theme, shot + ("-en" if en else "-de"))

        assert not requests
        building()
        toggle.click()
        expect(work.locator(".reach").first).to_contain_text("Taster Eingang")
        assert requests[-1].endswith("side=control&space=1")
        work.get_by_label(switch[0], exact=True).click()
        expect(work.locator(".product").first).to_be_visible()
        work.locator(".roomHeading").filter(has_text="Schrank").click()
        expect(work.locator(".product")).to_have_count(1)
        expect(toggle).to_have_attribute("aria-expanded", "true")
        expect(work.locator(".reach").first).to_contain_text("Taster Eingang")
        page.reload()
        expect(work.locator(".product").first).to_be_visible()
        expect(toggle).to_have_attribute("aria-expanded", "true")
        toggle.click()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        work.get_by_label(switch[1], exact=True).click()
        expect(work.locator(".deviceRow").first).to_be_visible()
    page.remove_listener("request", record)


def nested_overview(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    floor = fixture.sample.data["spaces"][0]["children"][0]
    living, kitchen = floor["children"]
    cabinet = dict(kitchen, id=90, type="DistributionBoard", name="Schrank")
    cabinet["children"] = [living["children"].pop(0)]
    living["children"].insert(0, cabinet)
    page.reload()
    rows = page.locator(".deviceRow")
    expect(rows.first).to_contain_text("Koppler")
    expect(rows.last).to_contain_text("Taster Eingang")
    expect(page.locator(".roomHeading")).to_have_accessible_name("Schrank · 1 Gerät")
    expect(page.locator(".reach")).to_have_count(0)
    expect(page.get_by_label("Gerät hinzufügen …", exact=True)).to_be_visible()
    rows.last.drag_to(page.locator(".room .node").filter(has_text="Küche"))
    expect(page.locator(".summary")).to_have_text("Raum · 10 Geräte")
    expect(page.locator(".roomHeading")).to_have_accessible_name("Schrank · 0 Geräte")
    page.locator(".rail .undo").click()
    expect(page.locator(".summary")).to_have_text("Raum · 11 Geräte")
    expect(rows.last).to_contain_text("Taster Eingang")


def space_overview(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    workshop(page, fixture)
    mobile = theme.startswith("mobile")
    floor = fixture.sample.data["spaces"][0]["children"][0]
    living, kitchen = floor["children"]
    living["children"][0].update(description="Eingang links", device_class="button")
    living["children"][1].update(is_rail_mounted=True, device_class="system")
    living["children"][2].update(description="Taster Sofa links")
    floor["children"].append(dict(kitchen, id=90, name="Leer", children=[]))
    page.reload()

    def visit(name: str) -> None:
        if mobile:
            page.get_by_label("Gebäude", exact=True).last.click()
        node(page, name).click()
        expect(page.locator("h1")).to_have_text(name)

    visit("Erdgeschoss")
    expect(page.locator(".hero .summary")).to_have_text("Stockwerk · 13 Geräte")
    headings = page.locator(".roomHeading")
    rows = page.locator(".deviceRow")
    expect(headings.first).to_have_accessible_name("Wohnzimmer · 11 Geräte")
    expect(rows.first.locator("b")).to_have_text("Eingang links Taster Eingang")
    expect(rows.first).to_contain_text("Tastsensor 4-fach")
    expect(rows.nth(1)).to_contain_text("REG")
    expect(rows.nth(2).locator("b")).to_have_text("Taster Sofa links")
    expect(rows.first.locator("b")).to_have_css("text-overflow", "ellipsis")
    if theme == "light":
        page.locator(".rail").get_by_label("Darstellung").click()
        description = page.get_by_role("checkbox", name="Beschreibung")
        description.uncheck()
        expect(rows.first.locator("b")).to_have_text("Taster Eingang")
        expect(rows.first.locator(".deviceInfo")).to_have_attribute(
            "title",
            re.compile(r"1.1.12 .*Eingang links .*Taster Eingang .*Tastsensor 4-fach"),
        )
        description.check()
        page.keyboard.press("Escape")
        expect(rows.first.locator("b")).to_have_text("Eingang links Taster Eingang")
    expect(rows.first).to_have_css("height", "64px" if mobile else "44px")
    assert page.get_by_label("Karten", exact=True).evaluate(
        "b => b.offsetTop === b.parentElement.lastElementChild.offsetTop"
    )
    screen(page, shots, theme, "floor-list")
    page.get_by_label("Karten", exact=True).click()
    expect(page.locator(".product .description").first).to_contain_text("belegt")
    screen(page, shots, theme, "floor-cards")
    visit("Wohnhaus")
    expect(headings.first).to_have_accessible_name("Erdgeschoss · 13 Geräte")
    expect(page.locator(".product .description").first).to_contain_text("belegt")
    screen(page, shots, theme, "building-cards")
    page.get_by_label("Liste", exact=True).click()
    expect(rows.first).to_contain_text("Tastsensor 4-fach")
    screen(page, shots, theme, "building-list")
    if not mobile:
        page.locator(".work").evaluate("e => e.scrollTop = 160")
        expect(rows).to_have_count(13)
        expect(headings.locator(".clip")).to_have_text(
            [
                "Erdgeschoss",
                "Erdgeschoss \u203a Wohnzimmer",
                "Erdgeschoss \u203a Küche",
                "Erdgeschoss \u203a Leer",
            ]
        )
        expect(page.locator(".reach")).to_have_count(0)
    headings.nth(1).click()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    expect(rows.first).to_have_css("height", "64px" if mobile else "44px")
    page.get_by_label("Zurück", exact=True).first.click()
    expect(headings.first).to_have_accessible_name("Erdgeschoss · 13 Geräte")
    page.get_by_label("Karten", exact=True).click()
    expect(page.locator(".product .description").first).to_contain_text("belegt")
    if not mobile:
        split(page)
        page.locator(".pane.current").get_by_label("Liste", exact=True).click()
        expect(rows.first).to_contain_text("Tastsensor 4-fach")
        screen(page, shots, theme, "overview-split")
        if theme == "light":
            overview = page.locator(".pane").first
            page.locator(".pane.current .deviceInfo").first.click()
            expect(page.locator(".side .highlight")).to_contain_text("Taster Eingang")
            page.locator(".pane.current").get_by_label("Weitere Aktionen").click()
            page.get_by_label("Entfernen …").click()
            page.locator("dialog[open] .primary").click()
            expect(overview.locator(".summary")).to_have_text("Gebäude · 12 Geräte")
            page.locator(".rail .undo").click()
            expect(overview.locator(".summary")).to_have_text("Gebäude · 13 Geräte")

    else:
        page.get_by_label("Liste", exact=True).click()


def building_tree(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    floor = fixture.sample.data["spaces"][0]["children"][0]
    building = fixture.sample.data["spaces"][0]
    building["children"] = [
        dict(floor, id=90, type="BuildingPart", name="West", children=[floor])
    ]
    living = floor["children"][0]
    living["children"][0].update(
        description="Flur links", product="Taster Eingang Plus"
    )
    living["children"][1].update(description="EG", product="Regler REG")
    living["children"][2].update(description="Bad", product="Badüberwachung Badlüfter")
    living["children"][3].update(description="Bei 1.1.20", product="Schaltaktor")
    kinds = (
        "button",
        "system",
        "button",
        "switch",
        "presence",
        "weather",
        "climate",
        "unknown",
        "blind",
        "dimmer",
        "unknown",
    )
    for device, kind in zip(living["children"], kinds, strict=True):
        device["device_class"] = kind
        device["is_rail_mounted"] = kind in {"system", "switch", "blind", "dimmer"}
        fixture.sample.data["devices"][device["id"]]["card"]["device_class"] = kind
    page.reload()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    mobile = theme.startswith("mobile")
    if mobile:
        page.get_by_label("Gebäude", exact=True).last.click()
    count = sum(len(room["children"]) for room in floor["children"])
    expect(node(page, "Erdgeschoss")).to_have_accessible_name(
        f"Erdgeschoss · {count} Geräte"
    )
    expect(page.locator(".level .node")).to_have_text(
        ["Wohnhaus", "West", f"Erdgeschoss{count}"]
    )
    expect(page.locator(".room.highlight .node")).to_have_attribute(
        "title", "Wohnzimmer"
    )
    expect(node(page, "Wohnzimmer")).to_have_accessible_name(
        f"Wohnzimmer · {len(living['children'])} Geräte"
    )
    leaf = node(page, "Flur links")
    expect(leaf).to_have_attribute("title", "1.1.12 Flur links Taster Eingang Plus")
    expect(node(page, "Koppler")).to_have_attribute(
        "title", "1.2.16 EG Koppler Regler REG"
    )
    expect(node(page, "Taster Sofa")).to_have_attribute(
        "title", "1.1.13 Bad Taster Sofa Badüberwachung Badlüfter"
    )
    expect(node(page, "Schaltaktor")).to_have_attribute(
        "title", "1.1.20 Bei 1.1.20 Schaltaktor"
    )
    height = "44px" if mobile else "34px"
    expect(leaf).to_have_css("height", height)
    expect(node(page, "Wohnzimmer")).to_have_css("height", height)
    expect(page.locator(".side select option")).to_have_text(
        ["Alle Geräte", "Nur REG", "Nur Raumgeräte"]
    )
    for selector in (".branch", ".node", ".branch .sq"):
        expect(page.locator(".tree.scroll " + selector).first).to_have_css(
            "border-radius", "0px"
        )
    assert page.locator(".tree.scroll").evaluate(
        "e => e.querySelector('.branch').getBoundingClientRect().left"
        " === e.closest('.side').getBoundingClientRect().left"
    )
    assert page.locator(".tree .leaf .node svg").evaluate_all(
        "icons => new Set(icons.map(i => getComputedStyle(i).color)).size === 1"
    )
    screen(page, shots, theme, "building")
    edge = page.get_by_role("separator", name="Gebäudestruktur")
    if mobile:
        expect(edge).to_have_count(0)
        return
    box = edge.bounding_box()
    assert box
    initial = int(edge.get_attribute("aria-valuenow") or 0)
    page.mouse.move(box["x"] + 3, box["y"] + 100)
    page.mouse.down()
    page.mouse.move(box["x"] + 103, box["y"] + 100, steps=5)
    page.mouse.up()
    expect(edge).to_have_attribute("aria-valuenow", str(initial + 100))
    edge.press("ArrowRight")
    page.reload()
    expect(edge).to_have_attribute("aria-valuenow", str(initial + 116))
    edge.dblclick()
    expect(edge).to_have_attribute("aria-valuenow", str(initial))
    page.locator(".rail").get_by_label("Darstellung").click()
    checks = page.locator("dialog").get_by_role("checkbox")
    for i in [0, 1, 3]:
        checks.nth(i).press("Space")
    expect(checks.nth(2)).to_be_disabled()
    page.keyboard.press("Escape")
    page.reload()
    expect(node(page, "Taster Eingang")).to_have_attribute("title", "Taster Eingang")
    page.locator(".rail").get_by_label("Darstellung").click()
    for i in [0, 1, 3]:
        checks.nth(i).check()
    page.keyboard.press("Escape")


def long_tree(page: Page, fixture: Fixture) -> Locator:
    workshop(page, fixture)
    room = fixture.sample.data["spaces"][0]["children"][0]["children"][0]
    for i in range(20, 42):
        fixture.sample.device(room, i, f"Reihe {i}", f"1.3.{i}", [])
    page.reload()
    return page.locator(".tree.scroll")


def tree_click_position(page: Page, fixture: Fixture) -> None:
    listed = long_tree(page, fixture)
    node(page, "Taster Sofa").click()
    expect(page.locator("h1")).to_have_text("Taster Sofa")
    expect(listed).to_have_js_property("scrollTop", 0)


def tree_tab_position(page: Page, fixture: Fixture) -> None:
    listed = long_tree(page, fixture)
    node(page, "Taster Eingang").click()
    expect(page.locator("h1")).to_have_text("Taster Eingang")
    listed.evaluate("e => e.scrollTop = 0")
    listed.hover()
    page.mouse.wheel(0, 340)
    expect(listed).to_have_js_property("scrollTop", 340)
    page.locator(".tab").nth(1).click()
    expect(page.locator(".param input")).to_have_count(2)
    expect(listed).to_have_js_property("scrollTop", 340)


def tree_resize_refresh(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    edge = page.get_by_role("separator", name="Gebäudestruktur")
    width = int(edge.get_attribute("aria-valuenow") or 0)
    x, y = centre(edge)
    page.mouse.move(x, y)
    page.mouse.down()
    try:
        page.mouse.move(x + 40, y, steps=4)
        fixture.sample.data["spaces"][0]["name"] = "Villa"
        fixture.send("changed")
        expect(node(page, "Villa")).to_be_visible()
        page.mouse.move(x + 120, y, steps=4)
    finally:
        page.mouse.up()
    expect(edge).to_have_attribute("aria-valuenow", str(width + 120))
    page.reload()
    expect(edge).to_have_attribute("aria-valuenow", str(width + 120))
    edge.dblclick()


def tree_resize_shortcuts(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    node(page, "Taster Eingang").click()
    expect(page.locator("h1")).to_have_text("Taster Eingang")
    edge = page.get_by_role("separator", name="Gebäudestruktur")
    width = edge.get_attribute("aria-valuenow")
    assert width
    for key in ["Control+ArrowRight", "Meta+ArrowRight", "Alt+ArrowLeft"]:
        edge.press(key)
        expect(edge).to_have_attribute("aria-valuenow", width)
    expect(page.locator("h1")).to_have_text("Wohnzimmer")


def tree_badges(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    expect(page.locator(".side select")).to_have_count(0)
    floor = fixture.sample.data["spaces"][0]["children"][0]
    devices = floor["children"][0]["children"]
    devices[0].update(is_rail_mounted=False, device_class="unknown")
    fixture.sample.data["devices"][4]["card"]["device_class"] = "button"
    next(d for d in devices if d["id"] == 6).update(is_rail_mounted=True)
    page.reload()
    expect(node(page, "Schaltaktor").locator(".railmark")).to_have_text("REG")
    expect(node(page, "Taster Eingang").locator(".railmark")).to_have_count(0)
    mode = page.locator(".side select")
    mode.select_option("rail")
    expect(node(page, "Taster Eingang")).to_have_count(0)
    expect(node(page, "Schaltaktor")).to_be_visible()
    expect(node(page, "Taster Sofa")).to_be_visible()
    mode.select_option("room")
    expect(node(page, "Taster Eingang")).to_be_visible()
    expect(node(page, "Schaltaktor")).to_have_count(0)
    expect(node(page, "Taster Sofa")).to_be_visible()
    mode.select_option("all")
    expect(node(page, "Schaltaktor")).to_be_visible()
    expect(node(page, "Taster Eingang").locator(".device-button")).to_be_visible()
    expect(
        page.locator(".deviceRow .device-button, .product .device-button").first
    ).to_be_visible()
    fixture.sample.state.update(language="en")
    page.reload()
    expect(mode.locator("option")).to_have_text(
        ["All devices", "DIN rail devices only", "Room devices only"]
    )


def tree_drag(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    sample = fixture.sample
    zone = page.locator(".dropzone")
    kitchen = page.locator(".tree .branch").filter(has_text=re.compile("^Küche2$"))
    living = page.locator(".tree .branch").filter(has_text="Wohnzimmer")
    floor = page.locator(".tree .branch").filter(has_text="Erdgeschoss")
    expect(zone).to_be_hidden()

    def drop() -> None:
        page.mouse.up()
        expect(page.locator(".dragging")).to_have_count(0)
        expect(page.locator(".side .hover")).to_have_count(0)

    # A click still opens the device.
    node(page, "Taster Sofa").click()
    expect(page.locator("h1")).to_have_text("Taster Sofa")
    # Spaces that hold no devices, other devices and the own room take nothing.
    revision = sample.state["revision"]
    for target in (floor, living, node(page, "Schaltaktor")):
        lift(page, node(page, "Taster Sofa"))
        over(page, target)
        expect(page.locator(".side .hover")).to_have_count(0)
        drop()
    page.wait_for_timeout(200)
    assert sample.state["revision"] == revision
    lift(page, node(page, "Taster Sofa"))
    expect(zone).to_be_visible()
    kitchen.evaluate("e => e.scrollIntoView({block: 'center'})")
    over(page, kitchen)
    expect(kitchen).to_have_class(re.compile("hover"))
    screen(page, shots, theme, "drag")
    drop()
    message = page.locator(".message")
    expect(message).to_have_text("Taster Sofa → Küche")
    room = sample.room_of(5)
    assert room and room["id"] == 7
    expect(page.locator(".crumb")).to_contain_text("Küche")
    page.locator(".rail .undo").click()
    expect(message).to_have_text(re.compile("Gespeichert$"))
    expect(page.locator(".crumb")).to_contain_text("Wohnzimmer")
    # Out of its room, although nothing is unplaced yet, and in again.
    lift(page, node(page, "Taster Sofa"))
    over(page, zone)
    expect(zone).to_have_class(re.compile("hover"))
    drop()
    expect(message).to_have_text("Taster Sofa → Ohne Standort")
    assert [n["id"] for n in sample.data["unplaced"]] == [5]
    page.locator(".tree.scroll").evaluate("e => (e.scrollTop = 0)")
    # From a card to a room in a folded floor, which unfolds under the pointer.
    node(page, "Wohnzimmer").click()
    page.get_by_label("Karten", exact=True).click()
    expect(page.locator(".product").first).to_be_visible()
    floor.get_by_label("Zuklappen").click()
    expect(living).to_have_count(0)
    page.wait_for_timeout(100)
    lift(page, page.locator(".product .face").first)
    over(page, floor)
    expect(kitchen).to_have_count(1)
    kitchen.evaluate("e => e.scrollIntoView({block: 'center'})")
    over(page, kitchen)
    drop()
    expect(message).to_have_text("Taster Eingang → Küche")


def tree_drag_far(page: Page, fixture: Fixture) -> None:
    """The list scrolls below the pointer until the row dragged is gone."""
    workshop(page, fixture)
    sample = fixture.sample
    rooms = sample.data["spaces"][0]["children"][0]["children"]
    for i in range(20, 70):
        sample.device(rooms[0], i, f"Reihe {i}", f"1.3.{i}", [])
    # Even a room with devices only in a cabinet starts folded.
    kitchen = rooms[1]
    cabinet = dict(kitchen, id=90, type="DistributionBoard", name="Verteiler")
    kitchen["children"] = [cabinet]
    page.reload()
    expect(node(page, "Taster Eingang")).to_have_count(0)
    expect(
        node(page, "Wohnzimmer").locator("..").get_by_label("Aufklappen")
    ).to_be_visible()
    expect(
        page.locator(".room")
        .filter(has_text=re.compile("^Küche2$"))
        .get_by_label("Aufklappen")
    ).to_be_visible()
    expect(node(page, "Verteiler")).to_have_count(0)
    open_device(page, "Reihe 69")
    expect(node(page, "Reihe 69")).to_be_in_viewport()
    listed = page.locator(".tree.scroll")
    listed.evaluate("e => e.scrollTop = 34 * 30")
    expect(node(page, "Reihe 36")).to_be_in_viewport()
    page.set_viewport_size({"width": 900, "height": 1000})
    expect(page.locator(".side")).to_have_count(0)
    page.locator(".rail").get_by_label("Gebäude", exact=True).click()
    expect(node(page, "Reihe 36")).to_have_css("height", "44px")
    expect(listed).to_have_js_property("scrollTop", 44 * 30)
    page.set_viewport_size({"width": 1600, "height": 1000})
    expect(node(page, "Reihe 36")).to_have_css("height", "34px")
    expect(listed).to_have_js_property("scrollTop", 34 * 30)
    page.locator(".tree.scroll").evaluate("e => (e.scrollTop = 0)")
    expect(node(page, "Taster Eingang")).to_be_visible()
    kitchen = page.locator(".tree .branch").filter(has_text=re.compile("^Küche2$"))
    lift(page, node(page, "Taster Eingang"))
    box = listed.bounding_box()
    assert box
    for x in (90, 91):
        page.mouse.move(box["x"] + x, box["y"] + box["height"] - 4, steps=5)
    expect(node(page, "Taster Eingang")).to_have_count(0)
    expect(kitchen).to_have_count(1, timeout=9000)
    # Also another client's change draws the rows again.
    for x in (90, 91):
        page.mouse.move(box["x"] + x, box["y"] + box["height"] / 2)
    with page.expect_response("**/api/tree"):
        fixture.send("changed")
    page.wait_for_timeout(200)
    kitchen.evaluate("e => e.scrollIntoView({block: 'center'})")
    over(page, kitchen)
    expect(kitchen).to_have_class(re.compile("hover"))
    page.mouse.up()
    expect(page.locator(".message")).to_have_text("Taster Eingang → Küche")
    expect(page.locator(".dragging")).to_have_count(0)
    # The project changed after the device was picked up: refused, and shown anew.
    listed.evaluate("e => (e.scrollTop = 0)")
    lift(page, node(page, "Schaltaktor"))
    rooms[1]["name"] = "Kochen"
    sample.state["revision"] += 1
    over(page, page.locator(".dropzone"))
    page.mouse.up()
    expect(page.locator(".message")).to_contain_text("geändert")
    room = sample.room_of(6)
    assert room and room["id"] == 3
    listed.evaluate("e => (e.scrollTop = e.scrollHeight)")
    expect(node(page, "Kochen")).to_have_count(1)


def panes(
    page: Page, fixture: Fixture, shots: Path | None = None, theme: str = "light"
) -> None:
    form(page, fixture)
    delay = page.locator(".pane").first.locator(".param input").last
    delay.fill("88")
    split(page)
    first, second = page.locator(".pane").first, page.locator(".pane").nth(1)
    expect(second).to_have_class(re.compile("current"))
    expect(second.locator(".param input")).to_have_count(2)
    # The tree moves the new pane only, without asking about the other's draft.
    node(page, "Taster Sofa").click()
    expect(second.locator("h1")).to_have_text("Taster Sofa")
    expect(first.locator("h1")).to_have_text("Taster Eingang")
    expect(delay).to_have_value("88")
    screen(page, shots, theme, "split-columns")
    marked = page.locator(".side [aria-current]")
    expect(marked).to_have_text("1.1.13 Taster Sofa")
    second.locator(".tab").first.click()
    expect(second.locator("h1")).to_have_text("Wohnzimmer")
    second.get_by_label("Karten", exact=True).click()
    expect(second.locator(".product").first).to_be_visible()
    second.locator(".work").evaluate("e => (e.scrollTop = 120)")
    # Activating a pane keeps its elements, focus, draft and scroll positions.
    page.evaluate("document.querySelectorAll('.inner').forEach(e => (e.same = true))")
    delay.click()
    expect(marked).to_have_text("1.1.12 Taster Eingang")
    expect(first).to_have_class(re.compile("current"))
    expect(second).not_to_have_class(re.compile("current"))
    expect(delay).to_be_focused()
    assert page.evaluate("[...document.querySelectorAll('.inner')].every(e => e.same)")
    expect(delay).to_have_value("88")
    delay.press("Escape")
    # Rail and search follow the active pane; each pane has its own way back.
    page.locator(".rail").get_by_label("Gruppenadressen").click()
    expect(first.locator("h2").first).to_have_text("Gruppenadressen")
    expect(second.locator("h1")).to_have_text("Wohnzimmer")
    expect(second.locator(".product").first).to_be_visible()
    assert second.locator(".work").evaluate("e => e.scrollTop") == 120
    second.get_by_label("Zurück", exact=True).click()
    expect(second.locator("h1")).to_have_text("Taster Sofa")
    expect(first.locator("h2").first).to_have_text("Gruppenadressen")
    # A pinned pane stays; releasing it does not copy the other one.
    second.get_by_label("Ansicht fixieren").click()
    expect(second.locator(".hero")).to_contain_text("Fixiert")
    node(page, "Schaltaktor").click()
    expect(first.locator("h1")).to_have_text("Schaltaktor")
    expect(first).to_have_class(re.compile("current"))
    second.locator(".hero").click()
    page.locator(".rail").get_by_label("Projekt prüfen").click()
    expect(first.locator("h2").first).to_have_text("Projekt prüfen")
    expect(second.locator("h1")).to_have_text("Taster Sofa")
    second.get_by_label("Fixierung lösen").click()
    expect(second.locator(".hero")).not_to_contain_text("Fixiert")
    expect(second.locator("h1")).to_have_text("Taster Sofa")
    first.get_by_label("Ansicht fixieren").click()
    second.get_by_label("Ansicht fixieren").click()
    expect(
        page.locator(".pane [aria-pressed=true][title='Fixierung lösen']")
    ).to_have_count(1)
    second.get_by_label("Teilansicht schließen").click()
    expect(page.locator(".pane")).to_have_count(1)
    expect(page.locator(".pane.current")).to_have_count(0)
    expect(page.get_by_label("Ansicht fixieren")).to_have_count(0)


def pane_direction(
    page: Page, fixture: Fixture, shots: Path | None = None, theme: str = "light"
) -> None:
    page.goto(fixture.url)
    page.evaluate("localStorage.removeItem('concept-split')")
    form(page, fixture)
    boxes = """() => [...document.querySelectorAll(".pane")].map(e => {
        const {x, y, width, height} = e.getBoundingClientRect()
        return [x, y, width, height].map(Math.round)
    })"""
    # The keyboard starts on the last direction.
    page.get_by_label("Arbeitsfläche teilen …").press("Enter")
    expect(page.get_by_role("button", name="Nebeneinander")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator(".pane")).to_have_count(2)
    a, b = page.evaluate(boxes)
    assert a[1] == b[1] and a[0] < b[0] and abs(a[2] - b[2]) < 5, (a, b)
    delay = page.locator(".pane").nth(1).locator(".param input").last
    delay.fill("61")
    page.get_by_label("Anordnung ändern …").last.press("Enter")
    dialog = page.locator("dialog[open]")
    expect(dialog.locator("[aria-pressed=true]")).to_contain_text("Nebeneinander")
    dialog.get_by_role("button", name="Übereinander").press("Enter")
    expect(page.locator(".desktop.stacked")).to_be_visible()
    a, b = page.evaluate(boxes)
    assert a[0] == b[0] and a[1] < b[1] and abs(a[3] - b[3]) < 5, (a, b)
    expect(delay).to_have_value("61")
    screen(page, shots, theme, "split-rows")
    # Each half scrolls on its own, and its list of pages fits into it.
    works = page.locator(".work")
    works.first.evaluate("e => (e.scrollTop = 60)")
    assert works.nth(1).evaluate("e => e.scrollTop") == 0
    assert page.evaluate("""[...document.querySelectorAll(".pages")].every(
        e => e.offsetHeight < e.closest(".work").clientHeight)""")
    delay.press("Escape")
    page.reload()
    expect(page.locator(".pane")).to_have_count(1)
    page.get_by_label("Arbeitsfläche teilen …").press("Enter")
    page.keyboard.press("Enter")
    expect(page.locator(".desktop.stacked .pane")).to_have_count(2)
    page.evaluate("localStorage.removeItem('concept-split')")


def pane_narrow(page: Page, fixture: Fixture) -> None:
    size = page.viewport_size
    assert size
    form(page, fixture)
    split(page)
    node(page, "Schaltaktor").click()
    first, second = page.locator(".pane").first, page.locator(".pane").nth(1)
    expect(second.locator("h1")).to_have_text("Schaltaktor")
    first.locator(".param input").last.fill("77")
    for width in (400, 900):
        page.set_viewport_size({"width": width, "height": 400})
        expect(first).to_be_visible()
        expect(second).to_be_hidden()
        expect(page.get_by_label("Anordnung ändern …").first).to_be_hidden()
        expect(page.get_by_label("Ansicht fixieren")).to_have_count(0)
        first.locator(".work").evaluate("e => (e.scrollTop = 50)")
        first.get_by_label("Andere Ansicht zeigen").click()
        expect(second).to_be_visible()
        expect(first).to_be_hidden()
        second.get_by_label("Andere Ansicht zeigen").click()
        expect(first.locator(".param input").last).to_have_value("77")
        assert first.locator(".work").evaluate("e => e.scrollTop") == 50
    page.set_viewport_size(size)
    expect(second).to_be_visible()
    first.locator(".param input").last.press("Escape")


def same_page_twice(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    split(page)
    left = page.locator(".pane").first.locator(".param input")
    right = page.locator(".pane").nth(1).locator(".param input")
    expect(right).to_have_count(2)
    right.first.fill("8")
    left.last.fill("21")
    left.last.press("Enter")
    expect(right.last).to_have_value("21")
    expect(right.first).to_have_value("8")
    expect(page.locator(".draft:visible")).to_have_count(1)
    expect(left.last).to_be_focused()
    right.first.press("Enter")
    expect(left.first).to_have_value("8")
    expect(page.locator(".draft:visible")).to_have_count(0)
    assert fixture.sample.data["values"] == {"4:0A": "8", "4:0B": "21"}


def slow_other_pane(page: Page, fixture: Fixture) -> None:
    """A pane still loading must not take over the one used meanwhile."""
    form(page, fixture)
    split(page)
    page.evaluate("""() => {
        const original=window.fetch
        window.fetch=async (path,options)=>{
            if (path==="api/devices/6") await new Promise(resolve=>setTimeout(resolve,500))
            return original(path,options)
        }
    }""")
    node(page, "Schaltaktor").click()
    field = page.locator(".pane").first.locator(".param input").last
    field.fill("73")
    expect(page.locator(".pane").nth(1).locator("h1")).to_have_text("Schaltaktor")
    expect(field).to_have_value("73")
    expect(field).to_be_focused()
    expect(page.locator(".side [aria-current]")).to_have_text("1.1.12 Taster Eingang")
    field.press("Escape")


def opening_progress(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    held: list[Route] = []
    page.route("**/api/project/open", lambda route: held.append(route), times=1)
    page.goto(fixture.url)
    page.locator(".files .option").first.click()
    panel = page.locator(".opening")
    expect(panel.locator("progress:not([value])")).to_be_visible()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(panel).to_be_visible()
    for step in ("copy", "import", "devices"):
        fixture.send("busy", step=step, done=12, total=240)
        expect(panel.locator("progress")).to_have_attribute("value", "12")
        expect(panel.locator("[role=status]")).to_contain_text(
            {"copy": "kopiert", "import": "importiert", "devices": "Geräte"}[step]
        )
    expect(panel).to_contain_text("12 von 240 Geräten")
    expect(panel.locator("[role=status]")).not_to_contain_text("12")
    screen(page, shots, theme, "progress")
    held[0].continue_()
    expect(panel).to_have_count(0)
    expect(page.locator("h1")).to_have_text("Wohnzimmer")


def search_keys(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.keyboard.press("Control+k")
    q = page.locator("#query")
    q.fill("Taster")
    buttons = page.locator(".results button")
    expect(buttons.nth(1)).to_be_visible()
    second = buttons.nth(1).locator("b").inner_text()
    q.press("ArrowDown")
    expect(buttons.nth(1)).to_have_class(re.compile("cur"))
    q.press("ArrowUp")
    expect(buttons.first).to_have_class(re.compile("cur"))
    q.press("ArrowDown")
    q.press("Enter")
    expect(page.locator("h1")).to_have_text(second)
    expect(page.locator("h1")).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.locator(".tab").first).to_be_focused()
    with page.expect_response("**/api/tree"):
        fixture.send("changed")
    expect(page.locator(".tab").first).to_be_focused()
    page.keyboard.press("Meta+k")
    held: list[Route] = []
    page.route("**/api/search?q=Sofa", lambda route: held.append(route), times=1)
    with page.expect_request("**/api/search?q=Sofa"):
        q.fill("Sofa")
    q.fill("Taster Eingang")
    q.press("Enter")
    held[0].continue_()
    expect(page.locator("h1")).to_have_text("Taster Eingang")
    expect(page.locator("h1")).to_be_focused()


def project_keys(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    field = page.locator(".param input").last
    initial = field.input_value()
    field.fill("88")
    field.press("Enter")
    expect(page.locator(".rail .undo")).to_be_enabled()
    page.keyboard.press("Control+k")
    page.keyboard.type("abc")
    page.keyboard.press("Control+z")
    expect(page.locator("#query")).to_have_value("")
    page.locator("dialog button").first.press("Meta+z")
    page.keyboard.press("Escape")
    expect(field).to_have_value("88")
    field.fill("99")
    page.locator(".work").press("Control+z")
    expect(field).to_have_value("99")
    field.fill("88")
    field.press("Enter")
    for undo, redo in (("Control+z", "Control+y"), ("Meta+z", "Meta+Shift+z")):
        page.locator(".work").press(undo)
        expect(field).to_have_value(initial)
        page.locator(".work").press(redo)
        expect(field).to_have_value("88")
    fixture.sample.state["revision"] += 1
    with page.expect_response("**/api/undo") as response:
        page.locator(".work").press("Control+z")
    assert response.value.status == 409
    expect(field).to_have_value("88")
    expect(page.locator(".message")).to_contain_text("Das Projekt wurde geändert")


def select_history(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    page.locator('.pages [data-page="1"]').click()
    choice = page.locator('select[data-ref-id="4:1"]')
    choice.focus()
    choice.select_option("2")
    expect(page.locator(".message")).to_have_text(re.compile("Gespeichert$"))
    expect(choice).to_be_focused()
    assert fixture.sample.data["values"]["4:1"] == "2"
    page.keyboard.press("Control+z")
    expect(choice).to_have_value("0")
    assert fixture.sample.data["values"].get("4:1", "0") == "0"
    expect(choice).to_be_focused()
    page.keyboard.press("Control+Shift+z")
    expect(choice).to_have_value("2")
    assert fixture.sample.data["values"]["4:1"] == "2"


def switch_history(page: Page, fixture: Fixture) -> None:
    import page_parameters

    page_parameters.form(page, fixture)
    switch = page.get_by_role("switch", name="Zyklisch senden")
    switch.press("Space")
    page_parameters.saved(page)
    expect(switch).to_be_focused()
    assert fixture.sample.data["values"]["S"] == "3"
    page.keyboard.press("Control+z")
    expect(switch).not_to_be_checked()
    assert fixture.sample.data["values"].get("S", "7") == "7"
    expect(switch).to_be_focused()
    page.keyboard.press("Control+Shift+z")
    expect(switch).to_be_checked()
    assert fixture.sample.data["values"]["S"] == "3"


def queued_history(page: Page, fixture: Fixture) -> None:
    import page_parameters

    page_parameters.form(page, fixture)
    number = page_parameters.field(page, "N")
    number.fill("25")
    number.press("Enter")
    page_parameters.saved(page)
    assert fixture.sample.data["values"]["N"] == "25"
    page.keyboard.press("Control+z")
    number.press("Escape")
    assert fixture.sample.data["values"]["N"] == "25"
    held: list[Route] = []
    page.route("**/api/devices/4/parameters", lambda route: held.append(route), times=1)
    with page.expect_request("**/api/devices/4/parameters"):
        page.get_by_role("switch", name="Zyklisch senden").click()
    page_parameters.field(page, "K1U").click()
    page.keyboard.press("Control+z")
    held[0].continue_()
    page_parameters.saved(page)
    assert fixture.sample.data["values"] == {"N": "25", "S": "3", "K1U": "1"}
    page.keyboard.press("Control+z")
    expect(page_parameters.field(page, "K1U")).not_to_be_checked()
    page.evaluate("""() => {
        window.addEventListener("keydown", e => {
            if (e.key === "y") window.historyKeyPrevented = e.defaultPrevented
        })
    }""")
    page.locator(".work").press("Meta+y")
    assert page.evaluate("window.historyKeyPrevented") is False
    page.keyboard.press("Control+Shift+z")
    expect(page_parameters.field(page, "K1U")).to_be_checked()


def large_check(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    problem = "Eine sehr lange Fehlermeldung im Projekt. " * 7
    page.route(
        "**/api/check",
        lambda route: route.fulfill(
            json=[
                dict(severity="error", text="Taster: " + problem, device_id=4),
                *[
                    dict(
                        severity="info",
                        pending=True,
                        device_id=i,
                        text=f"Taster {i}: Programmierung ausstehend",
                    )
                    for i in range(1, 41)
                ],
            ]
        ),
        times=1,
    )
    page.get_by_role("button", name="Projekt prüfen").last.click()
    findings = page.locator(".findings")
    summary = findings.get_by_role("button", name="40 Geräte noch nicht programmiert")
    summary.press("Enter")
    expect(summary).to_have_attribute("aria-expanded", "true")
    rows = findings.locator(".line")
    assert rows.count() < 42
    height = 132 if theme.startswith("mobile") else 64
    assert rows.evaluate_all(
        "(rows, h) => rows.every(r => r.offsetHeight === h)", height
    )
    findings.locator(".option").first.click()
    expect(page.locator("dialog")).to_contain_text(problem.strip())
    page.keyboard.press("Escape")
    screen(page, shots, theme, "check-40")
    work = page.locator(".work")
    work.evaluate("e=>e.scrollTop=e.scrollHeight")
    expect(findings.locator(".option").last).to_contain_text("Taster 40")
    expect(findings.locator(".option").last).to_be_in_viewport()
    work.evaluate("e=>e.scrollTop=0")
    summary.press("Enter")
    expect(rows).to_have_count(2)
    expect(summary).to_be_focused()


def more_history_controls(page: Page, fixture: Fixture) -> None:
    import page_parameters

    for ref, initial, changed in [
        ("M", "a", "b"),
        ("L", "10", "50"),
        ("K1U", "0", "1"),
    ]:
        page_parameters.form(page, fixture)
        field = page_parameters.field(page, ref)
        if ref == "M":
            control = page.get_by_role("radio", name="Mittel")
            control.click()
        elif ref == "L":
            control = page_parameters.param(page, ref).locator("input[type=range]")
            control.click()
        else:
            control = field
            control.click()
        page_parameters.saved(page)
        expect(control).to_be_focused()
        assert fixture.sample.data["values"][ref] == changed
        for keys, value in [("Control+z", initial), ("Control+Shift+z", changed)]:
            page.keyboard.press(keys)
            if ref == "M":
                expect(field.locator("input:checked")).to_have_value(value)
            elif ref == "L":
                expect(control).to_have_value(value)
                expect(field).to_have_value(value)
            else:
                expect(control).to_be_checked(checked=value == "1")
            assert fixture.sample.data["values"].get(ref, initial) == value


def browser_back_fallback(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    open_device(page, "Taster Sofa")
    open_device(page, "Taster Eingang")
    split(page)
    first, second = page.locator(".pane").all()
    expect(second).to_have_class(re.compile("current"))
    page.go_back()
    expect(first.locator("h1")).to_have_text("Taster Sofa")
    expect(second.locator("h1")).to_have_text("Taster Eingang")
    page.go_back()
    expect(first.locator("h1")).to_have_text("Wohnzimmer")


def browser_back_empty(page: Page, fixture: Fixture) -> None:
    previous = fixture.url + "?previous"
    page.goto(previous)
    workshop(page, fixture)
    open_device(page, "Taster Sofa")
    split(page)
    page.locator(".pane").first.get_by_label("Teilansicht schließen").click()
    expect(page.locator(".pane")).to_have_count(1)
    page.go_back()
    expect(page).to_have_url(previous)


def browser_back_steps(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    room = page.evaluate("navigation.currentEntry.key")
    open_device(page, "Taster Sofa")
    sofa = page.evaluate("navigation.currentEntry.key")
    open_device(page, "Taster Eingang")
    assert page.evaluate("navigation.currentEntry.key") != sofa
    for name, key in (("Taster Sofa", sofa), ("Wohnzimmer", room)):
        page.get_by_label("Weitere Aktionen").click()
        expect(page.get_by_role("menu")).to_be_visible()
        page.go_back()
        expect(page.locator("h1")).to_have_text(name)
        expect(page.get_by_role("menu")).to_have_count(0)
        assert page.evaluate("navigation.currentEntry.key") == key


def check_history(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.route(
        "**/api/check",
        lambda route: route.fulfill(
            json=[
                dict(
                    severity="info",
                    pending=True,
                    device_id=44 - i,
                    text=f"Taster {i}: Programmierung ausstehend",
                )
                for i in range(1, 41)
            ]
        ),
    )
    page.get_by_role("button", name="Projekt prüfen").last.click()
    findings = page.locator(".findings")
    findings.locator("button").first.click()
    work = page.locator(".work")
    work.evaluate("e=>e.scrollTop=e.scrollHeight")
    last = findings.locator("button").last
    expect(last).to_contain_text("Taster 40")
    top = work.evaluate("e=>e.scrollTop")
    last.click()
    expect(page.locator("h1")).to_have_text("Taster Eingang")
    page.keyboard.press("Alt+ArrowLeft")
    expect(last).to_contain_text("Taster 40")
    assert abs(work.evaluate("e=>e.scrollTop") - top) < 2
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator(".message")).to_contain_text("geändert")
    expect(last).to_contain_text("Taster 40")
    assert abs(work.evaluate("e=>e.scrollTop") - top) < 2
    page.unroute("**/api/check")


def tree_to_connection(page: Page, fixture: Fixture) -> None:
    listed = long_tree(page, fixture)
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    split(page)
    first, second = page.locator(".pane").all()
    node(page, "Taster Eingang").click()
    expect(second.locator("h1")).to_have_text("Taster Eingang")
    listed.hover()
    page.mouse.wheel(0, 340)
    expect(listed).to_have_js_property("scrollTop", 340)
    second.locator('[data-tab="parameters"]').click()
    field = second.locator(".param input").last
    initial = field.input_value()
    field.fill("88")
    field.press("Enter")
    expect(page.locator(".rail .undo")).to_be_enabled()
    second.locator(".work").press("Control+z")
    expect(field).to_have_value(initial)
    second.locator('[data-tab="links"]').click()
    banks(page, 4, 6)
    second.locator("[data-source]").nth(2).click()
    page.keyboard.press("Control+k")
    query = page.locator("#query")
    query.fill("1.1.20 Deckenlicht")
    query.press("Enter")
    second.locator(".picked .primary").click()
    previous = second.locator(".board").element_handle()
    assert previous
    with page.expect_response("**/api/links/apply") as applied:
        page.locator("dialog").get_by_text("Übernehmen").click()
    assert applied.value.ok
    previous.wait_for_element_state("hidden")
    expect(second.locator(".board")).to_be_visible()
    page.go_back()
    expect(field).to_have_value(initial)
    page.go_back()
    expect(field).to_have_count(0)
    expect(first.locator("h1")).to_have_text("Wohnzimmer")
    expect(second.locator("h1")).to_have_text("Taster Eingang")
    expect(second).to_have_attribute("aria-current", "true")
    expect(listed).to_have_js_property("scrollTop", 340)


def partner_to_device(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    split(page)
    first, second = page.locator(".pane").all()
    second.locator('[data-tab="links"]').click()
    banks(page, 4, 6)
    second.locator("[data-source]").first.click()
    page.keyboard.press("Control+k")
    expect(page.locator("#popTitle")).to_have_text("Ziel suchen")
    page.keyboard.press("Control+k")
    query = page.locator("#query")
    query.fill("Taster Sofa")
    query.press("Enter")
    expect(second.locator("h1")).to_have_text("Taster Sofa")
    expect(second.locator("h1")).to_be_focused()
    expect(first.locator("h1")).to_have_text("Wohnzimmer")


def frame_pane_back(page: Page, fixture: Fixture) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    parent = fixture.url + "frame-panes"
    page.route(
        parent,
        lambda route: route.fulfill(content_type="text/html", body="<main></main>"),
    )
    page.goto(parent)
    page.set_content(f'<iframe width="1400" height="850" src="{fixture.url}"></iframe>')
    frame = page.frame_locator("iframe")
    frame.get_by_role("button", name=re.compile("^" + re.escape(TRIAL))).press("Enter")
    before = page.evaluate("history.length")
    frame.locator(".deviceInfo, .face").first.click()
    expect(frame.locator("h1")).to_have_text("Taster Eingang")
    frame.get_by_label("Arbeitsfläche teilen …").click()
    frame.locator("dialog[open]").get_by_role("button", name="Nebeneinander").click()
    headings = frame.locator(".pane h1")
    expect(headings).to_have_count(2)
    headings.first.click()
    assert page.evaluate("history.length") <= before + 1
    page.evaluate("history.back()")
    expect(headings.first).to_have_text("Wohnzimmer")
    expect(headings.last).to_have_text("Taster Eingang")
    assert page.url == parent


def pane_history(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    open_device(page, "Taster Sofa")
    open_device(page, "Taster Eingang")
    split(page)
    first, second = page.locator(".pane").all()
    node(page, "Taster Sofa").click()
    expect(second.locator("h1")).to_have_text("Taster Sofa")
    session = page.context.new_cdp_session(page)
    for button, expected in (("back", "Taster Sofa"), ("forward", "Taster Eingang")):
        for event in ("mousePressed", "mouseReleased"):
            session.send(
                "Input.dispatchMouseEvent",
                dict(type=event, x=530, y=250, button=button, clickCount=1),
            )
        expect(first.locator("h1")).to_have_text(expected)
        expect(second.locator("h1")).to_have_text("Taster Sofa")
    session.detach()
    first.locator("h1").click()
    page.go_back()
    expect(first.locator("h1")).to_have_text("Taster Sofa")
    page.keyboard.press("Alt+ArrowLeft")
    expect(first.locator("h1")).to_have_text("Wohnzimmer")
    form(page, fixture)
    field = page.locator(".param input").last
    field.fill("99999")
    page.go_back()
    page.locator("dialog").get_by_label("Abbrechen").click()
    expect(field).to_have_value("99999")
    page.go_back()
    page.locator("dialog").get_by_label("Verwerfen").click()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")


def appearance_keys(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    fixture.sample.state.update(project=None, file=None, language="de")
    page.goto(fixture.url)
    page.get_by_role("button", name="Darstellung", exact=True).click()
    buttons = page.locator("dialog .outline")
    assert buttons.count() == 3
    assert len(set(buttons.evaluate_all("bs=>bs.map(b=>b.offsetTop)"))) == 1
    screen(page, shots, theme, "appearance")
    page.keyboard.press("Escape")
    if theme == "light":
        page.evaluate(
            "Object.defineProperty(navigator,'platform',{value:'MacIntel', configurable:true})"
        )
        page.locator(".files .option").first.click()
        expect(page.locator(".side .search kbd")).to_have_text("⌘K")
        page.evaluate("delete navigator.platform")


def grouped_check(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    page.route(
        "**/api/check",
        lambda route: route.fulfill(
            json=[
                dict(
                    severity="info",
                    pending=True,
                    device_id=i,
                    text=f"Taster {i}: Programmierung ausstehend",
                )
                for i in range(4, 8)
            ]
            + [
                dict(severity="warning", text=f"Taster {i}: Adresse fehlt", device_id=i)
                for i in (4, 5)
            ]
            + [dict(severity="error", text="Fehler im Projekt")]
        ),
        times=1,
    )
    page.get_by_role("button", name="Projekt prüfen").last.click()
    labels = page.locator(".findings b")
    expect(labels).to_have_text(
        [
            "Fehler im Projekt",
            "2 \N{MULTIPLICATION SIGN} Adresse fehlt",
            "4 Geräte noch nicht programmiert",
        ]
    )
    labels.last.click()
    expect(labels).to_have_count(7)
    screen(page, shots, theme, "check")
    labels.nth(2).click()
    expect(labels).to_have_count(3)
    if theme == "light":
        for lang, count, text in [
            ("de", 1, "1 Gerät noch nicht programmiert"),
            ("en", 1, "1 device not yet programmed"),
            ("en", 2, "2 devices not yet programmed"),
        ]:
            fixture.sample.state.update(language=lang)
            page.reload()
            page.route(
                "**/api/check",
                lambda route, *, n=count: route.fulfill(
                    json=[
                        dict(severity="info", pending=True, device_id=i, text="Pending")
                        for i in range(n)
                    ]
                ),
                times=1,
            )
            page.locator(".rail").get_by_label(
                "Projekt prüfen" if lang == "de" else "Check Project"
            ).click()
            expect(labels).to_have_text([text])
        fixture.sample.state.update(language="de")


def building_changes(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    keyboard = theme.endswith("dark")

    def click(locator: Locator) -> None:
        if keyboard:
            locator.press("Enter")
        else:
            locator.click()

    fixture.sample.state.update(project=None, file=None, language="de")
    page.goto(fixture.url)
    click(page.get_by_role("button", name="Neues Projekt", exact=True))
    dialog = page.locator("dialog[open]")
    dialog.locator("input").press_sequentially("Haus")
    click(dialog.locator(".primary"))
    for name in ("Wohnhaus", "Erdgeschoss", "Büro", "Schrank"):
        label = {
            "Wohnhaus": "Gebäude hinzufügen …",
            "Schrank": "Schaltschrank hinzufügen …",
        }.get(name, "Bereich hinzufügen …")
        click(page.locator(".work").get_by_label(label, exact=True))
        expect(dialog.locator("#popTitle")).to_have_text(label)
        if name == "Erdgeschoss":
            expect(dialog.get_by_label("Typ")).to_have_value("Floor")
        if name == "Schrank":
            expect(dialog.get_by_label("Typ")).to_have_count(0)
        field = dialog.get_by_label("Name", exact=True)
        field.press_sequentially(name)
        if name == "Büro":
            fixture.sample.state["revision"] += 1
            fixture.send("changed")
            expect(page.locator(".message")).to_contain_text("geändert")
            expect(field).to_have_value(name)
            screen(page, shots, theme, "space-form")
        click(dialog.locator(".primary"))
        expect(page.locator("h1")).to_have_text(name)
        if name == "Schrank":
            page.get_by_label("Schaltschrank bearbeiten …").click()
            expect(dialog.get_by_label("Typ")).to_have_count(0)
            expect(
                dialog.get_by_label("Standort").locator("option:checked")
            ).to_contain_text("Büro")
            page.keyboard.press("Escape")
        if name == "Büro":
            expect(page.locator(".work")).to_contain_text("Noch keine Geräte")
            screen(page, shots, theme, "new-room")
    page.keyboard.press("Control+z")
    expect(page.locator("h1")).to_have_text("Büro")

    fixture.sample.catalog_size = 12
    click(page.get_by_label("Gerät hinzufügen …", exact=True).last)
    expect(page.locator(".catalog")).to_contain_text("Büro")
    click(page.locator(".catalogProduct button").nth(1))
    dialog.get_by_label("Name", exact=True).press_sequentially("Taster Büro")
    expect(dialog.locator(".primary")).to_be_enabled()
    with page.expect_request("**/api/devices") as added:
        click(dialog.locator(".primary"))
    assert "number" not in added.value.post_data_json
    expect(page.locator("h1")).to_have_text("Taster Büro")
    click(page.get_by_label("Verbinden · Wippe 2", exact=True))
    chosen = page.locator("[data-source].ison")
    expect(chosen).to_contain_text("Wippe 2")
    expect(chosen).to_be_focused()
    page.keyboard.press("Control+z")
    expect(page.locator("h1")).to_have_text("Büro")
    expect(page.locator(".board")).to_have_count(0)

    fixture.sample.open("Haus.xknx", False)
    page.goto(fixture.url)
    page.locator(".deviceInfo, .face").first.click()
    screen(page, shots, theme, "device-actions")
    click(page.get_by_label("Weitere Aktionen", exact=True))
    click(page.get_by_label("Kopieren …", exact=True))
    links = dialog.get_by_role("checkbox")
    expect(links).not_to_be_checked()
    links.press("Space")
    screen(page, shots, theme, "copy")
    with page.expect_request("**/devices/4/copy") as req:
        click(dialog.locator(".primary"))
    assert req.value.post_data_json["include_links"]
    expect(page.locator("h1")).to_have_text("Kopie 101")
    page.keyboard.press("Control+z")
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    page.go_back()
    expect(page.locator("h1")).to_have_text("Taster Eingang")
    click(page.get_by_label("Weitere Aktionen", exact=True))
    click(page.get_by_label("Kopieren …", exact=True))
    copies = dialog.get_by_role("spinbutton")
    copies.fill("3")
    if theme == "light":
        page.route(
            "**/devices/4/copy",
            lambda route: route.fulfill(
                status=422, json={"error": {"code": "refused", "text": "Linie voll"}}
            ),
            times=1,
        )
        click(dialog.locator(".primary"))
        expect(dialog.get_by_role("alert")).to_have_text("Linie voll")
        expect(copies).to_have_value("3")
        fixture.sample.state["revision"] += 1
        fixture.send("changed")
        expect(page.locator(".message")).to_contain_text("geändert")
        expect(copies).to_have_value("3")
    click(dialog.locator(".primary"))
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    expect(page.locator(".deviceInfo, .face")).to_have_count(6)
    page.locator(".deviceInfo, .face").first.click()
    click(page.get_by_label("Weitere Aktionen", exact=True))
    click(page.get_by_label("Entfernen …", exact=True))
    expect(dialog).to_contain_text("2 Verbindungen")
    screen(page, shots, theme, "remove")
    page.keyboard.press("Escape")


def removal_panes(page: Page, fixture: Fixture) -> None:
    fixture.sample.open("Haus.xknx", False)
    page.goto(fixture.url)
    page.locator(".deviceInfo, .face").first.click()
    split(page)
    right = page.locator(".pane").last
    right.locator('[data-tab="parameters"]').click()
    right.locator(".param input").last.fill("88")
    page.locator(".pane").first.get_by_label("Weitere Aktionen").click()
    expect(page.get_by_label("Entfernen …")).to_be_in_viewport(ratio=1)
    page.get_by_label("Entfernen …").click()
    dialog = page.locator("dialog[open]")
    expect(dialog).to_contain_text("Entwurf")
    dialog.get_by_label("Verwerfen").click()
    page.route(
        "**/devices/4/remove",
        lambda route: route.fulfill(
            status=422,
            json={"error": {"code": "loses_key", "text": "Schlüssel geht verloren"}},
        ),
        times=1,
    )
    dialog.locator(".primary").click()
    expect(dialog).to_contain_text("Schlüssel geht verloren")
    with page.expect_request("**/devices/4/remove") as req:
        dialog.get_by_text("Gerät und Schlüssel entfernen").click()
    assert req.value.post_data_json["confirm_lost_key"]
    expect(page.locator("h1")).to_have_text(["Wohnzimmer", "Wohnzimmer"])
    page.locator(".deviceInfo, .face").first.click()
    expect(page.locator("h1").first).to_have_text("Taster Sofa")
    fixture.sample.reply("devices/5/remove", {}, {})
    fixture.send("changed")
    expect(page.locator("h1")).to_have_text(["Wohnzimmer", "Wohnzimmer"])
    page.go_back()
    expect(page.locator("h1")).to_have_text(["Wohnzimmer", "Wohnzimmer"])
    expect(page.locator(".work")).to_have_count(2)


def start_catalog_job(page: Page, fixture: Fixture) -> None:
    fixture.sample.job = None
    fixture.sample.catalog_size = 501
    fixture.sample.state.update(language="de")
    fixture.sample.open("Haus.xknx", False)
    page.goto(fixture.url)
    page.locator(".rail").get_by_label("Produktkatalog").click()
    page.locator(".catalog input[type=file]").set_input_files(
        dict(name="slow.knxprod", mimeType="application/octet-stream", buffer=b"data")
    )
    expect(page.locator(".catalogJob progress")).to_be_visible()


def catalog_poll_retry(page: Page, fixture: Fixture) -> None:
    start_catalog_job(page, fixture)
    page.route(
        "**/api/catalog/job",
        lambda route: route.fulfill(
            status=500, json={"error": {"code": "temporary", "text": "Bitte warten"}}
        ),
        times=1,
    )
    assert fixture.sample.job
    fixture.sample.job["done"] = 95
    expect(page.locator(".catalogJob")).to_contain_text("Fertig")
    expect(page.get_by_label("Produktdatei hochladen …")).to_be_enabled()


def catalog_cancel_press(page: Page, fixture: Fixture) -> None:
    start_catalog_job(page, fixture)
    cancel = page.get_by_label("Abbrechen")
    cancel.hover()
    page.mouse.down()
    try:
        expect(page.locator(".catalogJob")).to_contain_text("5 %")
    finally:
        page.mouse.up()
    expect(page.locator(".catalogJob")).to_contain_text("Abgebrochen")


def catalog_filter_focus(page: Page, fixture: Fixture) -> None:
    start_catalog_job(page, fixture)
    maker = page.locator(".catalogFilters select")
    maker.press("ArrowDown")
    expect(maker).to_have_value("0")
    with page.expect_response("**/api/catalog/products?*"):
        fixture.sample.state["revision"] += 1
        fixture.send("changed")
    expect(page.locator(".message")).to_contain_text("geändert")
    expect(maker).to_be_focused()
    expect(maker).to_have_value("0")


def import_during_copy(page: Page, fixture: Fixture) -> None:
    start_catalog_job(page, fixture)
    split(page)
    right = page.locator(".pane").last
    right.locator('[data-tab="space"]').click()
    right.locator(".deviceInfo, .face").first.click()
    right.get_by_label("Weitere Aktionen").click()
    page.get_by_label("Kopieren …").click()
    dialog = page.locator("dialog[open]")
    dialog.get_by_role("checkbox").check()
    copies = dialog.get_by_role("spinbutton")
    copies.fill("2")
    assert fixture.sample.job
    fixture.sample.job["done"] = 95
    expect(page.locator(".catalogJob")).to_contain_text("Fertig")
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator(".message")).to_contain_text("geändert")
    expect(copies).to_have_value("2")
    expect(copies).to_be_focused()
    expect(dialog.get_by_role("checkbox")).to_be_checked()
    copies.press("Enter")
    expect(right.locator(".deviceInfo, .face")).to_have_count(5)
    page.keyboard.press("Control+z")
    expect(right.locator(".deviceInfo, .face")).to_have_count(3)


def key_repeat(page: Page, fixture: Fixture, mouse: bool = False) -> None:
    fixture.sample.open("Haus.xknx", False)
    page.goto(fixture.url)
    page.locator(".deviceInfo, .face").first.click()
    page.get_by_label("Weitere Aktionen").click()
    page.get_by_label("Entfernen …").click()
    dialog = page.locator("dialog[open]")
    page.route(
        "**/devices/4/remove",
        lambda route: route.fulfill(
            status=422,
            json={"error": {"code": "loses_key", "text": "Schlüssel geht verloren"}},
        ),
        times=1,
    )
    submit = dialog.locator(".primary")
    submit.hover()
    if mouse:
        page.mouse.down()
        page.mouse.up()
    else:
        submit.focus()
        page.keyboard.down("Enter")
    expect(dialog).to_contain_text("Schlüssel geht verloren")
    if mouse:
        page.mouse.down(click_count=2)
        page.mouse.up(click_count=2)
    else:
        page.keyboard.down("Enter")
        page.keyboard.up("Enter")
        page.keyboard.press("Enter")
    page.wait_for_timeout(250)
    assert 4 in fixture.sample.data["devices"]
    expect(dialog).to_be_visible()
    dialog.get_by_text("Gerät und Schlüssel entfernen").click()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")


def unplaced_copies(page: Page, fixture: Fixture) -> None:
    fixture.sample.open("Haus.xknx", False)
    fixture.sample.details(dict(kind="device", id=4, space_id=None))
    page.goto(fixture.url)
    node(page, "Taster Eingang").click()
    page.get_by_label("Weitere Aktionen").click()
    page.get_by_label("Kopieren …").click()
    page.get_by_role("spinbutton").fill("2")
    page.locator("dialog .primary").click()
    expect(page.locator("h1")).to_have_text("Kopie 101")


def navigate_during_edit(page: Page, fixture: Fixture, side: bool = False) -> None:
    fixture.sample.open("Haus.xknx", False)
    page.goto(fixture.url)
    if side:
        page.locator(".side").get_by_label("Element hinzufügen").click()
        page.get_by_role("menuitem", name="Gebäude …").click()
    else:
        page.locator(".deviceInfo, .face").first.click()
        page.get_by_label("Weitere Aktionen").click()
        page.get_by_label("Kopieren …").click()
    held: list[Route] = []
    page.route("**/api/state", lambda route: held.append(route), times=1)
    with page.expect_request("**/api/state"):
        page.locator("dialog .primary").click()
    groups = page.locator('[data-tab="groups"]')
    groups.click()
    expect(groups).to_have_attribute("aria-pressed", "true")
    held[0].continue_()
    expect(page.locator(".message")).to_contain_text("Gespeichert")
    expect(groups).to_have_attribute("aria-pressed", "true")


def adding_devices(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    def click(control: Locator) -> None:
        if theme.endswith("dark"):
            expect(control).to_be_enabled()
            control.press("Enter")
        else:
            control.click()

    sample = fixture.sample
    sample.job = None
    sample.catalog_size = 12
    sample.state.update(language="de")
    sample.open("Haus.xknx", False)
    page.goto(fixture.url)
    screen_target = page.get_by_label("Gerät hinzufügen …", exact=True).first
    expect(screen_target).to_be_visible()
    screen(page, shots, theme, "room-add")
    click(screen_target)
    expect(page.locator(".catalog")).to_contain_text("Wohnzimmer")
    button = page.locator(".catalogProduct button").nth(1)
    click(button)
    form = page.locator("dialog[open] form")
    number = form.get_by_label("Gerätenummer")
    name = form.get_by_label("Name", exact=True)
    line = form.get_by_label("Linie", exact=True)
    expect(number).to_have_value("22")
    expect(line.locator("option:disabled").last).to_contain_text("falsches Medium")
    expect(form.get_by_label("Standort", exact=True)).to_have_value("3")
    assert form.evaluate("""form => {
        const [quantity, number] = form.querySelectorAll('input[type="number"]')
        return quantity.getBoundingClientRect().top === number.getBoundingClientRect().top
    }""")
    prefix = form.get_by_text("1.1.", exact=True)
    assert prefix.evaluate(
        "e => {const r=document.createRange(); r.selectNodeContents(e); return r.getClientRects().length === 1}"
    )
    screen(page, shots, theme, "adding")
    if theme == "light":
        with page.expect_request("**/api/devices/placement") as placement:
            form.get_by_label("Standort", exact=True).select_option("7")
        assert placement.value.post_data_json["space_id"] == 7
        form.get_by_label("Standort", exact=True).select_option("3")
        expect(form.locator(".primary")).to_be_enabled()
        line.select_option("1")

        def remove_line(route: Route) -> None:
            result = route.fetch().json()
            result["lines"] = result["lines"][1:]
            route.fulfill(json=result)

        page.route("**/api/devices/placement", remove_line, times=1)
        sample.state["revision"] += 1
        fixture.send("changed")
        expect(form).to_contain_text("nicht mehr verfügbar")
        expect(form.locator(".primary")).to_be_disabled()
        sample.state["revision"] += 1
        fixture.send("changed")
        expect(form.locator(".primary")).to_be_enabled()
        number.fill("12")
        expect(form).to_contain_text("bereits vergeben")
        expect(form.locator(".primary")).to_be_disabled()
    name.press_sequentially("Schalter")
    number.press("Control+a")
    number.press_sequentially("98")
    sample.state["revision"] += 1
    with page.expect_response("**/api/devices/placement"):
        fixture.send("changed")
    expect(page.locator(".message")).to_contain_text("geändert")
    expect(name).to_have_value("Schalter")
    expect(number).to_have_value("98")
    page.route(
        "**/api/devices",
        lambda r: r.fulfill(
            status=422, json={"error": {"code": "refused", "text": "Adresse vergeben"}}
        ),
        times=1,
    )
    click(form.locator(".primary"))
    expect(form).to_contain_text("Adresse vergeben")
    expect(number).to_have_value("98")
    expect(name).to_have_value("Schalter")
    number.press("ArrowUp")
    with page.expect_request("**/api/devices") as sending:
        click(form.locator(".primary"))
    assert sending.value.post_data_json["number"] == 99
    expect(page.locator("h1")).to_have_text("Schalter")
    if theme == "light":
        split(page)
        expect(page.locator("h1")).to_have_text(["Schalter", "Schalter"])
        page.keyboard.press("Control+z")
        expect(page.locator("h1")).to_have_text(["Wohnzimmer", "Wohnzimmer"])
    sample.state.update(language="en")
    page.goto(fixture.url)
    click(page.get_by_label("Add Device…", exact=True).first)
    click(button)
    quantity = form.get_by_label("Quantity")
    quantity.press("ArrowUp")
    quantity.press("ArrowUp")
    expect(form.get_by_label("Device number")).to_be_hidden()
    name.press_sequentially("Lamp")
    with page.expect_request("**/api/devices") as sending:
        click(form.locator(".primary"))
    assert "number" not in sending.value.post_data_json
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    expect(page.locator(".work")).to_contain_text("Lamp 3")
    page.route(
        "**/api/devices/placement",
        lambda r: r.fulfill(json=dict(r.fetch().json(), lines=[], automatic=None)),
        times=1,
    )
    click(page.get_by_label("Add Device…", exact=True).first)
    click(button)
    expect(form).to_contain_text("without an address")
    expect(form.get_by_label("Device number")).to_be_hidden()
    if theme == "light":
        attempts: list[object] = []

        def interrupted(route: Route) -> None:
            attempts.append(route.request.post_data_json)
            route.fulfill(status=423, json={"error": {"code": "busy", "text": "Busy"}})

        page.route("**/api/devices", interrupted)
        with page.expect_response("**/api/state"):
            click(form.locator(".primary"))
        expect(form).to_contain_text("Check whether")
        assert len(attempts) == 1
        page.unroute("**/api/devices", interrupted)
        expect(form.locator(".primary")).to_be_enabled()
        expect(form).to_have_js_property("inert", False)
        name.fill("No retry")

        def lost_reply(route: Route) -> None:
            attempts.append(route.request.post_data_json)
            assert route.fetch().ok
            route.abort()

        page.route("**/api/devices", lost_reply)
        with page.expect_response("**/api/state"):
            click(form.locator(".primary"))
        expect(page.locator(".message")).to_contain_text("Connection restored")
        expect(name).to_have_value("No retry")
        assert len(attempts) == 2
        page.unroute("**/api/devices", lost_reply)
    page.keyboard.press("Escape")
    sample.state.update(language="de")


def catalog_navigation(page: Page, fixture: Fixture) -> None:
    """A general catalog shortcut and a room's catalog are distinct history entries."""
    fixture.sample.catalog_size = 501
    workshop(page, fixture)
    page.get_by_label("Gerät hinzufügen …", exact=True).click()
    target = page.locator(".catalog .heading + p")
    expect(target).to_contain_text("Wohnzimmer")
    search = page.locator(".catalogSearch")
    search.fill("Taster 39")
    expect(page.locator(".catalogProduct").first).to_contain_text("Taster 39")
    page.locator(".logo").click()
    shortcuts = page.locator(".shortcuts")
    shortcuts.get_by_label("Produktkatalog", exact=True).click()
    expect(search).to_have_value("")
    expect(target).to_have_count(0)
    page.keyboard.press("Alt+ArrowLeft")
    expect(shortcuts).to_be_visible()
    page.get_by_label("Zurück", exact=True).first.click()
    expect(target).to_contain_text("Wohnzimmer")
    expect(search).to_have_value("Taster 39")
    search.fill("")
    expect(page.locator(".catalogProduct").first).to_contain_text(MARKUP)
    expect(search).to_be_focused()
    work = page.locator(".work")
    work.hover()
    page.mouse.wheel(0, 800)
    expect(work).not_to_have_js_property("scrollTop", 0)
    expect(search).to_be_focused()
    assert page.locator(".catalogProduct").first.evaluate(
        "row => row.parentElement.offsetHeight === 76"
    )
    page.keyboard.press("Alt+ArrowLeft")
    expect(page.locator("h1")).to_have_text("Wohnzimmer")


def online_to_device(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    """A download in the room's catalog becomes addable in place."""
    sample = fixture.sample
    sample.job = None
    sample.catalog_size = 12
    sample.online_loaded = True
    sample.online_local = sample.online_resume = sample.online_failure = False
    sample.state.update(language="de")
    sample.open("Haus.xknx", False)
    page.goto(fixture.url)
    page.get_by_label("Gerät hinzufügen …", exact=True).click()
    target = page.locator(".catalog .heading + p")
    expect(target).to_contain_text("Wohnzimmer")
    tab = page.locator(".catalog").get_by_label("Online", exact=True)
    tab.click()
    search = page.locator(".catalogSearch")
    search.fill("Schalter")
    download = page.get_by_label("Herunterladen", exact=True)
    expect(download).to_be_visible()
    page.get_by_label("Mein Katalog", exact=True).click()
    expect(target).to_contain_text("Wohnzimmer")
    tab.click()
    expect(search).to_have_value("Schalter")
    download.click()
    local = page.locator(".onlineProduct").filter(has_text="Im Katalog")
    add = local.get_by_label("Hinzufügen …", exact=True)
    expect(add).to_be_visible()
    expect(target).to_contain_text("Wohnzimmer")
    assert local.evaluate("""entry => {
        const row = entry.parentElement.getBoundingClientRect()
        return [...entry.querySelectorAll("small,button")].every(e => {
            const box = e.getBoundingClientRect()
            return box.top >= row.top && box.bottom <= row.bottom
                && box.left >= row.left && box.right <= row.right
        })
    }""")
    screen(page, shots, theme, "online-add")
    page.locator('[data-tab="groups"]').click()
    page.keyboard.press("Alt+ArrowLeft")
    expect(search).to_have_value("Schalter")
    expect(target).to_contain_text("Wohnzimmer")
    if not theme.startswith("mobile"):
        split(page)
        expect(target).to_have_count(2)
        expect(target.last).to_contain_text("Wohnzimmer")
        expect(add).to_have_count(2)
        edge = page.locator(".desktop [role=separator]")
        x, y = centre(edge)
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 240, y, steps=6)
        page.mouse.up()
        expect(
            page.locator(".pane").last.locator(".h132 .onlineProduct").first
        ).to_be_visible()
        expect(search.last).to_have_value("Schalter")
    add.last.click()
    form = page.locator("dialog[open] form")
    expect(form).to_contain_text("Taster 1")
    expect(form.get_by_label("Standort", exact=True)).to_have_value("3")
    expect(form.get_by_label("Gerätenummer")).to_have_value("22")
    name = form.get_by_label("Name", exact=True)
    name.fill("Leselicht")
    if not theme.startswith("mobile"):
        # The modal owns pointer input. Resize the split through its viewport.
        page.set_viewport_size(dict(width=1120, height=850))
        expect(name).to_be_focused()
        expect(name).to_have_value("Leselicht")
        expect(form.get_by_label("Standort", exact=True)).to_have_value("3")
        page.set_viewport_size(dict(width=1600, height=1000))
    with page.expect_request("**/api/devices") as sending:
        form.locator(".primary").click()
    body = sending.value.post_data_json
    assert (
        body["space_id"],
        body["product_ref_id"],
        body["hardware2program_ref_id"],
    ) == (3, "1", "hp")
    expect(page.locator("h1")).to_have_text("Leselicht")
    page.keyboard.press("Control+z")
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    expect(page.locator(".deviceInfo, .face")).to_have_count(3)
    if not theme.startswith("mobile"):
        page.locator(".desktop [role=separator]").dblclick()


def online_catalog(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    sample = fixture.sample
    sample.job = None
    sample.catalog_size = 501
    sample.online_loaded = sample.online_local = False
    sample.online_resume = sample.online_failure = False
    requests: list[tuple[str, str]] = []

    def record(request: Request) -> None:
        requests.append((request.method, request.url))

    def transfers() -> list[str]:
        return [
            url.split("/")[-1]
            for method, url in requests
            if method == "POST" and "/catalog/online/" in url
        ]

    page.on("request", record)
    workshop(page, fixture)
    if theme.startswith("mobile"):
        page.get_by_label("Gebäude", exact=True).last.click()
    page.get_by_role("button", name="Produktkatalog").last.press("Enter")
    tab = page.locator(".catalog").get_by_label("Online", exact=True)
    tab.press("Enter")
    expect(tab).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".catalog")).to_contain_text("onlinecatalog.knx.org")
    expect(page.locator(".catalog")).to_contain_text("update.knx.org")
    screen(page, None, theme, "online-empty")
    if shots:
        # Hiding the caret would leave an inline style on the search field.
        page.screenshot(path=shots / f"online-empty-{theme}.png", caret="initial")
    assert not transfers()
    expect(page.get_by_label("Produktliste laden")).to_have_class("primary")
    page.get_by_label("Produktliste laden").press("Enter")
    search = page.locator(".catalogSearch")
    expect(search).to_be_visible()
    expect(page.get_by_label("Aktualisieren", exact=True)).to_have_class("outline")
    if theme == "light":
        held: list[Route] = []
        path = "**/api/catalog/online/products?q=old&*"
        page.route(path, lambda route: held.append(route), times=1)
        with page.expect_request(path):
            search.fill("old")
        search.press("Control+a")
    else:
        search.press("End")
    page.keyboard.type("Schalter")
    expect(page.get_by_text("1 weiterer ausgeblendet")).to_be_visible()
    if theme == "light":
        with page.expect_response(path):
            held[0].continue_()
        page.wait_for_timeout(100)
        expect(search).to_have_value("Schalter")
    expect(page.get_by_text("Externe Software erforderlich")).to_be_visible()
    page.get_by_label("Alle anzeigen", exact=True).press("Enter")
    expect(page.get_by_text("Schalter 3", exact=True)).to_be_visible()
    assert transfers() == ["refresh"]
    screen(page, shots, theme, "online")
    page.get_by_label("Herunterladen", exact=True).first.press("Enter")
    expect(page.get_by_text("Im Katalog", exact=True)).to_be_visible()
    assert transfers() == ["refresh", "download"]
    if theme == "light":
        page.locator('[data-tab="groups"]').click()
        page.get_by_label("Zurück", exact=True).click()
        expect(search).to_have_value("Schalter")
        expect(tab).to_have_attribute("aria-pressed", "true")
        expect(page.get_by_text("Schalter 3", exact=True)).to_be_visible()
        page.get_by_label("Aktualisieren", exact=True).click()
        page.get_by_label("Abbrechen").click()
        bar = page.locator(".catalogJob")
        expect(bar).to_contain_text("Wird abgebrochen")
        expect(bar).to_contain_text("Abgebrochen")
        sample.online_failure = True
        expect(page.get_by_label("Fortsetzen")).to_have_class("primary")
        page.get_by_label("Fortsetzen").click()
        expect(bar).to_contain_text("Dienst nicht erreichbar")
        split(page)
        expect(search).to_have_count(2)
        expect(search.last).to_have_value("Schalter")
        page.locator(".pane").last.get_by_label("Mein Katalog").click()
        expect(search.first).to_have_value("Schalter")
        expect(search.last).to_have_value("")
        sample.state.update(language="en")
        sample.job = None
        page.reload()
        page.locator(".rail").get_by_label("Product Catalog").click()
        tab.click()
        expect(tab).to_have_attribute("aria-pressed", "true")
        expect(page.get_by_label("My Catalog")).to_be_visible()
        search.fill("Schalter 3")
        expect(page.get_by_label("Download", exact=True)).to_be_visible()
    page.remove_listener("request", record)


def local_catalog(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    sample = fixture.sample
    sample.job = None
    sample.catalog_size = 501
    workshop(page, fixture)
    if theme.startswith("mobile"):
        page.get_by_label("Gebäude", exact=True).last.click()
    page.get_by_role("button", name="Produktkatalog").last.press("Enter")
    rows = page.locator(".catalogProduct")
    expect(rows.first).to_contain_text(MARKUP)
    expect(rows.locator("img")).to_have_count(0)
    screen(page, shots, theme, "catalog")
    search = page.locator(".catalogSearch")
    search.press("End")
    page.keyboard.type("Taster 39")
    expect(rows.first).to_contain_text("Taster 39")
    fixture.send("changed")
    page.wait_for_timeout(300)
    expect(search).to_be_focused()
    expect(search).to_have_value("Taster 39")
    search.press("Control+a")
    search.press("Backspace")
    search.press("Tab")
    page.keyboard.press("ArrowDown")
    expect(page.locator(".catalogCount")).to_have_text("251 Produkte")
    if theme != "light":
        return
    more = page.get_by_label("Weitere anzeigen")
    page.keyboard.press("Tab")
    expect(rows.first.get_by_label("Hinzufügen …")).to_be_focused()
    more.focus()
    expect(more).to_be_focused()
    before = page.locator(".work").evaluate("e => e.scrollTop")
    more.press("Enter")
    expect(more).to_be_hidden()
    assert (
        before > 0
        and abs(page.locator(".work").evaluate("e => e.scrollTop") - before) < 2
    )
    page.locator('[data-tab="groups"]').click()
    page.get_by_label("Zurück", exact=True).click()
    expect(page.locator(".catalogCount")).to_have_text("251 Produkte")
    assert abs(page.locator(".work").evaluate("e => e.scrollTop") - before) < 2
    search.fill("Taster 4")
    page.locator('[data-tab="groups"]').click()
    page.get_by_label("Zurück", exact=True).click()
    expect(search).to_have_value("Taster 4")
    search.fill("")

    def upload(name: str) -> None:
        with page.expect_file_chooser() as picker:
            page.get_by_label("Produktdatei hochladen …").press("Enter")
        picker.value.set_files(
            dict(
                name=name + ".knxprod",
                mimeType="application/octet-stream",
                buffer=b"data",
            )
        )
        expect(page.locator("progress")).to_be_visible()

    upload("good")
    expect(page.locator(".catalogJob")).to_contain_text(
        "2 neue Produkte, 1 schon vorhanden"
    )
    upload("bad")
    expect(page.locator(".catalogJob")).to_contain_text("Datei beschädigt")
    upload("slow")
    page.locator('[data-tab="groups"]').click()
    expect(page.locator("progress")).to_have_count(0)
    page.wait_for_timeout(600)
    done = sample.job["done"]
    page.wait_for_timeout(600)
    assert sample.job["done"] == done
    page.get_by_label("Zurück", exact=True).click()
    expect(page.locator("progress")).to_be_visible()
    page.reload()
    page.locator(".rail").get_by_label("Produktkatalog").click()
    expect(page.locator("progress")).to_be_visible()
    page.get_by_label("Abbrechen").click()
    expect(page.locator(".catalogJob")).to_contain_text("Abgebrochen")
    upload("slow")
    split(page)
    expect(search).to_have_count(2)
    search.last.fill("Taster 8")
    expect(search.first).to_have_value("")
    expect(page.locator("progress")).to_have_count(2)
    page.get_by_label("Abbrechen").last.click()
    expect(page.locator("progress")).to_have_count(0)
    sample.state.update(language="en")
    sample.job = None
    sample.catalog_size = 0
    page.reload()
    page.locator(".rail").get_by_label("Product Catalog").click()
    expect(page.get_by_text("The catalog is empty.")).to_be_visible()
    expect(page.get_by_label("Upload Product File…")).to_be_visible()


def found_rows(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    import page_parameters

    page_parameters.form(page, fixture)
    for query in ("Zyklisch senden", "Helligkeit", "K1 · Wert", "Nachlauf"):
        page.get_by_role("button", name="Parameter suchen …").click()
        page.locator("dialog input").fill(query)
        page.locator("dialog .results button").first.press("Enter")
        row = page.locator(".param.found")
        expect(row).to_be_in_viewport()
        expect(row).to_have_css("outline-style", "none")
        expect(row).to_have_css("box-shadow", re.compile("inset"))
        assert row.evaluate("""row => {
            const frame = row.getBoundingClientRect()
            const label = row.querySelector(".name:not([hidden]) > span")
            const entry = row.querySelector(".entry")
            const control = entry.querySelector(".control")
            const text = label?.getBoundingClientRect()
            const previous = row.previousElementSibling?.querySelector(".control")
            const boxes = () => [entry, control, previous].filter(Boolean)
                .map(e => e.getBoundingClientRect().toJSON())
            const before = boxes()
            row.classList.remove("found")
            const plain = boxes()
            row.classList.add("found")
            return (!text || text.left - frame.left >= 11)
                && (!previous || previous.getBoundingClientRect().bottom <= frame.top)
                && JSON.stringify(before) === JSON.stringify(plain)
        }"""), query
        if query == "Helligkeit":
            screen(page, shots, theme, "found")
        elif query == "K1 · Wert":
            screen(page, shots, theme, "found-cell")


def resize_panes(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    split(page)
    edge = page.locator(".desktop [role=separator]")
    for vertical in (True, False):
        expect(edge).to_have_attribute(
            "aria-orientation", "vertical" if vertical else "horizontal"
        )
        expect(edge).to_have_attribute("aria-valuenow", "50")
        edge.press("ArrowRight" if vertical else "ArrowDown")
        assert float(edge.get_attribute("aria-valuenow") or 0) > 50
        x, y = centre(edge)
        page.mouse.move(x, y)
        page.mouse.down()
        try:
            page.mouse.move(x + 20, y + 20, steps=4)
            name = "Villa" if vertical else "Anbau"
            fixture.sample.data["spaces"][0]["name"] = name
            fixture.send("changed")
            expect(node(page, name)).to_be_visible()
            page.mouse.move(x + 100, y + 100, steps=5)
        finally:
            page.mouse.up()
        expect(edge).to_have_attribute(
            "aria-valuenow", re.compile(r"^(5[6-9]|[6-9]\d)$")
        )
        if not vertical:
            edge.dblclick()
            expect(edge).to_have_attribute("aria-valuenow", "50")
        page.get_by_label("Anordnung ändern …").last.click()
        page.get_by_role(
            "button", name="Übereinander" if vertical else "Nebeneinander"
        ).click()
    expect(edge).to_have_attribute("aria-orientation", "vertical")
    assert float(edge.get_attribute("aria-valuenow") or 0) > 55
    edge.dblclick()
    page.set_viewport_size(dict(width=400, height=850))
    expect(edge).not_to_be_visible()
    page.set_viewport_size(dict(width=1600, height=1000))


def dock_position(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    room = fixture.sample.room_of(4)
    assert room
    fixture.sample.device(room, 401, "Viele Tasten", "1.1.40", [0] * 80)
    page.reload()
    links_of(page)
    page.locator("[data-source]").first.click()

    def positions(pane: Locator, capture: bool = False) -> None:
        panel = pane.locator(".partners")
        expect(panel).to_be_visible()
        for part in (0, 0.5, 1):
            pane.locator(".work").evaluate(
                "(e,p) => e.scrollTop = p*(e.scrollHeight-e.clientHeight)", part
            )
            for _ in range(2):
                folded = panel.get_by_label("Aufklappen").is_visible()
                if capture and part == 1:
                    screen(page, shots, theme, "end-folded" if folded else "end-open")
                panel.get_by_label("Aufklappen" if folded else "Zuklappen").click()
                assert pane.evaluate("""p => {
                    const box = p.querySelector('.dock').getBoundingClientRect()
                    return Math.abs(box.bottom - p.getBoundingClientRect().bottom) < 1
                      && box.top >= p.querySelector('.work').getBoundingClientRect().top
                }""")

    positions(page.locator(".pane"))
    clear(page)
    banks(page, 0, 6)
    page.locator("[data-source]").first.click()
    positions(page.locator(".pane"), True)
    if theme == "light":
        split(page)
        for orientation in ("vertical", "horizontal"):
            edge = page.locator(".desktop [role=separator]")
            expect(edge).to_have_attribute("aria-orientation", orientation)
            edge.press("ArrowRight" if orientation == "vertical" else "ArrowDown")
            old = page.locator(".pane").last.locator(".board").element_handle()
            assert old
            fixture.send("changed")
            old.wait_for_element_state("hidden")
            positions(page.locator(".pane").last)
            edge.dblclick()
            page.get_by_label("Anordnung ändern …").last.click()
            page.get_by_role(
                "button",
                name="Übereinander" if orientation == "vertical" else "Nebeneinander",
            ).click()


def channel_target(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    room = fixture.sample.room_of(4)
    assert room
    fixture.sample.device(room, 402, "Langer Aktor", "1.1.41", [1] * 8 + [0] * 65, True)
    channels = fixture.sample.data["devices"][402]["points"]
    for i, channel in enumerate(channels):
        channel["label"] = f"Ausgang {i + 1}"
    page.reload()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    open_device(page, "Langer Aktor")
    page.get_by_label("Verbinden · Ausgang 4", exact=True).click()
    expect(page.locator("[data-target].ison")).to_be_focused()
    expect(page.locator("[data-toggle]")).to_have_attribute("aria-expanded", "true")
    expect(page.locator(".partners")).to_contain_text("1/0/1")
    page.keyboard.press("Control+k")
    expect(page.locator("dialog #query")).to_be_focused()
    page.keyboard.press("Escape")
    page.get_by_label("Zurück", exact=True).click()
    page.locator(".heading .primary").click()
    free = page.locator("[data-target]").filter(has_text="Ausgang 9")
    expect(free).to_be_in_viewport()
    expect(free).to_be_focused()
    expect(page.locator(".port.ison")).to_have_count(0)


def distant_channel(page: Page, fixture: Fixture) -> Locator:
    workshop(page, fixture)
    room = fixture.sample.room_of(4)
    assert room
    fixture.sample.device(room, 401, "Viele Tasten", "1.1.40", [0] * 80)
    page.reload()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    open_device(page, "Viele Tasten")
    work = page.locator(".work")
    expect(work.locator(".option").first).to_be_visible()
    work.evaluate("e => e.scrollTop = 4700")
    action = page.get_by_label("Verbinden · Wippe 55", exact=True)
    expect(action).to_be_visible()
    return action


def channel_order(page: Page, fixture: Fixture) -> None:
    distant_channel(page, fixture).click()
    expect(page.locator(".port.ison")).to_be_focused()
    page.locator(".work").evaluate("e => e.scrollTop = 0")
    with page.expect_response("**/links/candidates"):
        page.locator("[data-source]").first.click()
    expect(page.locator("[data-target]").first).to_be_in_viewport()


def channel_refresh(page: Page, fixture: Fixture) -> None:
    distant_channel(page, fixture).click()
    tile = page.locator(".port.ison")
    expect(tile).to_be_focused()
    work = page.locator(".work")
    top = work.evaluate("e => e.scrollTop += 128")
    reload_board(page, fixture)
    expect(tile).to_be_focused()
    expect(work).to_have_js_property("scrollTop", top)


def channel_focus(page: Page, fixture: Fixture) -> None:
    distant_channel(page, fixture).click()
    expect(page.locator(".port.ison")).to_be_focused()
    held: list[Route] = []
    page.route("**/links/candidates", lambda r: held.append(r), times=1)
    old = page.locator(".board").element_handle()
    assert old
    with page.expect_request("**/links/candidates"):
        fixture.send("changed")
    page.keyboard.press("Tab")
    focus = page.evaluate("document.activeElement.ariaLabel")
    assert focus
    held[0].continue_()
    old.wait_for_element_state("hidden")
    expect(page.locator(":focus")).to_have_attribute("aria-label", focus)


def channel_dialog(page: Page, fixture: Fixture) -> None:
    action = distant_channel(page, fixture)
    held: list[Route] = []
    page.route("**/links/candidates", lambda r: held.append(r), times=1)
    with page.expect_request("**/links/candidates"):
        action.click()
    page.keyboard.press("Control+k")
    expect(page.locator("#query")).to_be_focused()
    held[0].continue_()
    expect(page.locator(".board")).to_be_visible()
    page.keyboard.press("Escape")
    work = page.locator(".work")
    work.hover()
    page.mouse.wheel(0, 200)
    expect(work).not_to_have_js_property("scrollTop", 0)
    top = work.evaluate("e => e.scrollTop")
    reload_board(page, fixture)
    expect(work).to_have_js_property("scrollTop", top)


def channel_direction(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    room = fixture.sample.room_of(4)
    assert room
    fixture.sample.device(room, 402, "Aktor Nord", "1.1.41", [0], load=True)
    point = fixture.sample.data["devices"][402]["points"][0]
    point.update(side="unknown", main_source_id=point["main_target_id"])
    point["objects"][0].update(can_send=True)
    page.reload()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    open_device(page, "Aktor Nord")
    page.locator(".heading .primary").click()
    expect(page.locator("[data-target]:focus")).to_contain_text("Kanal 1")


def home_error(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.locator(".logo").click()
    require_password(page)
    page.locator(".files .option").first.click()
    page.locator("[type=password]").fill("wrong")
    page.route(
        "**/project/open",
        lambda r: r.fulfill(
            status=422, json={"error": {"code": "refused", "text": "Falsches Passwort"}}
        ),
        times=1,
    )
    # A refresh already in flight can meet the server's file lock while opening.
    page.route(
        "**/api/files",
        lambda r: r.fulfill(
            status=423, json={"error": {"code": "busy", "text": "Belegt"}}
        ),
        times=1,
    )
    with page.expect_response("**/api/files"):
        fixture.send("changed")
    page.locator("form .primary").click()
    expect(page.locator("[type=password]")).to_be_focused()
    fixture.sample.data["spaces"][0]["name"] = "Anbau"
    fixture.send("changed")
    expect(node(page, "Anbau")).to_be_visible()
    expect(page.locator("form [role=alert]")).to_have_text("Falsches Passwort")


def home_live(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.locator(".logo").click()
    require_password(page)
    page.locator(".files .option").first.click()
    field = page.locator("[type=password]").first
    field.fill("test value")
    for _ in range(2):
        with page.expect_response("**/api/files"):
            page.locator(".rail").get_by_label("Gebäude", exact=True).click()
        expect(field).to_have_value("test value")
    split(page)
    expect(page.locator(".files")).to_have_count(2)
    expect(field).to_have_value("test value")
    expect(page.locator("[type=password]")).to_have_count(1)
    page.locator(".shortcuts").last.get_by_text("Gebäude", exact=True).click()
    expect(page.locator(".pane").last.locator("h1")).to_have_text("Wohnzimmer")
    expect(field).to_have_value("test value")
    assert page.locator(".pane").first.evaluate(
        "e => !JSON.stringify(e.route).includes('test value')"
    )


def home_pin(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    split(page)
    first, second = page.locator(".pane").all()
    second.get_by_label("Ansicht fixieren").click()
    page.locator(".logo").click()
    expect(first.locator(".files")).to_be_visible()
    expect(second.locator("h1")).to_have_text("Wohnzimmer")
    first.get_by_label("Zurück", exact=True).click()
    second.locator("h1").click()
    page.locator(".project").click()
    expect(first.locator(".files")).to_be_visible()
    expect(second.locator("h1")).to_have_text("Wohnzimmer")


def home_pending(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    page.locator(".logo").click()
    held: list[Route] = []
    page.route("**/api/files", lambda r: held.append(r), times=1)
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Hochladen", exact=True).click()
    with page.expect_request("**/api/files"):
        chooser.value.set_files(
            {
                "name": "Pending.xknx",
                "mimeType": "application/octet-stream",
                "buffer": b"fixture",
            }
        )
    split(page)
    expect(page.locator(".files")).to_have_count(2)
    with page.expect_response("**/api/files"):
        held[0].continue_()
    expect(page.locator("h1").first).to_have_text("Wohnzimmer")
    assert fixture.sample.last_open == {"name": "Pending.xknx", "copy": False}
    fixture.sample.files.remove("Pending.xknx")


def upload_during_undo(page: Page, fixture: Fixture) -> None:
    workshop(page, fixture)
    sample = fixture.sample
    sample.history.append(sample.data.copy())
    sample.state["undo"] = "Edit"
    page.reload()
    pending: list[Route] = []
    page.route("**/api/undo", lambda route: pending.append(route), times=1)
    with page.expect_request("**/api/undo"):
        page.locator(".work").press("Control+z")
    if page.locator(".tabs .mobile").first.is_visible():
        page.locator(".tabs .mobile").first.click()
    page.locator(".project").click()
    require_password(page)
    page.locator(".start input[type=file]").set_input_files(
        {
            "name": "Protected.xknx",
            "mimeType": "application/octet-stream",
            "buffer": b"test",
        }
    )
    expect(page.locator(".files")).to_contain_text("Protected.xknx")
    pending[0].continue_()
    expect(page.locator(".open input[type=password]")).to_be_focused()
    sample.files.remove("Protected.xknx")


def home_upload(page: Page, fixture: Fixture) -> None:
    import tempfile

    workshop(page, fixture)
    page.locator(".logo").click()
    with tempfile.TemporaryDirectory(dir=Path.home() / ".cache") as path:
        file = Path(path) / "Again.xknx"
        file.write_bytes(b"fixture")
        for _ in range(2):
            with page.expect_file_chooser() as chooser:
                page.get_by_role("button", name="Hochladen", exact=True).click()
            with page.expect_response(
                lambda r: r.url.endswith("/files") and r.request.method == "POST"
            ):
                chooser.value.set_files(file)
            expect(page.locator("h1")).to_have_text("Wohnzimmer")
            assert fixture.sample.last_open == {"name": file.name, "copy": False}
            page.locator(".logo").click()
            fixture.sample.files.remove(file.name)


def scrollbar_edges(page: Page, fixture: Fixture) -> None:
    tree = long_tree(page, fixture)
    split(page)
    work = page.locator(".work").first
    expect(work.locator(".deviceInfo, .face").first).to_be_visible()
    for box in (tree, work):
        assert box.evaluate("""e => {
            const rect=e.getBoundingClientRect()
            return e.scrollHeight > e.clientHeight && Array.from({length:12},(_,i)=>
                document.elementFromPoint(rect.left+e.clientLeft+e.clientWidth+i,rect.top+50)
            ).every(n=>n===e)
        }""")
        x, y = box.evaluate("""e => {
            const rect=e.getBoundingClientRect()
            return [rect.left+e.clientLeft+e.clientWidth+9,rect.top+30]
        }""")
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x, y + 80, steps=6)
        page.mouse.up()
        expect(box).not_to_have_js_property("scrollTop", 0)


def forced_found(page: Page, fixture: Fixture) -> None:
    import page_parameters

    page_parameters.form(page, fixture)
    page.emulate_media(forced_colors="active")
    try:
        page.get_by_role("button", name="Parameter suchen …").click()
        page.locator("dialog input").fill("Nachlauf")
        page.locator("dialog .results button").first.press("Enter")
        expect(page.locator(".param.found")).to_have_css("outline-style", "solid")
    finally:
        page.emulate_media(forced_colors="none")


def channel_jump(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    room = fixture.sample.room_of(4)
    assert room
    fixture.sample.device(room, 401, "Viele Tasten", "1.1.40", [0] * 80)
    page.reload()
    expect(page.locator("h1")).to_have_text("Wohnzimmer")
    open_device(page, "Viele Tasten")
    if theme == "light":
        split(page)
    pane = page.locator(".pane:visible").last
    work = pane.locator(".work")
    expect(work.locator(".option").first).to_be_visible()
    work.evaluate("e => e.scrollTop = 4700")
    action = pane.get_by_label("Verbinden · Wippe 55", exact=True)
    expect(action).to_be_visible()
    position = work.evaluate("e => e.scrollTop")
    assert action.evaluate("""button => {
        const bounds = button.getBoundingClientRect()
        const range = document.createRange()
        range.selectNodeContents(button.lastChild)
        const text = range.getBoundingClientRect()
        return text.left - bounds.left >= 10 && bounds.right - text.right >= 10
    }""")
    screen(page, shots, theme, "channel-actions")
    action.click()
    tile = pane.locator("[data-source].ison")
    expect(tile).to_contain_text("Wippe 55")
    expect(tile).to_be_focused()
    expect(tile).to_be_in_viewport()
    screen(page, shots, theme, "chosen-channel")
    reload_board(page, fixture)
    expect(tile).to_be_in_viewport()
    expect(tile).to_be_focused()
    pane.locator(".picked").get_by_label("Partner suchen").press("Enter")
    expect(page.locator("dialog #query")).to_be_focused()
    page.keyboard.press("Escape")
    pane.get_by_label("Zurück", exact=True).click()
    expect(action).to_be_in_viewport()
    assert abs(work.evaluate("e => e.scrollTop") - position) < 2


def additional_text(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    workshop(page, fixture)
    device = fixture.sample.data["devices"][4]
    note = "Eingang Nord"
    device["points"][0]["additional_text"] = note
    device["pages"][0]["additional_text"] = note
    page.reload()
    page.locator(".deviceInfo, .face").first.click()
    expect(page.locator(".work .option").first).to_contain_text(note)
    screen(page, shots, theme, "additional-device")
    page.locator('[data-tab="parameters"]').click()
    expect(page.locator(".heading")).to_contain_text(note)
    screen(page, shots, theme, "additional-form")
    dialog = links_of(page)
    expect(page.locator("[data-source]").first).to_contain_text(note)
    screen(page, shots, theme, "additional-links")
    page.get_by_label("Details · Wippe 1", exact=True).click()
    expect(dialog).to_contain_text(note)
    screen(page, shots, theme, "additional-details")
    page.keyboard.press("Escape")
    page.locator("[data-target]").first.click()
    page.locator(".picked").get_by_label("Quelle suchen", exact=True).click()
    dialog.locator("input").fill(note)
    expect(dialog.locator(".option").first).to_contain_text(note)
    screen(page, shots, theme, "additional-search")
    page.keyboard.press("Escape")


def home_page(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    workshop(page, fixture)
    page.locator(".deviceInfo, .face").first.click()
    if theme.startswith("mobile"):
        page.get_by_label("Gebäude", exact=True).last.click()
        page.locator(".project").click()
    else:
        page.locator(".logo").click()
    expect(page.locator(".work .files")).to_be_visible()
    expect(page.locator("dialog[open]")).to_have_count(0)
    assert page.locator(".work .hint + .primary").first.evaluate(
        "b => b.getBoundingClientRect().top - b.previousElementSibling.getBoundingClientRect().bottom >= 12"
    )
    screen(page, shots, theme, "home")
    page.get_by_label("Zurück", exact=True).first.click()
    expect(page.locator("h1")).to_have_text("Taster Eingang")
    if not theme.startswith("mobile"):
        page.locator(".project").click()
        page.locator(".work").get_by_text("Fortsetzen", exact=True).first.click()
        expect(page.locator("h1")).to_have_text("Taster Eingang")


def home_history(page: Page, fixture: Fixture) -> None:
    form(page, fixture)
    delay = page.locator(".param input").last
    delay.fill("88")
    page.locator(".logo").click()
    dialog = page.locator("dialog[open]")
    expect(dialog).to_contain_text("Entwurf")
    dialog.get_by_label("Abbrechen").click()
    expect(delay).to_have_value("88")
    split(page)
    first, second = page.locator(".pane").all()
    page.locator(".logo").press("Enter")
    expect(second.locator(".files")).to_be_visible()
    second.locator(".files .option").first.click()
    expect(dialog).to_contain_text("Entwurf")
    page.keyboard.press("Escape")
    expect(first.locator(".param input").last).to_have_value("88")
    second.get_by_role("button", name="Projekt prüfen", exact=True).click()
    expect(second.locator(".findings")).to_be_visible()
    checks: list[str] = []
    page.on(
        "request", lambda r: checks.append(r.url) if r.url.endswith("/check") else None
    )
    page.locator(".logo").click()
    expect(second.locator(".shortcuts")).to_contain_text("Fehler")
    expect(second.locator(".shortcuts")).to_contain_text("Warnung")
    assert not checks
    page.get_by_label("Menü", exact=True).click()
    expect(dialog).to_contain_text("Klassische Oberfläche")
    expect(dialog).not_to_contain_text("Projekt öffnen")
    page.keyboard.press("Escape")


def scrollbars(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    if theme.startswith("mobile"):
        return
    tree = long_tree(page, fixture)
    expect(tree).to_be_visible()
    work = page.locator(".work")
    for scroller in (tree, work):
        assert scroller.evaluate("e => e.scrollHeight > e.clientHeight")
        assert (
            scroller.evaluate("e => getComputedStyle(e, '::-webkit-scrollbar').width")
            == "12px"
        )
        assert scroller.evaluate("""e => {
            const style = getComputedStyle(e, "::-webkit-scrollbar-thumb")
            return parseFloat(style.borderLeftWidth) + parseFloat(style.borderRightWidth) === 6
        }""")
        scroller.hover()
        page.mouse.wheel(0, 300)
        expect(scroller).not_to_have_js_property("scrollTop", 0)
    assert tree.evaluate("""e => Math.abs(e.querySelector('.branch').getBoundingClientRect().right
        - e.getBoundingClientRect().left - e.clientWidth) < 1""")
    screen(page, shots, theme, "scrollbars")
    page.emulate_media(forced_colors="active")
    try:
        assert (
            tree.evaluate("e => getComputedStyle(e, '::-webkit-scrollbar').width")
            != "12px"
        )
    finally:
        page.emulate_media(forced_colors="none")


def matching_house(page: Page, fixture: Fixture) -> None:
    from fake_server import BLANK

    workshop(page, fixture)
    devices = fixture.sample.data["devices"]
    devices[4]["same_count"] = 4
    fixture.sample.data["same"] = dict(
        devices=[
            dict(
                id=i,
                name="Klimagateway",
                room={
                    4: "Wohnzimmer",
                    5: "Arbeitszimmer",
                    8: "Küche",
                    6: "Schlafzimmer",
                }[i],
                address=devices[i]["card"]["address"],
                problem="",
            )
            for i in (4, 5, 8, 6)
        ],
        rows=[
            dict(
                page="Kanal 1",
                field=dict(
                    BLANK,
                    ref_id=str(i),
                    label=["Einschaltverzögerung", "Nachlaufzeit", "Sendeintervall"][i]
                    if i < 3
                    else "Verzögerung " + str(i),
                    kind="number",
                    editable=True,
                    value="1",
                    shown="1",
                    unit="s",
                ),
                values=["1", "1", "2" if i < 3 else "1", "1"],
                shown=["1", "1", "2" if i < 3 else "1", "1"],
                editable=[True] * 4,
            )
            for i in range(150)
        ],
    )
    open_device(page, "Taster Eingang")
    page.get_by_role("button", name="4 gleiche Geräte").click()
    expect(page.locator(".sameLabel")).to_have_count(3)


def matching_selection(page: Page, fixture: Fixture) -> None:
    matching_house(page, fixture)
    data = fixture.sample.data["same"]
    data["devices"][3]["problem"] = "Produktdaten fehlen."
    for row in data["rows"]:
        row["values"][3] = row["shown"][3] = None
    data["rows"][3]["values"][1] = data["rows"][3]["shown"][1] = None
    page.reload()
    expect(page.locator(".sameLabel")).to_have_count(4)
    boxes = page.locator(".sameDevice input[type=checkbox]")
    boxes.nth(2).uncheck()
    expect(page.locator(".sameLabel")).to_have_count(1)
    boxes.nth(1).uncheck()
    expect(page.locator(".sameList")).to_contain_text("Alle Einstellungen sind gleich.")


def matching_scroll(page: Page, fixture: Fixture, size: int) -> None:
    matching_house(page, fixture)
    data = fixture.sample.data["same"]
    for i in range(4, size):
        data["devices"].append(
            dict(
                id=i + 100,
                name="Klimagateway",
                room=f"Raum {i}",
                address=f"1.2.{i}",
                problem="",
            )
        )
    for row in data["rows"]:
        for key in ("values", "shown", "editable"):
            row[key].extend([row[key][0]] * (size - 4))
    page.reload()
    page.locator(".sameLabel").first.wait_for()
    table = page.locator(".sameList")
    before = table.evaluate("e=>e.getBoundingClientRect().left")
    table.evaluate("e=>e.scrollLeft=e.scrollWidth")
    assert table.evaluate(
        "e=>e.scrollLeft>0 && e.closest('.work').scrollWidth<=e.closest('.work').clientWidth"
    )
    for selector in (".sameHead b", ".sameLabel"):
        assert (
            abs(
                page.locator(selector).first.evaluate(
                    "e=>e.getBoundingClientRect().left"
                )
                - before
            )
            < 2
        )


def matching_first_column(page: Page, fixture: Fixture) -> None:
    """Parameter names stay readable beside the values that scroll below them."""
    matching_house(page, fixture)
    data = fixture.sample.data["same"]
    for device in data["devices"]:
        device["name"] = "Glastaster II Smart mit Temperatursensor " + device["address"]
    for row in data["rows"][:2]:
        row["editable"][1] = False
    page.reload()
    label = page.locator(".sameLabel:disabled").first
    label.wait_for()
    table = page.locator(".sameList")
    table.evaluate("e=>e.scrollLeft=150")
    # The locked label hides the value below it instead of showing it through.
    assert label.evaluate(
        "e=>{const s=getComputedStyle(e);return s.opacity==='1'&&!s.backgroundColor.endsWith(', 0)')}"
    )
    expect(label).to_have_attribute(
        "title", re.compile("Nicht für alle ausgewählten Geräte verfügbar")
    )
    assert (
        label.locator("small").evaluate("e=>getComputedStyle(e).textOverflow")
        == "ellipsis"
    )
    # The page heading stays in view, and the lines reach the last column.
    left = table.evaluate("e=>e.getBoundingClientRect().left")
    heading = page.locator(".samePage span").first.bounding_box()
    assert heading and abs(heading["x"] - left - 10) < 2
    assert table.evaluate(
        "e=>e.querySelector('.sameRows .line').getBoundingClientRect().width>=e.scrollWidth-1"
    )
    expect(page.locator(".sameHead b").nth(1)).to_have_attribute(
        "title", re.compile("Glastaster II Smart mit Temperatursensor")
    )


def matching_preview(page: Page, fixture: Fixture) -> None:
    matching_house(page, fixture)
    page.evaluate("""() => {
      const original=window.fetch
      window.calls=[]
      window.fetch=async (path,options)=>{
        if (!path.endsWith("/preview")) return original(path,options)
        const n=calls.push(JSON.parse(options.body))
        if (n===1) await new Promise(resolve=>window.release=resolve)
        return Response.json({token:String(n),devices:[{id:5,changes:[["Nachlaufzeit","5 s",n+" s"]],lost:["1.1.13 #3 Status → 1/2/5 Heizung"],refused:[]}]})
      }
    }""")
    page.locator(".work .heading .primary").click()
    wait_until(page, "calls.length===1")
    checks = page.locator("dialog .sameTick input")
    checks.last.uncheck()
    checks.last.check()
    checks.last.uncheck()
    page.wait_for_timeout(350)
    assert page.evaluate("calls.length") == 1
    expect(page.locator("dialog .primary")).to_be_disabled()
    page.evaluate("release()")
    expect(page.locator(".sameDelta")).to_contain_text("2 s")
    assert page.evaluate("calls[1].refs") == ["0", "1"]
    expect(page.locator(".sameChanges h3")).to_contain_text("Arbeitszimmer")
    expect(page.locator("dialog .sameTick").first).to_contain_text("Arbeitszimmer")
    checks.last.check()
    expect(page.locator("dialog .primary")).to_be_disabled()
    page.keyboard.press("Escape")
    page.wait_for_timeout(350)
    assert page.evaluate("calls.length") == 2


def own_device_text(page: Page, fixture: Fixture) -> None:
    """Devices of one product are told apart by the person's own text everywhere."""
    matching_house(page, fixture)
    living = fixture.sample.data["spaces"][0]["children"][0]["children"][0]
    texts = {"Taster Eingang": "Neben der Tür", "Taster Sofa": "Hinter dem Sofa"}
    for device in living["children"]:
        if device["name"] in texts:
            device["description"] = texts[device["name"]]
    page.reload()
    head = page.locator(".sameHead b").nth(1)
    expect(head).to_contain_text("1.1.12 · Neben der Tür")
    expect(head).to_have_attribute("title", re.compile("Neben der Tür Klimagateway"))
    page.locator('[data-tab="links"]').click()
    tile = page.locator("[data-source] .deviceName").first
    expect(tile).to_have_text("1.1.12 · Neben der Tür")
    page.get_by_role("button", name="Ganzer Text").click()
    expect(tile).to_have_css("white-space", "normal")
    expect(tile).to_have_text("1.1.12 · Neben der Tür Taster Eingang")
    page.get_by_role("button", name="Kompakt").click()
    # The choice under Appearance counts here as in the tree, at once.
    page.get_by_role("button", name="Darstellung", exact=True).click()
    choice = page.get_by_label("Beschreibung", exact=True)
    choice.uncheck()
    expect(tile).not_to_contain_text("Neben der Tür")
    choice.check()
    expect(tile).to_contain_text("Neben der Tür")
    page.keyboard.press("Escape")
    page.locator('[data-tab="space"]').click()
    node(page, "Wohnzimmer").click()
    page.get_by_role("button", name="Karten", exact=True).click()
    # A subtitle below the name, without pushing the last line out of the card.
    notes = page.locator(".product .deviceNote:visible")
    expect(notes).to_have_text(["Neben der Tür", "Hinter dem Sofa"])
    size = page.viewport_size
    assert size
    for width in (size["width"], 400):
        page.set_viewport_size({"width": width, "height": size["height"]})
        expect(notes.first).to_be_visible()
        assert page.locator(".product .description").evaluate_all(
            "e=>e.every(x=>x.lastElementChild.getBoundingClientRect().bottom"
            "<=x.getBoundingClientRect().bottom+.5"
            " && x.getBoundingClientRect().bottom<=x.parentElement.lastElementChild.getBoundingClientRect().top+.5)"
        )
    page.set_viewport_size(size)
    page.get_by_role("button", name="Liste", exact=True).click()


def matching_devices(
    page: Page, fixture: Fixture, shots: Path | None, theme: str
) -> None:
    matching_house(page, fixture)
    screen(page, shots, theme, "same")
    if theme.startswith("mobile"):
        expect(page.locator(".sameGrid span small").first).to_contain_text("Wohnzimmer")
    else:
        expect(page.locator(".sameHead")).to_contain_text("Wohnzimmer")
        assert (
            page.locator(".sameLabel").first.evaluate(
                "e=>e.closest('.line').offsetHeight"
            )
            <= 60
        )
    page.reload()
    expect(page.locator(".sameLabel")).to_have_count(3)
    page.get_by_label("Nur Unterschiede").uncheck()
    page.locator(".sameTools input[type=search]").fill("Verzögerung 149")
    expect(page.locator(".sameLabel")).to_have_count(1)
    page.locator(".sameLabel").click()
    field = page.locator(".sameEditor input[type=number]")
    field.fill("8")
    page.locator(".sameTools input[type=search]").fill("")
    expect(field).to_have_value("8")
    page.locator(".sameDevice input[type=checkbox]").first.click()
    expect(page.locator(".sameEditor")).to_contain_text(
        "Erst den Entwurf übernehmen oder verwerfen"
    )
    page.locator(".sameLabel").first.click()
    expect(field).to_have_value("8")
    assert page.locator(".sameLabel").count() < 30
    field.focus()
    fixture.sample.data["same"]["rows"][149]["values"][1] = "7"
    fixture.sample.data["same"]["rows"][149]["shown"][1] = "7"
    fixture.sample.state["revision"] += 1
    fixture.send("changed")
    expect(page.locator(".sameEditor button.outline")).to_be_visible()
    expect(field).to_have_value("8")
    # A new notice briefly lets clicks through to the row underneath.
    apply = page.locator(".answer button.outline")
    expect(apply).to_have_css("pointer-events", "auto")
    apply.click()
    expect(page.locator("dialog")).to_contain_text("Projektwert ersetzen?")
    page.keyboard.press("Escape")
    field.press("Escape")
    page.locator(".sameDevice input[type=radio]").nth(2).check()
    expect(page.locator(".sameDevice input[type=radio]").nth(2)).to_be_checked()
    # Wait for the comparison redraw before the next scenario replaces the project.
    expect(page.locator(".sameDevice input[type=radio]").first).not_to_be_checked()
    page.get_by_label("Zurück", exact=True).first.click()
    expect(page.locator("h1")).to_have_text("Taster Eingang")


def history_page(page: Page, fixture: Fixture, shots: Path | None, theme: str) -> None:
    from datetime import UTC, datetime, timedelta
    from urllib.parse import parse_qs, urlsplit

    workshop(page, fixture)
    now = datetime.now(UTC)
    targets = [
        dict(
            where=f"1.1.{i} · Jalousie {i}",
            label="Fahrzeit",
            before="60 s",
            after="45 s",
        )
        for i in range(1, 151)
    ]
    steps = [
        dict(id=5, label="Einstellungen übernommen", targets=targets),
        dict(
            id=4,
            label="Licht Esstisch",
            targets=[dict(where="1/2/5 · Beleuchtung")],
            mcp=True,
        ),
        dict(
            id=3,
            label="Gerät umbenannt",
            targets=[
                dict(
                    where="1.1.8 · Taster Eingang",
                    before="Taster",
                    after="Taster Eingang",
                )
            ],
        ),
        dict(
            id=2,
            label="Schaltverzögerung",
            targets=[dict(where="1.1.4 · Deckenlicht", before="5 s", after="10 s")],
            undone=True,
        ),
        dict(
            id=1,
            label="Raum angelegt",
            targets=[dict(where="Erdgeschoss / Wohnzimmer")],
        ),
    ]
    for i, step in enumerate(steps):
        step["time"] = (now - timedelta(hours=i * 8)).isoformat()

    def capture(name: str):
        screen(page, None, theme, name)
        if shots:
            page.screenshot(path=shots / f"history-{name}-{theme}.png", caret="initial")

    attempts = 0

    def reply(route: Route):
        nonlocal attempts
        q = parse_qs(urlsplit(route.request.url).query)
        rows = steps
        if q.get("ets") == ["1"]:
            rows = [
                dict(
                    id=i,
                    time=(now - timedelta(days=i + 5)).isoformat(),
                    label=text,
                    user="Alex",
                )
                for i, text in enumerate(
                    [
                        "Beleuchtung im Erdgeschoss ergänzt",
                        "Verschlüsselt",
                        "Inbetriebnahme",
                    ]
                )
            ]
        elif "q" in q:
            rows = []
        offset = int(q["offset"][0])
        if offset == 400:
            attempts += 1
            if attempts == 1:
                route.fulfill(status=503)
                return
        route.fulfill(
            json=dict(
                revision=fixture.sample.state["revision"],
                items=rows[offset : offset + 400],
                total=len(rows),
                ets=bool(steps),
            )
        )

    page.route("**/api/history?*", reply)
    page.get_by_role("button", name="Verlauf", exact=True).last.click()
    group = page.locator(".historyRow").first
    expect(group).to_contain_text("Einstellungen")
    capture("list")
    query = page.get_by_role("searchbox", name="Verlauf durchsuchen")
    query.fill("keine Treffer")
    expect(page.locator(".historyList")).to_contain_text("Keine Einträge")
    query.fill("")
    group.press("Enter")
    expect(page.locator(".nested").first).to_contain_text("60 s → 45 s")
    assert page.locator(".nested").count() < 30
    capture("expanded")
    page.locator(".work").evaluate("e => e.scrollTop=e.scrollHeight")
    expect(page.locator(".nested").last).to_contain_text("Jalousie 150")
    if theme == "light":
        last = page.locator(".nested").last
        # A same-revision redraw can finish before the destination is ready.
        held: list[Route] = []
        destination = "**/api/history/5/149?*"
        page.route(destination, lambda route: held.append(route), times=1)
        with page.expect_request(destination):
            last.click()
        with page.expect_response("**/api/history?*"):
            fixture.send("changed")
        held.pop().fulfill(json={"kind": "device", "id": 4})
        expect(page.locator("h1")).to_have_text("Taster Eingang")
        page.keyboard.press("Alt+ArrowLeft")
        expect(last).to_contain_text("Jalousie 150")
        before = last.bounding_box()["y"]
        steps.insert(0, dict(id=6, label="Neu", targets=[], time=now.isoformat()))
        fixture.sample.state["revision"] += 1
        fixture.send("changed")
        expect(page.locator(".message")).to_contain_text("geändert")
        expect(last).to_contain_text("Jalousie 150")
        assert abs(last.bounding_box()["y"] - before) < 2
    page.get_by_role("button", name="ETS-Protokoll").click()
    expect(page.locator(".historyList")).to_contain_text("Verschlüsselt")
    expect(page.locator(".historyList button")).to_have_count(0)
    capture("ets")
    steps.clear()
    page.goto(fixture.url)
    page.get_by_role("button", name="Verlauf", exact=True).last.click()
    expect(page.locator(".historyList")).to_contain_text("Keine Einträge")
    expect(page.get_by_role("button", name="ETS-Protokoll")).to_have_count(0)
    capture("empty")
    if theme == "light":
        fixture.sample.state.update(language="en")
        steps.extend(
            dict(id=i, time=now.isoformat(), label=f"Change {i}", targets=[])
            for i in range(401)
        )
        page.goto(fixture.url)
        page.get_by_role("button", name="History", exact=True).last.click()
        expect(page.locator(".historyDay")).to_have_text("Today")
        expect(page.get_by_role("button", name="ETS Log")).to_be_visible()
        page.locator(".work").evaluate("e => e.scrollTop=e.scrollHeight")
        retry = page.locator(".historyList").get_by_role("button", name="Reload")
        expect(retry).to_be_visible()
        expect(page.locator(".historyRow").last).to_have_text(re.compile("Change 399$"))
        page.locator(".work").evaluate("e => e.scrollTop=0")
        wait_until(page, "!document.querySelector('.historyList button')")
        page.locator(".work").evaluate("e => e.scrollTop=e.scrollHeight")
        retry.press("Enter")
        expect(page.locator(".historyRow").last).to_have_text(re.compile("Change 400$"))
        assert attempts == 2
        assert page.locator(".historyRow").count() < 30
        fixture.sample.state.update(language="de")
    page.unroute("**/api/history?*", reply)


def run(browser: Browser, fixture: Fixture, directory: Path | None) -> None:
    from page_parameters import CHECKS  # It uses the helpers above.

    errors: list[str] = []
    for theme in ("light", "dark", "mobile", "mobile-dark"):
        mobile = theme.startswith("mobile")
        page = browser.new_page(
            viewport={
                "width": 400 if mobile else 1600,
                "height": 850 if mobile else 1000,
            },
            color_scheme="dark" if theme.endswith("dark") else "light",
            has_touch=mobile,
        )
        page.set_default_timeout(TIMEOUT_MS)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "console",
            lambda msg: (
                errors.append(msg.text)
                if msg.type == "error" and "Content Security Policy" in msg.text
                else None
            ),
        )
        for view in (
            history_page,
            object_rows,
            other_objects,
            matching_devices,
            space_pages,
            found_rows,
            scrollbars,
            home_page,
            additional_text,
            channel_jump,
            dock_position,
            device_actions,
            edit_space_type,
            remove_space,
            add_element,
            address_actions,
            project_list,
            building_changes,
            adding_devices,
            local_catalog,
            online_catalog,
            online_to_device,
            opening_progress,
            appearance_keys,
            grouped_check,
            large_check,
            device_chooser,
            room_targets,
            name_channel,
            connection_symbol,
        ):
            view(page, fixture, directory, theme)
        if theme == "light":
            for action in (
                device_headings,
                matching_selection,
                matching_first_column,
                matching_preview,
                lambda p, f: matching_scroll(p, f, 8),
                lambda p, f: matching_scroll(p, f, 40),
                own_device_text,
                search_keys,
                project_keys,
                select_history,
                switch_history,
                queued_history,
                more_history_controls,
                browser_back_fallback,
                browser_back_steps,
                browser_back_empty,
                check_history,
                pane_history,
                tree_to_connection,
                partner_to_device,
                frame_pane_back,
            ):
                action(page, fixture)
        building_tree(page, fixture, directory, theme)
        space_overview(page, fixture, directory, theme)
        if theme == "light":
            touch = browser.new_page(
                viewport={"width": 1200, "height": 900}, has_touch=True
            )
            workshop(touch, fixture)
            expect(node(touch, "Taster Eingang")).to_have_css("height", "44px")
            screen(touch, directory, theme, "building-touch")
            touch.close()
        directions(page, fixture, directory, theme)
        devices(page, fixture, directory, theme)
        trial(page, fixture)
        upload_during_undo(page, fixture)
        journey(page, fixture, directory, theme)
        value_conflict(page, fixture, directory, theme)
        address_required(page, fixture, directory, theme)
        leave_form(page, fixture, directory, theme)
        details_dialog(page, fixture, directory, theme)
        if not mobile:
            tree_drag(page, fixture, directory, theme)
            panes(page, fixture, directory, theme)
            pane_direction(page, fixture, directory, theme)
        if theme == "light":
            for check in [
                dependent,
                tab_order,
                queued,
                preview_refused,
                cancel_preview,
                browser_leave,
                during_refresh,
                fast_tab,
                refused_tab,
                preview_status,
                during_save,
                duplicate_save,
                own_value,
                same_field_queue,
                address_rows,
                slow_preview,
                preview_warnings,
                skip_field,
                unavailable_after_save,
                split_while_saving,
                selected_foreign,
                loading_device,
                focused_choice,
                position_after_change,
                leave_after_enter,
                page_list,
                steady_width,
                dialog_width,
                reload_failure,
                switch_file,
                server_error,
                phone_check,
                narrow_views,
                open_refusal,
                initial_language,
                room_copy,
                port_height,
                initial_server_error,
                choice_refresh,
                choice_conflict,
                conflict_sequence,
                checkbox_conflict,
                refresh,
                duplicate,
                losses,
                foreign,
                conflict,
                rapid,
                partial,
                table_text,
                partners,
                rows_belong_together,
                picker_reload,
                details_reload,
                picker_missing,
                partner_reload,
                pending_reload,
                pair_next,
                drag_detached,
                search_listener,
                shared_blocks,
                delayed_search,
                stale_search,
                retry_search,
                search_focus,
                search_return,
                source_multi,
                pair_search,
                panel_side,
                drag_restore,
                drag_sort,
                filtered_start,
                focus_sort,
                command_first,
                compact_board,
                central_targets,
                free_targets,
                suitable_first,
                one_object,
                edit_new_address,
                drop_on_address,
                impossible,
                shutters,
                same_warnings,
                further_addresses,
                preview_target_sends,
                preview_device_identity,
                partner_refresh,
                address_tree,
                address_panes,
                typing,
                vanished,
                view_fails,
                menu_above_panel,
                full_range,
                entered_stays,
                search_leads_back,
                linked_only,
                named_source,
                backdrop,
                details_conflict,
                refused_status,
                lost_queue,
                edit_during_save,
                typed_details,
                details_retry,
                tree_drag_far,
                tree_badges,
                large_overview,
                overview_after_removal,
                nested_overview,
                tree_click_position,
                tree_tab_position,
                tree_resize_refresh,
                resize_panes,
                channel_target,
                scrollbar_edges,
                forced_found,
                home_error,
                home_live,
                home_pin,
                home_pending,
                home_upload,
                channel_order,
                channel_refresh,
                channel_focus,
                channel_dialog,
                channel_direction,
                home_history,
                tree_resize_shortcuts,
                pane_narrow,
                catalog_navigation,
                catalog_poll_retry,
                catalog_cancel_press,
                catalog_filter_focus,
                import_during_copy,
                key_repeat,
                lambda p, f: key_repeat(p, f, True),
                unplaced_copies,
                navigate_during_edit,
                lambda p, f: navigate_during_edit(p, f, True),
                menu_during_navigation,
                menu_during_refresh,
                menu_after_scroll,
                removal_panes,
                same_page_twice,
                slow_other_pane,
                *CHECKS,
            ]:
                check(page, fixture)
            journey(page, fixture, None, theme)
            edits(page, fixture)
            campus(page, fixture)
            ingress(page, fixture)
            outage(page, fixture)
            classic(page, fixture)
        page.close()
        assert not errors, errors
        print(theme, "OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    fixture = Fixture()
    try:
        with sync_playwright() as pw:
            # Playwright hides scrollbars, and with them jumps they cause.
            browser = pw.chromium.launch(ignore_default_args=["--hide-scrollbars"])
            run(browser, fixture, args.shots)
    finally:
        fixture.close()
