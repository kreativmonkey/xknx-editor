"""Run in isolated loopback with uv run --with playwright==1.64.0 python page_real.py."""

import argparse
import asyncio
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from editor_concept.contract import DeviceView, ParameterView
from editor_concept.model.tests.model_support import APP, PRODUCT, loaded, obj
from editor_concept.server import Server
from playwright.sync_api import Locator, Page, Route, expect, sync_playwright
from playwright.sync_api import Request as BrowserRequest
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from xknxeditor.app.device_channels import ComObjectModule
from xknxeditor.app.runtime import RuntimeHooks, build_runtime
from xknxeditor.home_assistant.host_link import HostLink
from xknxeditor.prod import MasterData


class SlowParameters(BaseHTTPMiddleware):
    """Delay real answers and make the first read and write per trial report loading."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        trial = request.headers.get("X-Test-Delay")
        seen: set[str] = request.app.state.delays
        if trial and request.url.path == request.app.state.device_path:
            key = trial + "device"
            if key not in seen:
                seen.add(key)
                await asyncio.sleep(0.075)
                return JSONResponse(request.app.state.loading)
        if trial and request.url.path.endswith("/parameters"):
            await asyncio.sleep(0.075)
            key = trial + request.method
            if key not in seen:
                seen.add(key)
                return JSONResponse(
                    {"error": {"code": "refused", "text": "Parameters loading."}}, 422
                )
        return await call_next(request)


def real_channel_jump(page: Page) -> None:
    page.locator(".side .node").filter(has_text="Bedroom switch").click()
    expect(page.locator(".work .option").first).to_be_visible()
    page.locator(".work").evaluate("e => e.scrollTop = 4700")
    action = page.get_by_label(re.compile(r"^(Verbinden|Connect) · Channel 55$"))
    action.click()
    tile = page.locator("[data-target].ison")
    expect(tile).to_contain_text("Channel 55")
    expect(tile).to_be_in_viewport()
    expect(tile).to_be_focused()


def real_files(page: Page, url: str, shots: Path | None) -> None:
    other = page.context.new_page()
    for tab in (page, other):
        tab.goto(url)
        tab.locator(".project").click()
        expect(tab.locator(".files .sq")).to_have_count(3)
        expect(tab.locator(".files .sel")).to_contain_text("house.xknx")
        expect(tab.locator(".open input[type=password]")).to_have_count(0)
    dialog = page.locator("dialog[open]")
    open_file = page.locator(".files .row").filter(has_text="house.xknx")
    delete = page.get_by_role("menuitem").last
    open_file.locator(".sq").click()
    delete.click()
    expect(dialog).to_contain_text(re.compile("geöffnet|open"))
    expect(dialog.locator(".removeConfirm")).to_have_count(0)
    page.keyboard.press("Escape")
    target = page.locator(".files .row").filter(has_text="Example.xknx")
    remove = target.locator(".sq")
    if shots:
        page.screenshot(path=shots / "light.png")
    remove.click()
    delete.dblclick()
    expect(dialog).to_contain_text("Example.xknx")
    page.keyboard.press("Escape")
    expect(target).to_be_visible()
    remove.press("Enter")
    delete.press("Enter")
    expect(dialog.locator(".cancel")).to_be_focused()
    page.keyboard.press("Enter")
    expect(target).to_be_visible()
    remove.press("Enter")
    delete.press("Enter")
    expect(dialog.locator(".cancel")).to_be_focused()
    page.keyboard.press("Tab")
    expect(dialog.locator(".removeConfirm")).to_be_focused()
    page.keyboard.press("Enter")
    expect(target).to_have_count(0)
    expect(page.locator(".files .option:focus")).to_have_count(1)
    expect(other.locator(".files .sq")).to_have_count(2)
    other.close()
    page.emulate_media(color_scheme="dark")
    target = page.locator(".files .row").filter(has_text="Sample.xknx")
    target.locator(".sq").click()
    page.get_by_role("menuitem").last.click()
    if shots:
        page.screenshot(path=shots / "dark.png")
    dialog.locator(".cancel").click()
    page.set_viewport_size({"width": 390, "height": 844})
    target.locator(".sq").click()
    page.get_by_role("menuitem").last.click()
    expect(dialog.locator(".removeConfirm")).to_be_in_viewport()
    if shots:
        page.screenshot(path=shots / "phone.png")
    dialog.locator(".removeConfirm").click()
    expect(page.locator(".files .sel")).to_contain_text("house.xknx")
    page.set_viewport_size({"width": 1600, "height": 1000})
    page.emulate_media(color_scheme="light")


def saved_floor_project(page: Page, url: str, device: int, shots: Path | None) -> None:
    """Save a floor device and delete a different project from the start page."""
    tree = page.request.get(url + "api/tree").json()
    parent = tree["spaces"][0]["id"]
    headers = {"Origin": url.rstrip("/")}
    revision = tree["revision"]
    for kind, name in (("Floor", "Upper floor"), ("Room", "Kitchen")):
        response = page.request.post(
            url + "api/spaces",
            headers=headers,
            data=dict(revision=revision, parent_id=parent, type=kind, name=name),
        )
        assert response.ok, response.text()
        parent = response.json()["space_id"]
        revision = response.json()["revision"]
    response = page.request.post(
        url + "api/details",
        headers=headers,
        data=dict(revision=revision, kind="device", id=device, space_id=parent),
    )
    assert response.ok, response.text()
    page.goto(url)
    floor = page.locator(".side .node").filter(has_text="Upper floor")
    floor.click()
    row = page.locator(".deviceRow")
    expect(row).to_contain_text("Kitchen switch")
    row.locator(".deviceInfo").click()
    page.locator('[data-tab="parameters"]').click()
    general = APP + "_PB-1"
    page.locator(f'.pages [data-page="{general}"]').click()
    field = page.locator('.param input[type="number"]').first
    value = "1" if field.input_value() == "0" else "0"
    field.fill(value)
    status = page.locator(".side .saveStatus")
    expect(status).to_have_text(re.compile("Nicht gespeichert|Unsaved"))
    endpoint = f"{url}api/devices/{device}/parameters"
    with page.expect_response(
        lambda r: r.url == endpoint and r.request.method == "POST"
    ) as saved:
        field.press("Control+s")
    assert saved.value.ok, saved.value.text()
    expect(status).to_have_text(
        re.compile("Alle Änderungen gespeichert|All changes saved")
    )
    data = page.request.get(endpoint, params={"page": general}).json()
    assert (
        next(p["value"] for p in data["parameters"] if p["kind"] == "number") == value
    )
    floor.click()
    expect(page.locator("h1")).to_have_text("Upper floor")
    expect(row).to_contain_text("Kitchen switch")
    if shots:
        page.screenshot(path=shots / "saved-floor.png")
    other = page.context.new_page()
    other.goto(url)
    other.locator(".side .node").filter(
        has_text="Kitchen", has_not_text="switch"
    ).first.click()
    other.locator(".spaceActions [aria-haspopup]").click()
    other.get_by_role("menuitem").click()
    expect(other.locator("dialog[open] strong")).to_have_text("Kitchen")
    floor.press("Delete")
    with page.expect_response("**/api/spaces/*/remove") as removed:
        page.locator("dialog[open] .primary").click()
    assert removed.value.ok
    expect(other.locator("dialog[open]")).to_have_count(0)
    expect(other.locator("h1")).to_have_text(tree["spaces"][0]["name"])
    assert page.request.get(f"{url}api/devices/{device}").json()["space_id"] is None
    other.close()
    expect(floor).to_have_count(0)
    with page.expect_response("**/api/undo"):
        page.keyboard.press("Control+z")
    expect(floor).to_be_visible()
    assert page.request.get(f"{url}api/devices/{device}").json()["space_id"] == parent
    page.locator(".logo").click()
    target = page.locator(".files .row").filter(has_text="Archive.xknx")
    target.locator(".sq").click()
    page.get_by_role("menuitem").last.click()
    page.locator("dialog .removeConfirm").press("Enter")
    expect(target).to_have_count(0)
    files = page.request.get(url + "api/files").json()
    assert [(f["name"], f["open"]) for f in files] == [("house.xknx", True)]


def real_same(page: Page, url: str, device: int, shots: Path | None) -> None:
    from editor_concept.model.tests.model_support import FUNCTION

    endpoint = f"devices/{device}"
    headers = {"Origin": url.rstrip("/")}

    def read():
        for _ in range(100):
            response = page.request.get(url + "api/" + endpoint + "/same")
            if response.ok:
                return response.json()
            page.wait_for_timeout(50)
        raise AssertionError("Parameters unavailable")

    def post(path: str, **data: object):
        response = page.request.post(
            url + "api/" + path,
            headers=headers,
            data=dict(revision=read()["revision"], **data),
        )
        assert response.ok, response.text()
        return response.json()

    data = read()
    target = next(d["id"] for d in data["devices"] if d["id"] != device)
    number = next(r["field"] for r in data["rows"] if r["field"]["kind"] == "number")
    text = next(
        r["field"]["ref_id"] for r in data["rows"] if r["field"]["kind"] == "text"
    )

    def values(ref: str) -> list[str]:
        return next(r["values"] for r in read()["rows"] if r["field"]["ref_id"] == ref)

    before = values(number["ref_id"])
    page.goto(url)
    expect(page.locator(".tab").first).to_be_visible()
    page.keyboard.press("Control+k")
    page.locator("#query").fill("Kitchen switch")
    page.locator(".results button").first.press("Enter")
    more = page.locator('.deviceActions [aria-haspopup="menu"]')
    for index in (0, 1):
        more.press("Enter")
        page.get_by_role("menuitem").nth(index).press("Enter")
        expect(page.locator("dialog[open]")).to_be_visible()
        expect(page.get_by_role("menu")).to_have_count(0)
        page.keyboard.press("Escape")
        expect(more).to_be_focused()
    page.get_by_role(
        "button", name=re.compile("2 gleiche Geräte|2 matching devices")
    ).press("Enter")
    page.locator(".sameTools input[type=checkbox]").uncheck()
    page.locator(".sameLabel").filter(has_text=number["label"]).first.click()
    field = page.locator(".sameEditor input[type=number]")
    field.fill("3")
    with page.expect_response(
        lambda r: r.url.endswith("/same") and r.request.method == "POST"
    ) as saved:
        field.press("Enter")
    assert saved.value.ok, saved.value.text()
    assert values(number["ref_id"]) == ["3", "3"]
    post("undo")
    assert values(number["ref_id"]) == before
    refusal = page.request.post(
        url + "api/" + endpoint + "/same",
        headers=headers,
        data=dict(
            revision=read()["revision"],
            ref_id=number["ref_id"],
            targets=[device, target],
            value="99999",
            confirm_lost_links=False,
        ),
    )
    assert refusal.status == 422 and values(number["ref_id"]) == before
    points = page.request.get(url + "api/points").json()
    objects = [
        o["id"]
        for pt in points
        if pt["device_id"] == target
        for o in pt["objects"]
        if o["can_receive"]
    ]
    link = post(
        "links/preview",
        mode="shared",
        sources=[],
        targets=objects[:1],
        addresses=[dict(kind="suggest")],
    )
    post("links/apply", token=link["token"])
    post(
        endpoint + "/parameters", ref_id=text, value="Kitchen", confirm_lost_links=False
    )
    post(endpoint + "/parameters", ref_id=FUNCTION, value="2", confirm_lost_links=True)
    page.goto(url)
    expect(page.locator(".tab").first).to_be_visible()
    page.keyboard.press("Control+k")
    page.locator("#query").fill("Kitchen switch")
    page.locator(".results button").first.press("Enter")
    page.get_by_role(
        "button", name=re.compile("2 gleiche Geräte|2 matching devices")
    ).click()
    status = page.locator(".side .saveStatus")
    saved = status.inner_text()
    page.locator(".work .heading .primary").click()
    expect(
        page.locator("dialog label")
        .filter(has_text=re.compile("Kitchen$"))
        .locator("input")
    ).not_to_be_checked()
    expect(page.locator("dialog .sameLoss").first).to_be_visible()
    expect(status).to_have_text(saved)
    if shots:
        page.screenshot(path=shots / "real-same.png")
    with page.expect_response("**/api/same/apply") as applied:
        page.locator("dialog .primary").click()
    assert applied.value.ok, applied.value.text()
    assert values(FUNCTION) == ["2", "2"] and values(text) == ["Kitchen", ""]
    post("undo")
    assert values(FUNCTION) == ["2", "3"]


def save_state(page: Page, requests: list[BrowserRequest]) -> str:
    """Capture the queue and conflicts without waiting for unfinished requests."""
    state = page.evaluate("""() => ({
        busy: document.querySelector("#app").ariaBusy,
        status: document.querySelector(".side .saveStatus")?.textContent,
        drafts: [...document.querySelectorAll(".draft:not([hidden])")].map(d => {
            const field = d.closest(".param")?.querySelector("[data-ref-id]")
            return {ref: field?.dataset.refId, value: field?.value,
                    waiting: field?.waiting, failure: field?.failure, text: d.textContent}
        })
    })""")
    state["messages"] = page.locator(
        ".message:visible, .pending:visible, dialog[open], [role=alert]:visible"
    ).all_inner_texts()
    state["requests"] = [
        (
            request.method,
            request.url,
            request.post_data,
            response.status
            if (response := request.existing_response)
            else request.failure or "pending",
        )
        for request in requests
    ]
    return str(state)


def real_parameters(url: str, device: int, shots: Path | None, archive: Path) -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
        page.set_default_timeout(6000)
        real_files(page, url, shots)
        page.goto(url)
        real_channel_jump(page)
        page.goto(url)
        expect(page.locator(".tab").first).to_be_visible()
        page.keyboard.press("Control+k")
        page.locator("#query").fill("Kitchen switch")
        page.locator(".results button").first.press("Enter")
        expect(page.locator("h1")).to_have_text("Kitchen switch")
        page.locator('[data-tab="parameters"]').click()
        general = APP + "_PB-1"
        page.locator(f'.pages [data-page="{general}"]').click()
        endpoint = f"{url}api/devices/{device}/parameters"

        def read() -> ParameterView:
            response = page.request.get(endpoint, params={"page": general})
            assert response.ok, response.text()
            return response.json()

        def values() -> list[str]:
            return [r["value"] for r in read()["parameters"] if r["kind"] == "number"]

        fields = page.locator('.param input[type="number"]')
        expect(fields).to_have_count(3)
        assert values() == ["0", "5", "0"]
        status = page.locator(".side .saveStatus")
        saved = re.compile("Alle Änderungen gespeichert|All changes saved")
        expect(status).to_have_text(saved)
        page.route(
            endpoint,
            lambda route: route.fulfill(
                status=422, json={"error": {"code": "refused", "text": "Failed"}}
            ),
            times=1,
        )
        fields.first.fill("1")
        fields.first.press("Control+s")
        expect(page.locator(".pending")).to_contain_text("Failed")
        expect(status).to_have_text(re.compile("Nicht gespeichert|Unsaved"))
        expect(page.locator("[aria-busy=true]")).to_have_count(0)
        delayed: list[Route] = []
        page.route(endpoint, lambda route: delayed.append(route), times=1)
        fields.first.press("Control+s")
        expect(status).to_have_text(re.compile("Wird gespeichert|Saving"))
        delayed.pop().continue_()
        expect(status).to_have_text(saved)
        expect(fields.nth(1)).to_have_value("0")
        expect(fields.first).to_be_focused()
        assert values() == ["1", "0", "0"]
        fields.nth(1).fill("12")
        fields.nth(1).press("Shift+Tab")
        expect(fields.first).to_be_focused()
        expect(page.locator(".draft:visible")).to_have_count(0)
        assert values() == ["1", "12", "0"]
        page.locator(".rail button").filter(visible=True).and_(
            page.get_by_role("button", name=re.compile("^(Verlauf|History)$"))
        ).click()
        page.locator(".historyRow").first.press("Enter")
        expect(page.locator(".param.found input")).to_have_value("12")
        page.go_back()
        expect(page.locator(".historyRow").first).to_be_visible()
        page.locator(".historyRow").first.click()
        expect(page.locator(".param.found input")).to_have_value("12")

        def external(value: str) -> None:
            data = read()
            ref = next(r["ref_id"] for r in data["parameters"] if r["kind"] == "number")
            response = page.request.post(
                endpoint,
                headers={"Origin": url.rstrip("/")},
                data={
                    "revision": data["revision"],
                    "ref_id": ref,
                    "value": value,
                    "confirm_lost_links": False,
                },
            )
            assert response.ok, response.text()

        fields.first.press("Control+a")
        external("2")
        expect(page.locator(".project-value:visible")).to_contain_text("2")
        expect(fields.first).to_have_value("1")
        expect(fields.first).to_be_focused()
        page.keyboard.type("4")
        expect(fields.first).to_have_value("4")
        external("3")
        expect(page.locator(".draft:visible")).to_contain_text("3")
        fields.first.press("Enter")
        expect(page.locator("dialog[open]")).to_have_count(0)
        expect(fields.first).to_be_focused()
        page.locator(".pending .outline").click()
        expect(page.locator("dialog[open]")).to_contain_text("3")
        assert values()[0] == "3"
        if shots:
            page.screenshot(path=shots / "real-conflict.png")
        page.keyboard.press("Escape")
        fields.first.press("Escape")
        expect(fields.first).to_have_value("3")
        # A nonzero minute count replaces the seconds reference and vice versa.
        # Exercise all three boundaries deterministically on the real product.
        keyboard = page.keyboard
        for trial, phase in enumerate(("before", "split", "after") * 2):
            page.set_extra_http_headers({"X-Test-Delay": f"change{trial}"})
            minute = str(trial % 2)
            ms = str(410 + trial * 10)
            seconds = str(20 + trial)
            previous = fields.nth(1).get_attribute("data-ref-id")
            assert previous
            fields.first.fill(minute)
            keyboard.press("Tab")
            if phase == "before":
                keyboard.type(seconds)
                keyboard.press("Tab")
            elif phase == "split":
                keyboard.type(seconds[0])
            expect(fields.nth(1)).not_to_have_attribute("data-ref-id", previous)
            current = values()[1]
            if phase != "before":
                expect(fields.nth(1)).to_be_focused()
                if phase == "split":
                    expect(page.get_by_role("alert")).to_contain_text("Tab")
                    keyboard.type(seconds[1])
                    expect(fields.nth(1)).to_have_value(current)
                else:
                    expect(page.locator(".unsaved")).to_have_count(0)
                    keyboard.type(seconds)
                keyboard.press("Tab")
            expect(fields.last).to_be_focused()
            keyboard.type(ms)
            keyboard.press("Tab")
            expect(page.locator("[aria-busy=true]")).to_have_count(0)
            actual = values()
            assert actual == [minute, seconds if phase == "after" else current, ms], (
                actual
            )
            if phase != "after":
                item = page.locator(".unsaved")
                expect(item).to_contain_text(
                    seconds if phase == "before" else seconds[0]
                )
                incomplete = (
                    "Eingabe unvollständig"
                    if page.locator("html").get_attribute("lang") == "de"
                    else "Entry incomplete"
                )
                if phase == "split":
                    expect(item).to_contain_text(incomplete)
                else:
                    expect(item).not_to_contain_text(incomplete)
                item.locator("button").click()
            print("dependent", phase, actual, flush=True)
        started = time.monotonic()
        timings = (0, 100, 300, 700, 1500)
        requests: list[BrowserRequest] = []

        def record(request: BrowserRequest) -> None:
            if "/api/" in request.url:
                requests.append(request)

        page.on("request", record)
        # Five rounds per keyboard sequence, each covering all five inter-field delays.
        for repeat in range(10):
            for i, gap in enumerate(timings):
                requests.clear()
                n = repeat * len(timings) + i
                page.set_extra_http_headers({"X-Test-Delay": str(n)})
                wanted = [
                    str(1 + (n + 4) % 9),
                    str(1 + (n + 5) % 9),
                    str(1 + (n + 6) % 9),
                ]
                keyboard = page.keyboard
                fields.first.focus()
                keyboard.press("Control+a")
                keyboard.type(wanted[0])
                if repeat % 2:
                    keyboard.press("Enter")
                    fields.nth(1).focus()
                    keyboard.press("Control+a")
                else:
                    keyboard.press("Tab")
                page.wait_for_timeout(gap)
                assert fields.nth(1).evaluate("e=>e===document.activeElement")
                keyboard.type(wanted[1])
                keyboard.press("Tab")
                page.wait_for_timeout(gap)
                assert fields.last.evaluate("e=>e===document.activeElement")
                keyboard.type(wanted[2])
                keyboard.press("Shift+Tab")
                expect(fields.nth(1)).to_be_focused()
                try:
                    # The drain spans all three serial writes, loading responses
                    # and the final reload. A rejected edit also ends the drain.
                    expect(page.locator("[aria-busy=true]")).to_have_count(
                        0, timeout=20_000
                    )
                    expect(page.locator(".draft:visible")).to_have_count(0)
                    expect(status).to_have_text(saved)
                    actual = values()
                    print("trial", n + 1, gap, wanted, actual, flush=True)
                    assert actual == wanted
                except Exception as error:
                    error.add_note(
                        f"Trial {n + 1}, wanted {wanted}: {save_state(page, requests)}"
                    )
                    raise
        page.remove_listener("request", record)
        print("matrix seconds", round(time.monotonic() - started, 2), flush=True)
        if shots:
            page.screenshot(path=shots / "real-parameters.png")
        page.set_extra_http_headers({})
        real_details(page, url, device, shots)
        page.locator(".rail").get_by_label(
            re.compile("Produktkatalog|Product Catalog")
        ).click()
        page.locator(".catalogSearch").fill("5192")
        expect(page.locator(".catalogProduct").first).to_contain_text("5192")
        page.locator(".catalogProduct button").first.click()
        form = page.locator("dialog[open] form")
        form.get_by_label("Name", exact=True).fill("New switch")
        with page.expect_response("**/api/devices") as response:
            form.locator(".primary").click()
        [added] = response.value.json()["device_ids"]
        expect(page.locator("h1")).to_have_text("New switch")
        with page.expect_response("**/api/undo"):
            page.keyboard.press("Control+z")
        assert page.request.get(f"{url}api/devices/{added}").status == 404
        with page.expect_response(
            lambda r: r.url == url + "api/files" and r.request.method == "POST"
        ) as upload:
            page.locator(".logo").click()
            page.locator(".start input[type=file]").set_input_files(archive)
        assert upload.value.ok, upload.value.text()
        secret = page.locator(".open input[type=password]")
        expect(secret).to_be_focused()
        secret.fill("wrong")
        secret.press("Enter")
        expect(page.locator(".open [role=alert]")).to_contain_text(
            re.compile("falsch|wrong")
        )
        expect(secret).to_be_focused()
        expect(page.locator(".project")).to_contain_text("house.xknx")
        secret.fill("archive-test")
        secret.press("Enter")
        expect(page.locator(".project")).to_contain_text("Archive.xknx")
        page.locator(".project").click()
        page.locator(".files .option").filter(has_text="house.xknx").press("Enter")
        expect(page.locator(".project")).to_contain_text("house.xknx")
        saved_floor_project(page, url, device, shots)
        real_same(page, url, device, shots)
        removal_history(page, url, archive.with_name("History.xknx"), shots)
        browser.close()


def removal_history(page: Page, url: str, archive: Path, shots: Path | None) -> None:
    """Follow deleted and restored destinations in a real project, then change files."""
    page.goto(url)
    page.locator(".project").click()
    page.locator(".start input[type=file]").set_input_files(archive)
    expect(page.locator(".project")).to_contain_text(archive.name)
    history = page.locator(".rail").get_by_role(
        "button", name=re.compile("^(Verlauf|History)$")
    )
    first = page.locator(".historyRow").first
    gone = re.compile("Nicht mehr vorhanden|No longer available")
    work = page.locator(".work")
    confirm = page.locator("dialog[open] .removeConfirm")

    def undo_removal(row: Locator) -> None:
        expect(row).to_contain_text(gone)
        row.press("Enter")
        expect(page.locator(".message")).to_contain_text(gone)
        page.keyboard.press("Control+z")
        expect(first).to_have_class(re.compile("undone"))
        expect(row).not_to_contain_text(gone)

    page.locator('[data-tab="groups"]').click()
    page.locator(".folders .option").first.press("Delete")
    confirm.click()
    expect(page.locator(".message")).to_contain_text(
        re.compile("Remove|entfernen", re.I)
    )
    expect(page.locator("dialog[open]")).to_have_count(0)
    history.click()
    expect(first).to_contain_text("Reserve 1")
    undo_removal(first)
    first.click()
    expect(page.locator("h1")).to_have_text("Reserve 1")
    page.locator(".crumb button").last.press("Enter")
    expect(page.locator(".folder[aria-current=true]")).to_be_focused()
    page.locator(".addressFilter").click()
    page.get_by_role("button", name=re.compile("^(Select|Auswählen)$")).click()
    page.get_by_role("button", name=re.compile("All Matches|Alle Treffer")).click()
    page.locator(".removeSelected").click()
    confirm.click()
    expect(page.locator(".message")).to_contain_text(
        re.compile("Remove|entfernen", re.I)
    )
    expect(page.locator("dialog[open]")).to_have_count(0)
    history.click()
    expect(first).to_contain_text("28")
    first.click()
    nested = page.locator(".historyRow.nested")
    expect(nested.first).to_contain_text("Reserve 1")
    if shots:
        page.screenshot(path=shots / "history-removed.png")
    undo_removal(nested.first)
    query = page.locator(".historySearch")
    with page.expect_response("**/api/history?*"):
        query.fill("Reserve")
    expect(first).to_have_attribute("aria-expanded", "true")
    work.evaluate("e => e.scrollTop=950")
    item = nested.filter(has_text="Reserve 20")
    expect(item).to_be_in_viewport()
    position = work.evaluate("e=>e.scrollTop")
    item.click()
    expect(page.locator("h1")).to_have_text("Reserve 20")
    page.locator(".crumb button").last.click()
    expect(page.locator(".folder[aria-current=true]")).to_be_focused()
    page.keyboard.press("Alt+ArrowLeft")
    expect(page.locator("h1")).to_have_text("Reserve 20")
    page.keyboard.press("Alt+ArrowLeft")
    expect(query).to_have_value("Reserve")
    expect(item).to_be_in_viewport()
    assert abs(work.evaluate("e=>e.scrollTop") - position) < 2
    if shots:
        page.screenshot(path=shots / "history-restored.png")

    tree = page.request.get(url + "api/tree").json()
    room = tree["spaces"][0]["children"][0]
    cabinet = room["children"][0]
    ranges = page.request.get(url + "api/group-ranges").json()
    empty = next(r for r in ranges if r["label"] == "Outside")
    for path, name, kind in [
        ("group-ranges", empty, "Outside"),
        ("spaces", cabinet, "Cabinet|Schaltschrank"),
        ("spaces", room, "Room|Raum"),
    ]:
        revision = page.request.get(url + "api/tree").json()["revision"]
        response = page.request.post(
            f"{url}api/{path}/{name['id']}/remove",
            headers={"Origin": url.rstrip("/")},
            data={"revision": revision},
        )
        assert response.ok, response.text()
        page.goto(url)
        history.click()
        expect(first).to_contain_text(re.compile(kind))
        expect(first).to_contain_text(name["name"])
        undo_removal(first)
        first.click()
        if path == "group-ranges":
            expect(page.locator(".folder[aria-current=true]")).to_contain_text(
                "Outside"
            )
        else:
            expect(page.locator("h1")).to_have_text(name["name"])

    history.click()
    expect(first).to_contain_text("Workshop")
    page.get_by_role(
        "button", name=re.compile("Arbeitsfläche teilen|Split Workspace")
    ).click()
    page.locator("dialog[open]").get_by_role(
        "button", name=re.compile("Side by Side|Nebeneinander")
    ).click()
    expect(work).to_have_count(2)
    page.locator(".project").click()
    expect(page.locator(".historyList")).to_have_count(1)
    if shots:
        page.screenshot(path=shots / "history-split.png")
    page.locator(".files .option").filter(has_text="house.xknx").click()
    expect(page.locator(".project")).to_contain_text("house.xknx")
    expect(work).to_have_count(1)
    history.click()
    expect(first).to_be_visible()
    query.fill("Reserve")
    expect(page.locator(".historyRow")).to_have_count(0)


def real_details(page: Page, url: str, device: int, shots: Path | None) -> None:
    """Edit everything in one step, then drag to a room; undo each."""

    def read() -> DeviceView:
        response = page.request.get(f"{url}api/devices/{device}")
        assert response.ok, response.text()
        return response.json()

    def kept() -> tuple[str, str, str, int | None]:
        d = read()
        return d["card"]["name"], d["description"], d["comment"], d["space_id"]

    before = kept()
    assert before == ("Kitchen switch", "", "", None)
    page.locator(".tab").first.click()
    page.locator(".side .node").filter(has_text="Kitchen switch").click()
    expect(page.locator("h1")).to_have_text("Kitchen switch")
    page.locator(".hero .sq").click()
    dialog = page.locator("dialog[open]")
    name, texts = dialog.locator("input"), dialog.locator("textarea")
    name.fill("Hall switch")
    texts.first.fill("Beside the door")
    texts.last.fill("One <b>line</b>\n\nand another: größer")
    # The building itself holds no devices and is not offered.
    expect(dialog.locator("option")).to_have_count(2)
    dialog.locator("select").select_option(index=1)
    if shots:
        page.screenshot(path=shots / "real-edit.png")
    dialog.locator(".primary").click()
    expect(page.locator("h1")).to_have_text("Hall switch")
    expect(page.locator(".work .note")).to_have_text(
        ["Beside the door", "One <b>line</b>\n\nand another: größer"]
    )
    name_now, description, comment, room = kept()
    assert (name_now, description) == ("Hall switch", "Beside the door")
    assert comment == "One <b>line</b>\n\nand another: größer"
    assert room is not None
    # A refresh may show the new name before the save has ended.
    message = page.locator(".message")
    expect(message).to_have_text(re.compile("^(Edit details|Details)"))
    page.locator(".rail .undo").click()
    expect(message).to_have_text(re.compile("^(Undone|Rückgängig)"))
    expect(page.locator("h1")).to_have_text("Kitchen switch")
    assert kept() == before
    source = (
        page.locator(".side .node").filter(has_text="Kitchen switch").bounding_box()
    )
    target = page.locator(".side .branch").filter(has_text="Hall").bounding_box()
    assert source and target
    page.mouse.move(source["x"] + 40, source["y"] + 20)
    page.mouse.down()
    page.mouse.move(source["x"] + 50, source["y"] + 22, steps=3)
    for x in (90, 91):
        page.mouse.move(target["x"] + x, target["y"] + 20, steps=4)
    expect(page.locator(".side .hover")).to_contain_text("Hall")
    page.mouse.up()
    expect(message).to_have_text("Kitchen switch → Hall")
    assert kept() == (*before[:3], room)
    with page.expect_response("**/api/cards?ids=*") as batch:
        page.locator(".side .node").filter(has_text="House").click()
    assert [card["id"] for card in batch.value.json()] == [device]
    expect(page.locator(".roomHeading")).to_have_accessible_name(
        re.compile(r"Hall · 1 (Device|Gerät)")
    )
    expect(page.locator(".deviceRow")).to_contain_text("Kitchen switch")
    page.locator(".rail .undo").click()
    expect(message).to_have_text(re.compile("^(Undone|Rückgängig)"))
    assert kept() == before
    expect(page.locator(".deviceRow")).to_have_count(0)


def run(root: Path, shots: Path | None) -> None:
    wake = threading.Event()
    runtime = build_runtime(
        root / "c.xknxcatalog", RuntimeHooks(wake=wake.set), master=MasterData(None)
    )
    try:
        catalog = runtime.api.catalog
        catalog.import_knxprod(PRODUCT)
        product = next(p for p in catalog.get_products() if p.application_id == APP)
        application = catalog.get_application(APP)
        assert application
        extra = root / "uploads" / "History.xknx"
        extra.parent.mkdir()
        runtime.project.new(extra, building_name="Office")
        office = runtime.project.buildings_view().spaces[0].id
        room = runtime.project.create_space(office, "Room", "Workshop")
        assert room and runtime.project.create_space(room, "DistributionBoard", "Fuses")
        assert runtime.project.create_group_range(None, "Outside", 4)
        for i in range(1, 29):
            assert runtime.project.create_group_address(f"3/1/{i}", f"Reserve {i}")
        runtime.project.close()
        runtime.project.new(root / "house.xknx", building_name="House")
        for name in ("Kitchen switch", "Bedroom switch"):
            assert runtime.project.add_device(
                product.product_ref_id,
                product.hardware2program_ref_id,
                name,
                application,
            )
        building = runtime.project.buildings_view().spaces[0].id
        assert runtime.project.create_space(building, "Room", "Hall")
        # A native profile owns its captions. The catalog template has no
        # corresponding object refs and would mask them during recognition.
        actuator = runtime.project.devices[1]
        actuator.app = None
        actuator.native_objects = [
            obj(1000 + i, f"Channel {i}", "Switch") for i in range(1, 81)
        ]
        actuator.native_modules = [
            ComObjectModule(o.id, o.name, None, frozenset([o.id]))
            for o in actuator.native_objects
        ]
        for name in ("Example.xknx", "Sample.xknx"):
            runtime.project.copy_to(root / name)
        archive = root / "uploads" / "Archive.xknx"
        runtime.project.set_project_password("archive-test")
        runtime.project.copy_to(archive)
        runtime.project.set_project_password(None)
        service = Server(runtime, root, HostLink(wake.set))
        loaded(service.model)
        device = runtime.project.devices[0].node_id
        with socket.socket() as sock, ThreadPoolExecutor(max_workers=2) as pool:
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
            application_server = service.app()
            application_server.state.delays = set[str]()
            loading = service.model.device(device)
            loading["pages"] = []
            loading["points"] = []
            loading["card"] = {
                **loading["card"],
                "loaded": False,
                "problem": "Produktdaten werden geladen…",
            }
            application_server.state.device_path = f"/api/devices/{device}"
            application_server.state.loading = loading
            application_server.add_middleware(SlowParameters)
            server = uvicorn.Server(
                uvicorn.Config(application_server, log_level="warning")
            )
            runner = pool.submit(server.run, sockets=[sock])
            try:
                for _ in range(500):
                    if server.started or runner.done():
                        break
                    time.sleep(0.01)
                assert server.started
                test = pool.submit(real_parameters, url, device, shots, archive)
                while not test.done():
                    wake.clear()
                    runtime.tick()
                    service.observe()
                    wake.wait(0.02)
                test.result()
                assert len(application_server.state.delays) == 168
            finally:
                server.should_exit = True
                runner.result(timeout=10)
    finally:
        runtime.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path)
    with TemporaryDirectory() as folder:
        run(Path(folder), parser.parse_args().shots)
    print("Real parameters OK")
