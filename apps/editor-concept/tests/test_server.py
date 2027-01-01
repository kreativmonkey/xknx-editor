"""Browser boundary, real services and launcher."""

import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from editor_concept.server import Server
from editor_gui import host
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from xknxeditor.app.runtime import RuntimeHooks, build_runtime
from xknxeditor.home_assistant.host_link import HostLink
from xknxeditor.prod import MasterData

GET = "state files tree cards?ids=1 spaces/1 devices/1 devices/1/parameters devices/1/find devices/1/help points group-addresses group-addresses/1 group-ranges search check"
POST = "spaces devices/1/remove devices/1/copy files project/open project/new devices/1/parameters links/candidates links/addresses links/preview links/preview-removal links/apply details undo redo interface/classic"
ROOT = Path(__file__).resolve().parents[3]
GET += " history history/1/0?revision=1"
GET += " catalog/products catalog/job"
POST += " devices/placement devices"
POST += " group-addresses/remove group-ranges/1/remove"
GET += " catalog/online catalog/online/products"
POST += " catalog/online/refresh catalog/online/download"
POST += " catalog/import catalog/job/cancel"


@pytest.fixture
def server(tmp_path):
    wake = threading.Event()
    stop = threading.Event()
    ready = threading.Event()
    servers = []

    def loop():
        runtime = build_runtime(
            tmp_path / "catalog.xknxcatalog",
            RuntimeHooks(wake=wake.set),
            master=MasterData(None),
        )
        try:
            instance = Server(
                runtime,
                tmp_path / "files",
                HostLink(wake.set),
                password="test",
                proxy_ips=frozenset({"testclient"}),
            )
            servers.append(instance)
            ready.set()
            while not stop.is_set():
                wake.clear()
                runtime.tick()
                instance.observe()
                wake.wait(0.05)
        finally:
            runtime.close()

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    try:
        assert ready.wait(15)
        yield servers[0]
    finally:
        stop.set()
        wake.set()
        thread.join(10)
        assert not thread.is_alive()


def login(client):
    response = client.post("login", data={"password": "test"}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "./"
    assert response.cookies["xknx_web_session"]
    assert "HttpOnly" in response.headers["set-cookie"]


@pytest.fixture
def client(server):
    with TestClient(server.app(), base_url="http://localhost") as client:
        login(client)
        yield client


def test_access(server):
    with TestClient(server.app(), base_url="http://localhost") as client:
        assert client.get("/").status_code == 200
        assert client.get("/", headers={"host": "foreign"}).status_code == 403
        for method, paths in (("GET", GET), ("POST", POST)):
            for path in paths.split():
                assert client.request(method, "api/" + path).status_code == 403
        for path in ("/api/events", "/host"):
            with (
                pytest.raises(WebSocketDisconnect),
                client.websocket_connect("ws://localhost" + path),
            ):
                pytest.fail("connection accepted")
        login(client)
        for path in POST.split():
            assert (
                client.post(
                    "api/" + path, json={}, headers={"origin": "http://foreign"}
                ).status_code
                == 403
            )
            assert client.post("api/" + path, data={"name": "a"}).status_code == 415
        assert client.get("api/state", headers={"host": "foreign"}).status_code == 403
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(
                "ws://localhost/api/events", headers={"origin": "http://foreign"}
            ),
        ):
            pytest.fail("connection accepted")
    with TestClient(
        server.app(), base_url="http://localhost", client=("other", 1234)
    ) as client:
        assert (
            client.get("/", headers={"x-forwarded-for": "testclient"}).status_code
            == 403
        )


def test_panel(server, monkeypatch):
    monkeypatch.setattr(host, "_current", host.HostOptions(home_assistant=True))
    with TestClient(
        server.app(), base_url="http://localhost/panel/", root_path="/panel"
    ) as client:
        login(client)
        page = client.get("./")
        assert page.status_code == 200
        assert "default-src 'self'" in page.headers["content-security-policy"]
        assert page.headers["cache-control"] == "no-store"
        assert page.headers["x-frame-options"] == "SAMEORIGIN"
        assert 'src="/' not in page.text
        assert client.get("app.js").status_code == 200
        assert client.get("api/state").status_code == 200
        forwarded = {
            "x-forwarded-host": "ha.local:8123",
            "origin": "https://ha.local:8123",
            "x-forwarded-proto": "https",
        }
        assert client.post("api/interface/classic", headers=forwarded, json={}).json()[
            "text"
        ]
        with client.websocket_connect(
            "ws://localhost/panel/api/events", headers=forwarded
        ):
            pass
        with client.websocket_connect("ws://localhost/panel/host") as ws:
            assert ws.receive_json()["type"] == "hello"
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect("ws://localhost/panel/host", headers=forwarded),
        ):
            pytest.fail("browser reached host link")


def test_files(client, server, tmp_path):
    original = client.post("api/project/new", json={"name": "Home"})
    assert original.status_code == 200, original.text
    assert original.json()["project"] == "Home"
    with client.websocket_connect("ws://localhost/api/events") as ws:
        project = server.runtime.project
        server.runtime.executor.run(lambda: project.set_project_name("Changed"))
        assert ws.receive_json() == {
            "kind": "changed",
            "revision": client.get("api/state").json()["revision"],
        }
    for expected in ("Home (Trial).xknx", "Home (Trial) (2).xknx"):
        response = client.post(
            "api/project/open", json={"name": "Home.xknx", "copy": True}
        )
        assert response.status_code == 200, response.text
        assert response.json()["is_copy"] and response.json()["project"] == "Changed"
        assert (tmp_path / "files" / expected).is_file()
    assert len(client.get("api/files").json()) == 3
    server.runtime.executor.run(lambda: project.set_project_password("secret"))
    assert not client.post(
        "api/project/open", json={"name": "Home.xknx", "copy": False}
    ).json()["is_copy"]
    data = {"name": expected, "copy": False}
    assert client.post("api/project/open", json=data).status_code == 422
    assert (
        client.post("api/project/open", json={**data, "password": "secret"}).status_code
        == 200
    )


def test_traversal_and_upload(client, tmp_path, monkeypatch):
    outside = tmp_path / "outside.xknx"
    outside.write_bytes(b"untouched")
    (tmp_path / "files" / "link.xknx").symlink_to(outside)
    for name in (
        "../outside.xknx",
        "/outside.xknx",
        "..\\outside.xknx",
        ".hidden.xknx",
        "x.txt",
    ):
        assert client.post("api/files", files={"file": (name, b"x")}).status_code == 422
        assert (
            client.post(
                "api/project/open", json={"name": name, "copy": False}
            ).status_code
            == 422
        )
    assert (
        client.post(
            "api/project/open", json={"name": "link.xknx", "copy": False}
        ).status_code
        == 404
    )
    assert client.get("api/files").json() == []
    assert outside.read_bytes() == b"untouched"
    assert client.get("/%2e%2e/contract.py").status_code == 404
    monkeypatch.setattr("editor_concept.server.MAX_UPLOAD", 10)
    assert (
        client.post("api/files", files={"file": ("a.xknx", b"x" * 11)}).status_code
        == 413
    )
    assert (
        client.post("api/files", files={"file": ("a.xknx", b"x" * 10)}).json()["size"]
        == 10
    )


