"""Run in isolated loopback with uv run --with playwright==1.64.0 python page_real.py."""

import argparse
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

from xknxeditor.app.integrations.home_assistant.host_link import HostLink
from xknxeditor.app.runtime import RuntimeHooks, build_runtime
from xknxeditor.prod import MasterData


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
        fields.first.press("Tab")
        expect(fields.nth(1)).to_be_focused()
        expect(fields.nth(1)).to_have_value("0")
        assert values() == ["1", "0", "0"]
        page.keyboard.type("12")
        fields.nth(1).press("Shift+Tab")
        expect(fields.first).to_be_focused()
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

        external("2")
        expect(fields.first).to_have_value("2")
        expect(fields.first).to_be_focused()
        fields.first.fill("4")
        external("3")
        expect(page.locator(".draft:visible")).to_contain_text("3")
        fields.first.press("Enter")
        expect(page.locator("dialog[open]")).to_contain_text("3")
        assert values()[0] == "3"
        if shots:
            page.screenshot(path=shots / "real-conflict.png")
        page.keyboard.press("Escape")
        fields.first.press("Escape")
        expect(fields.first).to_have_value("3")
        page.evaluate("""() => {
          const fetchNow=window.fetch
          window.fetch=async (path,options)=>{
            if (path.endsWith("/parameters") && options.body) await new Promise(resolve=>setTimeout(resolve,300))
            return fetchNow(path,options)
          }
        }""")
        fields.first.fill("5")
        fields.first.press("Enter")
        fields.nth(1).fill("23")
        fields.nth(1).press("Enter")
        expect(page.locator(".draft:visible")).to_have_count(0)
        assert values() == ["5", "23", "0"]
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
            server = uvicorn.Server(uvicorn.Config(service.app(), log_level="warning"))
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
