"""Run in isolated loopback with uv run --with playwright==1.64.0 python page_real.py."""

import argparse
import asyncio
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from editor_concept.contract import ParameterView
from editor_concept.model.tests.model_support import APP, PRODUCT, loaded
from editor_concept.server import Server
from playwright.sync_api import expect, sync_playwright
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from xknxeditor.app.integrations.home_assistant.host_link import HostLink
from xknxeditor.app.runtime import RuntimeHooks, build_runtime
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


def real_parameters(url: str, device: int, shots: Path | None) -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 1000})
        page.set_default_timeout(6000)
        page.goto(url)
        expect(page.locator(".tab").first).to_be_visible()
        page.keyboard.press("Control+k")
        page.locator("#query").fill("Kitchen switch")
        page.locator(".results button").first.press("Enter")
        expect(page.locator("h1")).to_have_text("Kitchen switch")
        page.locator('[data-tab="parameters"]').click()
        general = APP + "_PB-1"
        page.locator(".work select").first.select_option(general)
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
        fields.first.fill("1")
        fields.first.press("Enter")
        expect(fields.nth(1)).to_have_value("0")
        expect(fields.first).to_be_focused()
        assert values() == ["1", "0", "0"]
        fields.nth(1).fill("12")
        fields.nth(1).press("Shift+Tab")
        expect(fields.first).to_be_focused()
        expect(page.locator(".draft:visible")).to_have_count(0)
        assert values() == ["1", "12", "0"]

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
        page.locator(".draft:visible .outline").click()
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
        # Five rounds per keyboard sequence, each covering all five inter-field delays.
        for repeat in range(10):
            for i, gap in enumerate(timings):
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
                expect(page.locator(".draft:visible")).to_have_count(0)
                expect(page.locator("[aria-busy=true]")).to_have_count(0)
                actual = values()
                print("trial", n + 1, gap, wanted, actual, flush=True)
                assert actual == wanted
        print("matrix seconds", round(time.monotonic() - started, 2), flush=True)
        if shots:
            page.screenshot(path=shots / "real-parameters.png")
        browser.close()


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
        runtime.project.new(root / "house.xknx", building_name="House")
        for name in ("Kitchen switch", "Bedroom switch"):
            assert runtime.project.add_device(
                product.product_ref_id,
                product.hardware2program_ref_id,
                name,
                application,
            )
        service = Server(runtime, root, HostLink(wake.set))
        device = loaded(service.model)[0]["device_id"]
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
                test = pool.submit(real_parameters, url, device, shots)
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