def test_import(client, tmp_path):
    archive = (
        ROOT / "packages/proj/tests/fixtures/xknx_test_project_no_password.knxproj"
    )
    uploaded = client.post(
        "api/files", files={"file": ("House.knxproj", archive.read_bytes())}
    )
    assert uploaded.json()["name"] == "House.knxproj"
    result = client.post(
        "api/project/open", json={"name": "House.knxproj", "copy": True}
    )
    assert result.status_code == 200, result.text
    assert result.json()["project"] and result.json()["is_copy"]
    guid = project_guid(tmp_path / "files" / result.json()["file"])
    other = (
        client.post("api/project/open", json={"name": "House.knxproj", "copy": False})
        .raise_for_status()
        .json()
    )
    assert guid and guid != project_guid(tmp_path / "files" / other["file"])
    root = tmp_path / "files"
    assert client.post(
        "api/project/open", json={"name": result.json()["file"], "copy": False}
    ).json()["is_copy"]
    saved = (root / other["file"]).read_bytes()
    again = client.post(
        "api/project/open", json={"name": "House.knxproj", "copy": False}
    )
    assert again.status_code == 409
    assert other["file"] in again.json()["error"]["text"]
    assert (root / other["file"]).read_bytes() == saved
    assert (root / "House.knxproj").read_bytes() == archive.read_bytes()
    assert len(client.get("api/files").json()) == 3
    assert client.get("api/state").json()["file"] == result.json()["file"]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_launch(tmp_path, client, server):
    assert client.post("api/project/new", json={"name": "Launch"}).status_code == 200
    guid = server.runtime.executor.run(server.runtime.project.ensure_guid)
    assert client.post("api/project/new", json={"name": "Other"}).status_code == 200
    port, mcp = free_port(), free_port()
    args = [
        sys.executable,
        "-m",
        "editor_gui.main",
        "--interface=concept",
        f"--web=127.0.0.1:{port}",
        "--web-proxy-ip=127.0.0.1",
        f"--web-files={tmp_path}/files",
        "--web-no-browser",
        "--web-no-tray",
        "--home-assistant",
        "--new-instance",
        f"--mcp=127.0.0.1:{mcp}",
        "--mcp-url=http://ha.local/mcp",
        "--language=de",
        str(tmp_path / "files" / "Launch.xknx"),
    ]
    env = {**os.environ, "XKNX_WEB_PASSWORD": "test", "XKNX_MCP_AUTH_TOKEN": "session"}
    process = subprocess.Popen(args, cwd=tmp_path, env=env)
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}/", trust_env=False
        ) as client:
            for _ in range(300):
                assert process.poll() is None
                try:
                    if client.get("/").status_code == 200:
                        break
                except (httpx.ConnectError, httpx.ReadTimeout):
                    pass
                time.sleep(0.1)
            login(client)
            assert client.get("api/state").json()["home_assistant"]
            assert client.get("api/state").json()["project"] == "Launch"
            for _ in range(300):
                try:
                    response = client.post(f"http://127.0.0.1:{mcp}/mcp", json={})
                    assert response.status_code == 401
                    break
                except (httpx.ConnectError, httpx.ReadTimeout):
                    time.sleep(0.1)
            else:
                pytest.fail("MCP did not start")
            check_host_link(client, port, guid, tmp_path / "files")
        process.terminate()
        assert process.wait(timeout=15) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def test_busy_during_switch(client, server, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    entered = threading.Event()
    release = threading.Event()

    def hold(request, progress):
        progress(3, 10)
        assert server.runtime.project.build_progress
        server.runtime.project.build_progress(3, 10, "Private")
        entered.set()
        assert release.wait(5)

    monkeypatch.setattr(server.files, "open", hold)
    with ThreadPoolExecutor(1) as pool:
        opening = pool.submit(
            client.post, "api/project/open", json={"name": "Test.knxproj", "copy": True}
        )
        try:
            assert entered.wait(5)
            assert "3/10" in client.get("api/state").json()["busy"]
            assert client.request("DELETE", "api/files", json={}).status_code == 423
            with client.websocket_connect("ws://localhost/api/events") as ws:
                event = ws.receive_json()
                assert event["step"] == "devices"
                assert (event["done"], event["total"]) == (3, 10)
                assert "Private" not in str(event)
            result = client.post("api/project/new", json={"name": "other"})
            assert result.status_code == 423
            assert result.json()["error"]["code"] == "busy"
        finally:
            release.set()
        assert opening.result().status_code == 200
        assert server.runtime.project.build_progress is None


def test_product_load_without_revision_change(client, server, monkeypatch):
    revision = client.get("api/state").json()["revision"]
    ready = threading.Event()

    def poll():
        if ready.is_set():
            ready.clear()
            return True
        return False

    monkeypatch.setattr(server.model, "poll", poll)
    with client.websocket_connect("ws://localhost/api/events") as ws:
        ready.set()
        assert ws.receive_json() == {"kind": "changed", "revision": revision}


def test_timeout(client, server, monkeypatch):
    def timeout(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(server.runtime.executor, "run", timeout)
    response = client.get("api/state")
    assert response.status_code == 423
    assert response.json()["error"]["code"] == "busy"


def test_edits_and_revisions(client):
    assert client.get("api/tree").json()["error"]["code"] == "no_project"
    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    tree = client.get("api/tree").json()
    building = tree["spaces"][0]
    edit = {
        "revision": tree["revision"],
        "kind": "space",
        "id": building["id"],
        "name": "Updated",
    }
    assert (
        client.post("api/details", json={**edit, "revision": True}).status_code == 422
    )
    changed = client.post("api/details", json=edit)
    assert changed.status_code == 200, changed.text
    assert client.get(f"api/spaces/{building['id']}").json()["name"] == "Updated"
    assert client.post("api/details", json=edit).json()["error"]["code"] == "stale"
    undone = client.post("api/undo", json={"revision": changed.json()["revision"]})
    assert undone.status_code == 200
    assert client.get("api/tree").json()["spaces"][0]["name"] == building["name"]
    assert (
        client.post(
            "api/redo", json={"revision": undone.json()["revision"]}
        ).status_code
        == 200
    )


def test_delete_group_and_address(client, server):
    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    run = server.runtime.executor.run
    ga = run(lambda: server.runtime.project.create_group_address("1/1/1", "Hall"))
    info = client.get(f"api/group-addresses/{ga}").raise_for_status().json()
    main, middle = info["range_ids"]
    assert client.get("api/group-addresses").json()[0]["range_id"] == middle
    revision = info["revision"]
    remove = f"api/group-ranges/{middle}/remove"
    assert client.post(remove, json={"revision": revision}).status_code == 422
    for ids in ([True], ["1"]):
        assert (
            client.post(
                "api/group-addresses/remove", json={"revision": revision, "ids": ids}
            ).status_code
            == 422
        )
    changed = (
        client.post(
            "api/group-addresses/remove", json={"revision": revision, "ids": [ga]}
        )
        .raise_for_status()
        .json()
    )
    assert client.post(remove, json={"revision": revision}).status_code == 409
    client.post(remove, json={"revision": changed["revision"]}).raise_for_status()
    assert [g["id"] for g in client.get("api/group-ranges").json()] == [main]


def test_details(client):
    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    tree = client.get("api/tree").json()
    space = tree["spaces"][0]["id"]
    edit = {"revision": tree["revision"], "kind": "space", "id": space}
    for wrong in (
        {"name": None},
        {"comment": 1},
        {"kind": "point", "name": "X"},
        {"space_id": "1"},
    ):
        assert client.post("api/details", json={**edit, **wrong}).status_code == 422
    changed = client.post(
        "api/details", json={**edit, "name": "Süd", "comment": "eins\nzwei"}
    )
    assert changed.status_code == 200, changed.text
    view = client.get(f"api/spaces/{space}").json()
    assert client.get(f"api/spaces/{space}?cards=0").json()["devices"] == []
    assert client.get("api/cards?ids=bad").status_code == 422
    assert client.get("api/cards?ids=" + "1," * 32 + "2").status_code == 422
    assert (view["name"], view["description"]) == ("Süd", "")
    assert (view["comment"], view["comment_formatted"]) == ("eins\nzwei", False)
    stale = client.post("api/details", json={**edit, "name": "Nord"})
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "stale")


def check_host_link(client, port, guid, files):
    import json

    from websockets.sync.client import connect

    from xknxeditor.home_assistant.service import (
        CREATED_BY,
        DEBOUNCE_SECONDS,
    )

    headers = {"Cookie": "xknx_web_session=" + client.cookies["xknx_web_session"]}
    with connect(
        f"ws://127.0.0.1:{port}/host", additional_headers=headers, proxy=None
    ) as peer:
        hello = json.loads(peer.recv(timeout=5))
        assert hello["type"] == "hello"
        peer.send(
            json.dumps(
                {
                    "type": "hello",
                    "protocol": hello["protocol"],
                    "home_assistant": "test",
                }
            )
        )
        peer.send(
            json.dumps(
                {
                    "type": "knx",
                    "loaded": True,
                    "project": {
                        "guid": guid,
                        "created_by": CREATED_BY,
                        "last_modified": "",
                    },
                    "function_suggestions": True,
                }
            )
        )

        def quiet():
            with pytest.raises(TimeoutError):
                peer.recv(timeout=DEBOUNCE_SECONDS + 0.8)

        quiet()
        trial = (
            client.post("api/project/open", json={"name": "Launch.xknx", "copy": True})
            .raise_for_status()
            .json()
        )
        tree = client.get("api/tree").json()
        client.post(
            "api/details",
            json={
                "kind": "space",
                "id": tree["spaces"][0]["id"],
                "revision": trial["revision"],
                "name": "Trial building",
            },
        ).raise_for_status()
        quiet()
        for name in ("Other.xknx", trial["file"], "Launch.xknx"):
            client.post(
                "api/project/open", json={"name": name, "copy": False}
            ).raise_for_status()
            if name == trial["file"]:
                assert (
                    client.get("api/tree").json()["spaces"][0]["name"]
                    == "Trial building"
                )
                quiet()
        quiet()
        assert client.get("api/tree").json()["spaces"][0]["name"] != "Trial building"
        assert project_guid(files / trial["file"]) != guid
        assert project_guid(files / "Launch.xknx") == guid


def project_guid(path):
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT guid FROM projects").fetchone()[0]


def test_protected_trial(client, server, tmp_path):
    client.post("api/project/new", json={"name": "Private"}).raise_for_status()
    project = server.runtime.project
    run = server.runtime.executor.run
    original = run(project.ensure_guid)
    run(lambda: project.set_project_password("secret"))
    client.post("api/project/new", json={"name": "Other"}).raise_for_status()
    request = {"name": "Private.xknx", "copy": True}
    assert client.post("api/project/open", json=request).status_code == 422
    trial = (
        client.post("api/project/open", json={**request, "password": "secret"})
        .raise_for_status()
        .json()
    )
    trial_guid = run(project.ensure_guid)
    assert trial_guid and trial_guid != original
    client.post(
        "api/project/open", json={"name": "Other.xknx", "copy": False}
    ).raise_for_status()
    reopen = {"name": trial["file"], "copy": False}
    assert client.post("api/project/open", json=reopen).status_code == 422
    client.post(
        "api/project/open", json={**reopen, "password": "secret"}
    ).raise_for_status()
    assert run(project.ensure_guid) == trial_guid
    assert client.get("api/state").json()["is_copy"]
    assert project_guid(tmp_path / "files" / "Private.xknx") == original


@pytest.mark.parametrize("proxy", [False, True])
def test_network_requires_password(monkeypatch, proxy):
    from editor_concept.app import start

    from xknxeditor.app.interfaces import Start

    monkeypatch.delenv("XKNX_WEB_PASSWORD", raising=False)
    args = ["editor", "--web=0.0.0.0:0", "--web-no-browser", "--web-no-tray"]
    if proxy:
        args.append("--web-trust-proxy")
    with pytest.raises(SystemExit, match="requires XKNX_WEB_PASSWORD"):
        start(Start(args, [], []))


@pytest.mark.parametrize("inside", [True, False])
async def test_mcp_home_assistant_tools(server, monkeypatch, inside):
    from editor_concept import app
    from editor_mcp.server import build_server
    from fastmcp import Client

    options = host.HostOptions(home_assistant=inside, mcp_port=8765)
    monkeypatch.setattr(host, "_current", options)
    servers = []

    def start(plugin, *_args):
        servers.append(build_server(plugin._context()))

    monkeypatch.setattr(app.McpServerPlugin, "start", start)
    app._mcp(server.runtime)
    async with Client(servers[0]) as client:
        names = {tool.name for tool in await client.list_tools()}
    if inside:
        assert "home_assistant_status" in names
        assert "home_assistant_send_keys" not in names
    else:
        assert not any(name.startswith("home_assistant_") for name in names)


def test_mcp_port_in_use(tmp_path, monkeypatch, caplog):
    from editor_concept import app

    from xknxeditor.app.interfaces import Start

    served = []
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        args = [
            "editor",
            "--web=127.0.0.1:0",
            "--web-no-browser",
            "--web-no-tray",
            f"--web-files={tmp_path}",
            f"--mcp=127.0.0.1:{port}",
        ]
        monkeypatch.setattr(host, "_current", host.host_options(args))
        start_mcp = app._mcp

        def mcp(runtime):
            assert runtime.connection.offline
            start_mcp(runtime)

        monkeypatch.setattr(app, "_mcp", mcp)

        def serve(http, sockets):
            http.started = True
            served.append(True)

        monkeypatch.setattr(app.uvicorn.Server, "run", serve)
        app.start(Start(args, [], []))
    assert served == [True]
    assert f"port {port} is already in use" in caplog.text


async def test_stream_upload(server, tmp_path):
    import asyncio

    root = tmp_path / "files"
    transport = httpx.ASGITransport(app=server.app(), client=("testclient", 1234))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as client:
        await client.post("/login", data={"password": "test"})
        headers = {"content-type": "multipart/form-data; boundary=example"}
        start = b'--example\r\nContent-Disposition: form-data; name="file"; filename="house.xknx"\r\n\r\n'
        block = b"x" * (2 * 1024 * 1024)
        ready = asyncio.Event()
        resume = asyncio.Event()

        async def chunks():
            yield start + block
            ready.set()
            await resume.wait()
            yield b"tail\r\n--example--\r\n"

        task = asyncio.create_task(
            client.post("/api/files", content=chunks(), headers=headers)
        )
        try:
            await asyncio.wait_for(ready.wait(), timeout=5)
            (staged,) = root.iterdir()
            assert staged.name.startswith(".xknx-concept-upload-")
            assert staged.stat().st_size > 1024 * 1024
            other = await client.post(
                "/api/files", files={"file": ("blocked.xknx", b"data")}
            )
            assert other.status_code == 423 and other.json()["error"]["code"] == "busy"
        finally:
            resume.set()
            result = await task
        assert result.status_code == 200, result.text
        assert (root / "house.xknx").read_bytes() == block + b"tail"
        truncated = await client.post(
            "/api/files", headers=headers, content=start + b"unfinished"
        )
        assert truncated.status_code == 422
        assert list(root.iterdir()) == [root / "house.xknx"]


def test_cleanup_staged_files(tmp_path, server):
    from editor_concept.files import Files

    root = tmp_path / "files"
    stale = root / (".xknx-concept-upload-99999999-" + "a" * 32 + ".part")
    stale.touch()
    copy = root / (".xknx-concept-copy-99999999-" + "c" * 32 + ".part")
    copy.touch()
    Path(f"{copy}-journal").touch()
    (root / (f".xknx-concept-upload-{os.getpid()}-" + "b" * 32 + ".part")).touch()
    keep = [".other.part", ".xknx-concept-upload-mine.part", stale.name + ".xknx"]
    for name in keep:
        (root / name).touch()
    Files(root, server.runtime.project)
    assert {p.name for p in root.iterdir()} == set(keep)


def test_classic_reconnect(client):
    client.cookies.clear()
    for _ in range(2):
        response = client.head("favicon.png")
        assert response.status_code == 200 and not response.content
    with client.websocket_connect("ws://localhost/ws") as socket:
        assert socket.receive()["code"] == 4403
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(
            "ws://localhost/ws", headers={"origin": "http://other"}
        ),
    ):
        pytest.fail("accepted foreign origin")


def test_trial_restart(client, server, tmp_path):
    from editor_concept.files import Files

    root = tmp_path / "files"
    client.post("api/project/new", json={"name": "Office"}).raise_for_status()

    def opened(name, copy):
        return (
            client.post("api/project/open", json={"name": name, "copy": copy})
            .raise_for_status()
            .json()
        )

    first = opened("Office.xknx", True)["file"]
    second = opened(first, True)["file"]
    assert second == "Office (Trial) (2).xknx"
    assert opened(second, True)["file"] == "Office (Trial) (3).xknx"
    client.post("api/project/new", json={"name": "Real (Trial)"}).raise_for_status()
    (root / first).rename(root / "Renamed.xknx")
    server.files = Files(root, server.runtime.project)
    trials = {item["name"]: item["trial"] for item in client.get("api/files").json()}
    assert trials["Renamed.xknx"] and trials[second]
    assert not trials["Real (Trial).xknx"] and not trials["Office.xknx"]
    assert opened("Renamed.xknx", False)["is_copy"]
    assert not opened("Office.xknx", False)["is_copy"]


@pytest.mark.parametrize("startup", [False, True])
def test_stop_import(startup, monkeypatch, tmp_path):
    import signal

    from editor_concept import app

    from xknxeditor.app.interfaces import Start
    from xknxeditor.app.runtime.projects import ProjectFiles
    from xknxeditor.prod.errors import check_cancelled

    root = tmp_path / "files"
    root.mkdir()
    archive = root / "House.knxproj"
    archive.write_bytes(b"fixture")
    args = [
        "editor",
        "--web=127.0.0.1:0",
        "--web-no-browser",
        "--web-no-tray",
        f"--web-files={root}",
    ]
    if startup:
        args.append(str(archive))
    cancelled = []

    def importing(*args, cancel=None, **kwargs):
        # Invoke the installed handler directly. Sending SIGTERM with os.kill
        # on Windows would terminate the test process unconditionally.
        stop = signal.getsignal(signal.SIGTERM)
        assert callable(stop)
        stop(signal.SIGTERM, None)
        assert cancel is not None and cancel.is_set()
        cancelled.append(True)
        check_cancelled(cancel)

    def serve(http, sockets):
        http.started = True
        with TestClient(http.config.app, base_url="http://localhost") as client:
            response = client.post(
                "api/project/open", json={"name": archive.name, "copy": True}
            )
            cancelled.append(response.json()["error"]["code"])

    monkeypatch.delenv("XKNX_WEB_PASSWORD", raising=False)
    monkeypatch.setattr(host, "_current", host.host_options(args))
    monkeypatch.setattr(app, "_mcp", lambda runtime: None)
    monkeypatch.setattr(ProjectFiles, "import_knxproj", importing)
    monkeypatch.setattr(app.uvicorn.Server, "run", serve)
    app.start(Start(args, [], []))
    assert cancelled == ([True] if startup else [True, "busy"])
    assert list(root.iterdir()) == [archive]


def test_interrupted_reservation(server, tmp_path):
    from editor_concept.files import Files

    root = tmp_path / "files"
    (root / "unrelated.xknx").touch()
    (root / "unrelated.xknx.import-99999999.old").write_bytes(b"keep")
    (root / "unrelated.xknx.import-99999999.tmp").write_bytes(b"keep")
    script = """
import os, sys
from pathlib import Path
from editor_concept.files import Files
files = Files(Path(sys.argv[1]), None)
with files._reserve("House.xknx") as dest:
    Path(f"{dest}.import-{os.getpid()}.tmp").write_bytes(b"partial")
    Path(f"{dest}.import-{os.getpid()}.tmp-journal").touch()
    with files._reserve("Installed.xknx") as installed:
        installed.rename(f"{installed}.import-{os.getpid()}.old")
        installed.write_bytes(b"finished")
        print("ready", flush=True)
        sys.stdin.readline()
"""
    with subprocess.Popen(
        [sys.executable, "-c", script, str(root)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        try:
            assert child.stdout.readline().strip() == b"ready"
            other = Files(root, server.runtime.project)
            assert (root / "House.xknx").exists()
            assert (root / f"House.xknx.import-{child.pid}.tmp").exists()
            assert [entry["name"] for entry in other.list_files()] == ["Installed.xknx"]
        finally:
            child.kill()
    Files(root, server.runtime.project)
    assert sorted(p.name for p in root.iterdir()) == [
        "Installed.xknx",
        "unrelated.xknx",
        "unrelated.xknx.import-99999999.old",
        "unrelated.xknx.import-99999999.tmp",
    ]


def test_cleanup_after_install(server, tmp_path):
    from editor_concept.files import Files

    root = tmp_path / "files"
    with server.files._reserve("House.xknx") as dest:
        old = Path(f"{dest}.import-{os.getpid()}.old")
        os.link(dest, old)
        dest.unlink()
        dest.write_bytes(b"installed")
        Files(root, server.runtime.project)
        assert old.exists()
        assert dest.read_bytes() == b"installed"
    old.unlink()
    with server.files.staging() as (staged, _):
        Files(root, server.runtime.project)
        assert staged.exists()


@pytest.mark.parametrize("locale", ["de_DE", "en", "fr"])
def test_server_language(client, server, locale, monkeypatch):
    from editor_concept.server import busy

    from xknxeditor.app import i18n

    monkeypatch.setattr(i18n, "_current_locale", locale)
    german = locale.startswith("de")
    invalid = client.post("api/project/new", json={"name": "../x"})
    assert invalid.json()["error"]["text"] == (
        "Bitte einen Projektnamen ohne Pfad eingeben."
        if german
        else "Enter a project name without a path."
    )
    monkeypatch.setattr("editor_concept.server.MAX_UPLOAD", 1)
    large = client.post("api/files", files={"file": ("a.xknx", b"xx")})
    assert large.json()["error"]["text"] == (
        "Datei zu groß." if german else "File too large."
    )
    assert busy().text == (
        "Der Editor ist beschäftigt. Bitte gleich noch einmal versuchen."
        if german
        else "The editor is busy. Try again shortly."
    )
    server._progress(1, 2)
    assert server._event["text"] == (
        "Projekt wird geöffnet… 1/2" if german else "Opening project… 1/2"
    )
    response = client.post("api/interface/classic", json={})
    assert response.json()["text"] == (
        "Die Benutzeroberfläche ändert sich beim nächsten Start des Editors."
        if german
        else "The user interface will change the next time you start the editor."
    )


@pytest.mark.parametrize("copy", [False, True])
@pytest.mark.parametrize("protected", [False, True])
def test_archive_protection(client, tmp_path, copy, protected):
    from packages.proj.tests.project_model_fixture import knxproj_variant

    archive = knxproj_variant(
        tmp_path / "files" / "House.knxproj", password="secret" if protected else None
    )
    imported = (
        client.post(
            "api/project/open",
            json={"name": archive.name, "copy": copy, "password": "secret"},
        )
        .raise_for_status()
        .json()
    )
    assert imported["is_copy"] == copy
    client.post("api/project/new", json={"name": "Other"}).raise_for_status()
    reopen = {"name": imported["file"], "copy": False}
    assert client.post("api/project/open", json=reopen).status_code == (
        422 if protected else 200
    )
    if protected:
        client.post(
            "api/project/open", json={**reopen, "password": "secret"}
        ).raise_for_status()


@pytest.mark.parametrize("copy", [False, True])
@pytest.mark.parametrize("suffix", ["knxproj", "xknx"])
def test_wrong_password(client, server, tmp_path, monkeypatch, suffix, copy):
    from packages.proj.tests.project_model_fixture import knxproj_variant
    from xknxeditor.app import i18n

    root = tmp_path / "files"
    name = f"Private.{suffix}"
    if suffix == "knxproj":
        knxproj_variant(root / name, password="secret")
    else:
        client.post("api/project/new", json={"name": "Private"}).raise_for_status()
        server.runtime.executor.run(
            lambda: server.runtime.project.set_project_password("secret")
        )
    client.post("api/project/new", json={"name": "Other"}).raise_for_status()
    before = set(root.iterdir())
    request = {"name": name, "copy": copy}
    for locale, text in [
        ("de", "Das Projektpasswort ist falsch."),
        ("en", "The project password is wrong."),
    ]:
        monkeypatch.setattr(i18n, "_current_locale", locale)
        missing = client.post("api/project/open", json=request)
        wrong = client.post("api/project/open", json={**request, "password": "wrong"})
        assert wrong.status_code == missing.status_code == 422
        assert wrong.json()["error"] == {"code": "refused", "text": text}
        assert missing.json()["error"]["code"] == "password_required"
        assert missing.json()["error"]["text"] != text
        assert client.get("api/state").json()["project"] == "Other"
        assert set(root.iterdir()) == before


@pytest.mark.parametrize("copy", [False, True])
@pytest.mark.parametrize("suffix", ["knxproj", "xknx"])
def test_unreadable_project(client, tmp_path, monkeypatch, suffix, copy):
    from packages.proj.tests.project_model_fixture import knxproj_fixture
    from xknxeditor.app import i18n

    root = tmp_path / "files"
    path = root / f"Damaged.{suffix}"
    for locale, data, text in [
        ("en", b"x", "The file is not a readable project."),
        (
            "de",
            knxproj_fixture().read_bytes()[:-100],
            "Die Datei ist kein lesbares Projekt.",
        ),
    ]:
        monkeypatch.setattr(i18n, "_current_locale", locale)
        path.write_bytes(data)
        response = client.post(
            "api/project/open", json={"name": path.name, "copy": copy}
        )
        assert response.status_code == 422, response.text
        assert response.json()["error"] == {"code": "refused", "text": text}
        assert list(root.iterdir()) == [path]
        assert path.read_bytes() == data


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("spaces", dict(parent_id=None, type="Building", name="A")),
        ("devices/1/remove", dict(confirm_lost_key=False)),
        ("devices/1/copy", dict(count=1, include_links=False)),
    ],
)
def test_building_requests(client, path, body):
    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    rev = client.get("api/tree").json()["revision"]
    url = "api/" + path
    assert client.post(url, json={"revision": rev}).status_code == 422
    assert client.post(url, json=dict(body, revision=rev - 1)).status_code == 409
    if path.endswith("copy"):
        for bad in (0, 21, True):
            assert (
                client.post(url, json=dict(body, revision=rev, count=bad)).status_code
                == 422
            )


PRODUCT = ROOT / "packages/prod/tests/fixtures/gira_2gang_button_interface.knxprod"


def import_product(client):
    return client.post(
        "api/catalog/import", files={"file": (PRODUCT.name, PRODUCT.read_bytes())}
    )


def finished(client):
    for _ in range(500):
        job = client.get("api/catalog/job").raise_for_status().json()
        if job["state"] != "running":
            return job
        time.sleep(0.02)
    pytest.fail("Catalog job still running")


def test_catalog_offline(client, server, monkeypatch, tmp_path):
    import sqlite3
    import urllib.request
    import zipfile

    from xknxeditor.app import master_data
    from xknxeditor.app.plugins.project.tests.device_resolution_support import (
        _project_with_device,
    )

    with zipfile.ZipFile(PRODUCT) as archive:
        master = archive.read("knx_master.xml")
    monkeypatch.setattr(master_data, "master_xml_bytes", lambda: master)
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *a, **k: pytest.fail("network")
    )
    path, device, _ = _project_with_device(tmp_path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE projects SET imported_product_members = NULL")
        db.execute("DELETE FROM product_data")
    path.replace(tmp_path / "files" / path.name)
    state = (
        client.post("api/project/open", json={"name": path.name, "copy": False})
        .raise_for_status()
        .json()
    )
    url = f"api/devices/{device}"
    assert not client.get(url).json()["card"]["loaded"]
    assert client.get("api/catalog/products").json()["total"] == 0
    assert client.get("api/catalog/job").json() is None
    with client.websocket_connect("ws://localhost/api/events") as ws:
        for new in (1, 0):
            assert (
                import_product(client).raise_for_status().json()["state"] == "running"
            )
            job = finished(client)
            assert job["state"] == "done"
            result = job["result"]
            assert result["new"] == new and result["refreshed"]
            [product] = result["products"]
            assert ws.receive_json() == {
                "kind": "changed",
                "revision": state["revision"],
            }
    for q in (product["order_number"], " ".join(reversed(product["name"].split()))):
        assert client.get("api/catalog/products", params={"q": q}).json()[
            "products"
        ] == [product]
    for _ in range(100):
        if client.get(url).json()["card"]["loaded"]:
            break
        time.sleep(0.05)
    else:
        pytest.fail("Missing application did not load")


@pytest.mark.parametrize("shutdown", [False, True])
def test_catalog_cancel(client, server, monkeypatch, shutdown):
    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    catalog = server.runtime.api.catalog
    entered = threading.Event()
    original = catalog.import_product_source_contents

    def wait(data, **options):
        options["parsed_share"](0.42)
        entered.set()
        assert options["cancel"].wait(5)
        return original(data, **options)

    monkeypatch.setattr(catalog, "import_product_source_contents", wait)
    job = import_product(client).raise_for_status().json()
    assert entered.wait(3)
    assert client.get("api/catalog/job").json()["done"] == 42
    for path in ("state", "tree"):
        assert client.get("api/" + path).status_code == 200
    assert import_product(client).status_code == 423
    cancel = "api/catalog/job/cancel"
    assert client.post(cancel, json={"id": job["id"] - 1}).status_code == 409
    started = time.monotonic()
    if shutdown:
        server.catalog.stop()
    else:
        client.post(cancel, json={"id": job["id"]}).raise_for_status()
    assert finished(client)["state"] == "cancelled"
    assert time.monotonic() - started < 3
    assert client.get("api/catalog/products").json()["total"] == 0


def test_catalog_invalid(client, tmp_path, monkeypatch):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("content.xml", "")
    for name, data in (
        ("bad.zip", PRODUCT.read_bytes()),
        ("bad.knxprod", b"x"),
        ("other.knxprod", buf.getvalue()),
        ("raw.knxprod", b"<KNX" + PRODUCT.read_bytes()),
    ):
        response = client.post("api/catalog/import", files={"file": (name, data)})
        assert response.status_code == 422
    monkeypatch.setattr("editor_concept.catalog.MAX_PRODUCT", 100)
    assert import_product(client).status_code == 413
    assert not list((tmp_path / "files").glob("*.part"))


def test_catalog_page(client, server, monkeypatch):
    from xknxeditor.catalog import ProductSummary

    products = [
        ProductSummary(str(i), "hp", f"Name {i:04}", "", None, str(i % 2), None)
        for i in reversed(range(1000))
    ]
    products.append(products[0])
    path = "api/catalog/products"
    with server.runtime.project.io_lock:
        assert client.get(path).status_code == 423
    monkeypatch.setattr(server.runtime.api.catalog, "get_products", lambda: products)
    for invalid in ("0", "-1", "1.5", "", "abc"):
        assert client.get(path + "?limit=" + invalid).status_code == 422
    page = client.get(path).json()
    assert page["total"] == page["catalog_size"] == 1000
    assert len(page["products"]) == 200
    assert [
        p["product_ref_id"] for p in client.get(path + "?limit=1000").json()["products"]
    ] == [str(i) for parity in (0, 1) for i in range(parity, 1000, 2)]
    filtered = client.get(path + "?manufacturer=1").json()
    assert filtered["total"] == 500 and len(filtered["manufacturers"]) == 2


def test_catalog_refresh_busy(client, server, monkeypatch):
    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    with server.runtime.project.io_lock:
        import_product(client).raise_for_status()
        for _ in range(300):
            job = client.get("api/catalog/job").json()
            if not job["can_cancel"]:
                break
            time.sleep(0.02)
        assert job["state"] == "running" and job["done"] == 100
    assert finished(client)["result"]["refreshed"]
    monkeypatch.setattr("editor_concept.catalog.REFRESH_SECONDS", 0)
    with server.runtime.project.io_lock:
        import_product(client).raise_for_status()
        job = finished(client)
        assert job["state"] == "done" and not job["result"]["refreshed"]


def test_catalog_failure_after_store(client, server, monkeypatch):
    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    catalog = server.runtime.api.catalog
    original = catalog.import_product_source_contents
    refreshed = threading.Event()

    def fail(data, **options):
        original(data, **options)
        raise ValueError

    monkeypatch.setattr(catalog, "import_product_source_contents", fail)
    monkeypatch.setattr(
        server.runtime.project, "refresh_catalog_resolution", refreshed.set
    )
    import_product(client).raise_for_status()
    job = finished(client)
    assert job["state"] == "failed" and job["error"]
    assert refreshed.is_set()


def test_catalog_stop_import(monkeypatch, tmp_path):
    import signal

    from editor_concept import app

    from xknxeditor.app.interfaces import Start
    from xknxeditor.app.plugins.catalog.service import CatalogService
    from xknxeditor.prod.errors import check_cancelled

    args = [
        "editor",
        "--web=127.0.0.1:0",
        "--web-no-browser",
        "--web-no-tray",
        f"--web-files={tmp_path}",
    ]
    cancelled = threading.Event()

    def importing(self, data, *, cancel, **kwargs):
        stop = signal.getsignal(signal.SIGTERM)
        stop(signal.SIGTERM, None)
        if cancel.is_set():
            cancelled.set()
        check_cancelled(cancel)

    def serve(http, sockets):
        http.started = True
        with TestClient(http.config.app, base_url="http://localhost") as client:
            import_product(client).raise_for_status()
            cancelled.wait(3)

    monkeypatch.delenv("XKNX_WEB_PASSWORD", raising=False)
    monkeypatch.setattr(host, "_current", host.host_options(args))
    monkeypatch.setattr(app, "_mcp", lambda runtime: None)
    monkeypatch.setattr(CatalogService, "import_product_source_contents", importing)
    monkeypatch.setattr(app.uvicorn.Server, "run", serve)
    app.start(Start(args, [], []))
    assert cancelled.is_set()


def test_catalog_versions(client, server, monkeypatch):
    from dataclasses import replace

    from editor_concept import catalog

    from xknxeditor.catalog import ProductSummary

    first = ProductSummary("p", "hp", "Switch", "B", "app", "m", "Manufacturer", 16)
    newer = replace(first, hardware2program_ref_id="new", application_version=33)
    other = replace(
        first,
        product_ref_id="other",
        order_number="A",
        application_id=None,
        application_version=None,
    )
    source = [first, newer, other, replace(first, name="Another listing")]
    monkeypatch.setattr(server.runtime.api.catalog, "get_products", lambda: source)
    url = "api/catalog/products"
    rows = client.get(url).json()["products"]
    assert [row["version"] for row in rows] == ["", "V2.1", "V1.0"]
    assert not rows[0]["has_application"] and rows[1]["has_application"]
    with monkeypatch.context() as patch:
        patch.setattr(
            catalog,
            "product_search_text",
            lambda _: pytest.fail("rebuilt search index"),
        )
        assert client.get(url + "?q=V2.1").json()["products"] == [rows[1]]
    source = [other]
    assert client.get(url).json()["products"] == [rows[0]]


def test_catalog_refresh_blocked(client, server, monkeypatch):
    catalog = server.runtime.api.catalog
    store = catalog.import_product_source_contents

    def blocked(*args, **kwargs):
        result = store(*args, **kwargs)
        server.runtime.executor.submit(lambda: time.sleep(1.5))
        return result

    monkeypatch.setattr(catalog, "import_product_source_contents", blocked)
    import_product(client).raise_for_status()
    assert finished(client)["result"]["refreshed"]


@pytest.mark.parametrize("shutdown", [False, True])
def test_catalog_refresh_after_store(client, server, monkeypatch, shutdown):
    catalog = server.runtime.api.catalog
    store = catalog.import_product_source_contents
    stored = threading.Event()
    release = threading.Event()

    def paused(*args, **kwargs):
        result = store(*args, **kwargs)
        stored.set()
        assert release.wait(5)
        return result

    monkeypatch.setattr(catalog, "import_product_source_contents", paused)
    with server.runtime.project.io_lock:
        job = import_product(client).raise_for_status().json()
        assert stored.wait(5)
        client.post("api/catalog/job/cancel", json={"id": job["id"]}).raise_for_status()
        release.set()
        for _ in range(100):
            if client.get("api/catalog/job").json()["done"] == 100:
                break
            time.sleep(0.01)
        if shutdown:
            server.catalog.stop()
            assert not finished(client)["result"]["refreshed"]
            return
        time.sleep(0.25)
    assert finished(client)["result"]["refreshed"]


def new_device_request(client):
    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    import_product(client).raise_for_status()
    [product] = finished(client)["result"]["products"]
    return dict(
        product_ref_id=product["product_ref_id"],
        hardware2program_ref_id=product["hardware2program_ref_id"],
        revision=client.get("api/state").json()["revision"],
        space_id=None,
        segment_id=None,
        name="",
        count=1,
    )


@pytest.mark.parametrize("failure", ["lookup", "parse"])
def test_failed_device_load(client, server, monkeypatch, failure):
    from xknxeditor.prod.errors import ParseError

    body = new_device_request(client)
    before = client.get("api/tree").json()
    history = server.runtime.executor.run(server.runtime.project.history)

    def fail(*args):
        raise (LookupError if failure == "lookup" else ParseError)("broken")

    monkeypatch.setattr(server.runtime.api.catalog._service, "load_application", fail)
    response = client.post("api/devices", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "refused"
    assert client.get("api/tree").json() == before
    assert server.runtime.executor.run(server.runtime.project.history) == history


@pytest.mark.parametrize("change", [True, False])
def test_device_loading(client, server, monkeypatch, change):
    from concurrent.futures import ThreadPoolExecutor

    body = new_device_request(client)
    url = "api/devices"
    assert client.post(url + "/placement", json=body).status_code == 200
    assert (
        client.post(
            url + "/placement", json=dict(body, hardware2program_ref_id="wrong")
        ).status_code
        == 404
    )
    started, release = threading.Event(), threading.Event()
    catalog = server.runtime.api.catalog._service
    load = catalog.load_application

    def held(*args):
        started.set()
        assert release.wait(10)
        return load(*args)

    monkeypatch.setattr(catalog, "load_application", held)
    with ThreadPoolExecutor() as pool:
        future = pool.submit(client.post, url, json=body)
        try:
            assert started.wait(5)
            for path in ("api/state", "api/tree"):
                assert client.get(path).status_code == 200
            if change:
                client.post(
                    "api/spaces",
                    json=dict(
                        revision=body["revision"],
                        type="Building",
                        parent_id=None,
                        name="House",
                    ),
                ).raise_for_status()
            else:
                import_product(client).raise_for_status()
                assert finished(client)["state"] == "done"
        finally:
            release.set()
        result = future.result()
    if change:
        assert result.status_code == 409
        assert client.get(url + "/1").status_code == 404
    else:
        assert result.raise_for_status().json()["device_ids"] == [1]
        assert client.get(url + "/1").status_code == 200


ONLINE = "api/catalog/online"
ITEM = "M-0008_H-8.20.2F.2F.205192.2000-0-O000A_HP-7072-21-5CC3-O000A_CI-5192.2000-1"


@pytest.fixture
def online(server, monkeypatch):
    import urllib.request

    from xknxeditor.app.plugins.catalog import online_catalog as knx

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *a, **k: pytest.fail("network")
    )
    service = server.runtime.api.catalog
    items = [
        knx.OnlineCatalogItem(ITEM, "Switch", "", True),
        knx.OnlineCatalogItem(
            "blocked",
            "Switch B",
            "",
            False,
            download_block_reason=knx.BLOCKED_EXTERNAL_SOFTWARE,
        ),
        knx.OnlineCatalogItem(
            "other", "Switch C", "", False, download_block_reason=knx.BLOCKED_NO_MARKET
        ),
        knx.OnlineCatalogItem("market", "Switch D", "", True, markets=("other",)),
        knx.OnlineCatalogItem("language", "Switch E", "", True, languages=("fr",)),
        knx.OnlineCatalogItem(
            "both", "Switch F", "", True, markets=(), languages=("fr",)
        ),
    ]
    monkeypatch.setattr(service.online_filters, "key", lambda: ("home", "de"))
    service._online_client._save_index({1: items}, None, {}, knx._IndexProgress())


def test_online_offline(client, server, online, monkeypatch):
    from unittest.mock import Mock

    for action in ("refresh", "download"):
        assert client.get(f"{ONLINE}/{action}").status_code == 404
    assert client.get("api/catalog/job").json() is None
    assert client.get(ONLINE).json()["products"] == 6
    path = ONLINE + "/products"
    assert client.get(path).json()["products"] == []
    assert client.get(path + "?limit=0").status_code == 422
    catalog = server.runtime.api.catalog
    search = Mock(wraps=catalog.search_online_products)
    monkeypatch.setattr(catalog, "search_online_products", search)
    page = client.get(path + "?q=switch&limit=1").json()
    assert len(page["products"]) == 1 and page["total"] == page["hidden"] == 3
    rows = client.get(path + "?q=switch&limit=3").json()["products"]
    assert search.call_count == 1
    assert len(rows) == 3 and sum(bool(row["blocked"]) for row in rows) == 2
    assert client.get(path + "?q=switch&hidden=1").json()["total"] == 6
    for item in ("unknown", "blocked", "other"):
        assert client.post(ONLINE + "/download", json={"id": item}).status_code == 422
    assert client.get("api/catalog/job").json() is None
    assert import_product(client).is_success
    assert finished(client)["state"] == "done"
    [local] = client.get("api/catalog/products?q=5192").json()["products"]
    assert (
        next(
            row
            for row in client.get(path + "?q=switch").json()["products"]
            if row["id"] == ITEM
        )["local"]
        == local
    )


def test_online_matching_leaves_project_free(client, server, online, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from editor_concept import catalog

    from xknxeditor.app.plugins.catalog.online_catalog import OnlineCatalogItem
    from xknxeditor.catalog import ProductSummary

    products = [
        ProductSummary(f"P{i}", f"H{i}", "Switch", None, None, "M", None)
        for i in range(5000)
    ]
    items = [OnlineCatalogItem(f"H{i}_CI-1", "Switch", "", True) for i in range(1000)]
    index = {1: items}
    monkeypatch.setattr(
        server.runtime.api.catalog._online_client, "cached_index", lambda: index
    )
    monkeypatch.setattr(server.runtime.api.catalog, "get_products", lambda: products)
    matching, release = threading.Event(), threading.Event()
    match = catalog.match_online_product

    def pause(*args):
        matching.set()
        assert release.wait(5)
        return match(*args)

    monkeypatch.setattr(catalog, "match_online_product", pause)
    with ThreadPoolExecutor() as pool:
        future = pool.submit(client.get, ONLINE + "/products?q=switch&limit=1000")
        try:
            assert matching.wait(5)
            assert client.get("api/state").status_code == 200
            assert not future.done()
        finally:
            release.set()
        rows = future.result().json()["products"]
        assert len(rows) == 1000 and all(row["local"] for row in rows)


@pytest.mark.parametrize("first", [True, False])
def test_online_refresh_cancel_resume(client, server, monkeypatch, first):
    from xknxeditor.app.plugins.catalog import online_catalog as knx

    calls = []
    waiting, release = threading.Event(), threading.Event()
    failed = {9}

    def get(url):
        part = url.split("/")[-1]
        calls.append(part)
        if part == ("Manufacturers" if first else "2"):
            waiting.set()
            assert release.wait(5)
        if part == "Manufacturers":
            return (
                "<ids>"
                + "".join(f"<unsignedShort>{i}</unsignedShort>" for i in range(1, 10))
                + "</ids>"
            ).encode()
        if int(part) in failed:
            raise knx.OnlineCatalogError("offline")
        return b'{"Entries":[{"Id":"item"}]}'

    monkeypatch.setattr(knx, "_http_get", get)
    monkeypatch.setattr(
        server.runtime.api.catalog._online_client,
        "_master_xml",
        lambda: (
            get("master")
            if first
            else b'<Master><Manufacturer KnxManufacturerId="1" Name="M"/></Master>'
        ),
    )
    path = ONLINE + "/refresh"
    job = client.post(path, json={}).raise_for_status().json()
    assert job["kind"] == "index"
    try:
        assert waiting.wait(5)
        assert client.post(path, json={}).status_code == 423
        assert import_product(client).status_code == 423
        if not first:
            for _ in range(100):
                progress = client.get("api/catalog/job").json()
                if progress["done"]:
                    break
                time.sleep(0.01)
            assert progress["done"] == 1 and progress["total"] == 9
        client.post("api/catalog/job/cancel", json={"id": job["id"]}).raise_for_status()
    finally:
        release.set()
    assert finished(client)["state"] == "cancelled"
    if first:
        assert calls == ["Manufacturers"]
        return
    status = client.get(ONLINE).json()
    assert status["products"] > 0 and status["remaining"] > 0
    client.post(path, json={}).raise_for_status()
    assert finished(client)["result"]["failed_manufacturers"] == 1
    failed.clear()
    client.post(path, json={}).raise_for_status()
    assert finished(client)["state"] == "done"
    assert calls.count("1") == 1
    assert client.get(ONLINE).json()["products"] == 9
    assert client.get(ONLINE).json()["remaining"] == 0


def test_online_download(client, online, monkeypatch):
    import json

    from xknxeditor.app.plugins.catalog import online_catalog as knx

    waiting, release = threading.Event(), threading.Event()

    def download(url, body, **kwargs):
        assert json.loads(body)["CatalogIds"] == [ITEM]
        waiting.set()
        assert release.wait(5)
        return PRODUCT.read_bytes()

    monkeypatch.setattr(knx, "_http_post", download)
    with client.websocket_connect("ws://localhost/api/events") as ws:
        for new in (1, 0):
            job = client.post(ONLINE + "/download", json={"id": ITEM}).json()
            try:
                assert job["kind"] == "download" and not job["can_cancel"]
                if new:
                    assert waiting.wait(5)
                    assert client.get("api/state").status_code == 200
                    assert client.post(ONLINE + "/refresh", json={}).status_code == 423
                    assert (
                        client.post(
                            "api/catalog/job/cancel", json={"id": job["id"]}
                        ).json()
                        == job
                    )
            finally:
                release.set()
            result = finished(client)["result"]
            assert result["refreshed"] and result["new"] == new
            assert (
                result["products"]
                == client.get("api/catalog/products").json()["products"]
            )
            assert ws.receive_json()["kind"] == "changed"


def test_online_failures(client, online, monkeypatch):
    from xknxeditor.app.plugins.catalog import online_catalog as knx

    def fail(*args, **kwargs):
        if _error:
            raise _error
        return b"broken"

    monkeypatch.setattr(knx, "_http_get", fail)
    monkeypatch.setattr(knx, "_http_post", fail)
    messages = set()
    for _error in (
        knx.OnlineCatalogError("offline"),
        knx.OnlineCatalogHTTPError("NotInAnyMarket", 400),
        knx.OnlineCatalogHTTPError("denied", 403),
        None,
    ):
        client.post(ONLINE + "/download", json={"id": ITEM}).raise_for_status()
        job = finished(client)
        assert job["state"] == "failed" and job["error"]
        messages.add(job["error"])
    assert len(messages) == 4
    unreadable = job["error"]
    _error = knx.OnlineProductFileError("broken wrapper")
    client.post(ONLINE + "/download", json={"id": ITEM}).raise_for_status()
    assert finished(client)["error"] == unreadable
    _error = knx.OnlineCatalogError("offline")
    client.post(ONLINE + "/refresh", json={}).raise_for_status()
    assert finished(client)["state"] == "failed"


def test_delete_file(client, server, tmp_path):
    root = tmp_path / "files"
    target = root / "Delete.xknx"
    target.write_bytes(b"first")
    file = client.get("api/files").json()[0]

    def delete(data=file, **kwargs):
        return client.request("DELETE", "api/files", json=data, **kwargs).status_code

    with TestClient(server.app(), base_url="http://localhost") as guest:
        assert guest.request("DELETE", "api/files", json=file).status_code == 403
    assert delete(headers={"Origin": "http://foreign"}) == 403
    (root / "link.xknx").symlink_to(target)
    (root / ".hidden.xknx").write_bytes(b"first")
    (root / "empty.xknx").touch()
    for name in (
        "../Delete.xknx",
        "./Delete.xknx",
        "dir\\Delete.xknx",
        str(target),
        ".hidden.xknx",
        ".xknx-concept-copy-1.part",
        "Delete.xknx-wal",
        "link.xknx",
        "empty.xknx",
    ):
        assert delete({**file, "name": name}) in (404, 422)
    assert delete({"name": file["name"]}) == 422
    with server._upload:
        assert delete() == 423
    assert delete({**file, "size": 1}) == 409
    assert delete({**file, "modified": "old"}) == 409
    target.write_bytes(b"replaced")
    assert delete() == 409
    assert target.read_bytes() == b"replaced"
    file = client.get("api/files").json()[0]
    for suffix in ("-wal", "-shm", "-journal"):
        side = Path(f"{target}{suffix}")
        side.write_bytes(b"keep")
        assert delete(file) == 409
        assert target.exists() and side.read_bytes() == b"keep"
        side.unlink()
    backup = root / "Delete.xknx.zip"
    backup.write_bytes(b"backup")
    with client.websocket_connect("ws://localhost/api/events") as ws:
        assert delete(file) == 200
        assert ws.receive_json()["kind"] == "files"
    assert not target.exists() and backup.read_bytes() == b"backup"
    assert (root / "link.xknx").is_symlink()
    assert delete(file) == 404


def test_delete_open(client):
    assert client.post("api/project/new", json={"name": "Home"}).is_success
    file = client.get("api/files").json()[0]
    assert client.request("DELETE", "api/files", json=file).status_code == 409
    assert client.get("api/files").json()[0]["open"]


@pytest.mark.parametrize("mirror", [False, True])
def test_saved_before_response(client, server, tmp_path, monkeypatch, mirror):
    import sqlite3
    from contextlib import closing

    project = server.runtime.project
    home = tmp_path / "files" / "Example.xknx"
    copies = tmp_path / "working"
    copies.mkdir()
    assert client.post("api/project/new", json={"name": "Example"}).is_success
    assert client.post("api/project/new", json={"name": "Interim"}).is_success
    monkeypatch.setattr(project, "_needs_mirror", lambda path: mirror and path == home)
    monkeypatch.setattr(project, "_mirror_dir", lambda: copies)
    state = client.post(
        "api/project/open", json={"name": home.name, "copy": False}
    ).json()
    assert state["mirrored"] == mirror
    working = project.working_path
    assert (working != home) == mirror
    change = {
        "revision": state["revision"],
        "parent_id": None,
        "type": "Building",
        "name": "Annex",
    }
    assert client.post("api/spaces", json=change).is_success

    def saved(path):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            return bool(
                db.execute("SELECT id FROM spaces WHERE name = 'Annex'").fetchone()
            )

    assert saved(working)
    assert saved(home) != mirror
    assert client.post("api/project/new", json={"name": "Other"}).is_success
    assert saved(home)


def test_delete_does_not_queue(client, server, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    entered = threading.Event()
    release = threading.Event()

    def hold(request):
        entered.set()
        assert release.wait(5)

    monkeypatch.setattr(server.files, "delete", hold)
    file = {"name": "First.xknx", "size": 1, "modified": "now"}
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(client.request, "DELETE", "api/files", json=file)
        try:
            assert entered.wait(5)
            second = pool.submit(client.request, "DELETE", "api/files", json=file)
            assert second.result(timeout=2).status_code == 423
        finally:
            release.set()
        assert first.result().is_success


def test_delete_after_crash(client, tmp_path):
    root = tmp_path / "files"
    target = root / "Crash.xknx"
    assert client.post("api/project/new", json={"name": "Crash"}).is_success
    assert client.post("api/project/new", json={"name": "Other"}).is_success
    # Crash a writer after dirty pages have spilled to the database.
    script = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute("PRAGMA journal_mode=DELETE")
db.execute("PRAGMA cache_size=2")
db.execute("BEGIN IMMEDIATE")
db.execute("UPDATE spaces SET name = 'unfinished'")
db.execute("CREATE TABLE scratch (value BLOB)")
db.execute("INSERT INTO scratch VALUES(zeroblob(1000000))")
os._exit(0)
"""
    subprocess.run([sys.executable, "-c", script, str(target)], check=True)
    journal = Path(f"{target}-journal")
    assert journal.stat().st_size > 512

    def delete():
        entry = next(
            f for f in client.get("api/files").json() if f["name"] == target.name
        )
        return client.request("DELETE", "api/files", json=entry)

    refusal = delete()
    assert refusal.status_code == 409 and journal.exists()
    for name in (target.name, "Other.xknx"):
        assert client.post(
            "api/project/open", json={"name": name, "copy": False}
        ).is_success
        if name == target.name:
            assert client.get("api/tree").json()["spaces"][0]["name"] != "unfinished"
    assert not journal.exists()
    assert delete().is_success and not target.exists()
    assert "another project" in refusal.json()["error"]["text"]


def test_matching_preview_allows_concurrent_reads_and_rejects_stale_results(
    client, monkeypatch
):
    from concurrent.futures import ThreadPoolExecutor

    from editor_concept.model.same import Plan
    from editor_concept.model.tests.model_support import FUNCTION

    body = new_device_request(client)
    added = (
        client.post("api/devices", json=dict(body, count=2)).raise_for_status().json()
    )
    a, b = added["device_ids"]
    endpoint = f"api/devices/{a}/same"
    for _ in range(100):
        if client.get(endpoint).is_success:
            break
        time.sleep(0.05)
    edited = (
        client.post(
            endpoint,
            json=dict(
                revision=added["revision"],
                targets=[a],
                ref_id=FUNCTION,
                value="2",
                confirm_lost_links=False,
            ),
        )
        .raise_for_status()
        .json()
    )
    started, release = threading.Event(), threading.Event()
    perform = Plan.perform

    def held(plan, project):
        started.set()
        assert release.wait(10)
        return perform(plan, project)

    monkeypatch.setattr(Plan, "perform", held)
    with ThreadPoolExecutor() as pool:
        future = pool.submit(
            client.post,
            f"api/devices/{a}/preview",
            json=dict(revision=edited["revision"], targets=[b], refs=[FUNCTION]),
        )
        try:
            assert started.wait(5)
            state = pool.submit(client.get, "api/state").result(timeout=2).json()
            assert state["revision"] == edited["revision"]
            client.post(
                "api/undo", json=dict(revision=state["revision"])
            ).raise_for_status()
        finally:
            release.set()
        assert future.result().status_code == 409


def test_history(client, server, monkeypatch):
    from xknxeditor.app.plugins.project.service_mixins.views import ProjectTrace

    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    tree = client.get("api/tree").json()
    building = tree["spaces"][0]
    monkeypatch.setattr(
        server.model.p,
        "get_project_traces",
        lambda: [ProjectTrace("2020-04-04", "Sam", "secret", encrypted=True)],
    )
    edit = {
        "revision": tree["revision"],
        "kind": "space",
        "id": building["id"],
        "name": "Two words",
    }
    changed = client.post("api/details", json=edit).json()
    data = client.get("api/history?q=words+two").json()
    assert data["ets"] and data["total"] == 1
    step = data["items"][0]
    assert step["targets"][0]["where"].endswith("Two words")
    path = f"api/history/{step['id']}/0?revision={data['revision']}"
    assert client.get(path).json() == {"kind": "space", "id": building["id"]}
    assert client.get("api/history?offset=1").json()["items"] == []
    log = client.get("api/history?ets=1&q=sam")
    assert "secret" not in log.text and log.json()["total"] == 1
    assert client.get("api/tree").json()["revision"] == changed["revision"]
    client.post("api/undo", json={"revision": changed["revision"]}).raise_for_status()
    assert client.get(path).json()["error"]["code"] == "stale"
    assert client.get("api/history").json()["items"][0]["undone"]


def test_history_never_sends_event_data(client, server, monkeypatch):
    from xknxeditor.proj.core.event_store import HistoryEntry

    client.post("api/project/new", json={"name": "Test"}).raise_for_status()
    entry = HistoryEntry(
        1,
        "SetGroupAddressSecurity",
        {
            "group_address_id": 1,
            "security_key": "private-key",
            "password": "private-password",
        },
        False,
    )
    monkeypatch.setattr(
        server.model.p._svc, "history", lambda *_args, **_kwargs: [entry]
    )
    result = client.get("api/history")
    assert result.json()["total"] == 1
    assert "private-" not in result.text
    assert not client.get("api/history?q=private").json()["total"]
