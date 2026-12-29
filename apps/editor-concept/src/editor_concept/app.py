"""Start the services on the main thread and serve the browser on its own loop."""

import logging
import os
import signal
import socket
import threading
from functools import partial
from pathlib import Path

import uvicorn
from editor_gui import host, web
from editor_mcp import McpServerPlugin
from editor_mcp.settings import McpSettings, should_autostart

from editor_concept.errors import ApiError
from editor_concept.server import Server
from xknxeditor.app.cache import product_cache_dir
from xknxeditor.app.interfaces import Start
from xknxeditor.app.ports import PortInUseError
from xknxeditor.app.runtime import Runtime, RuntimeHooks, RuntimeOptions, build_runtime
from xknxeditor.app.settings import config_dir, load_settings
from xknxeditor.home_assistant.host_link import HostLink
from xknxeditor.home_assistant.wiring import build_home_assistant, register_tools
from xknxeditor.prod import MasterData, parse_master_xml
from xknxeditor.proj import master_cache_path

_LOG = logging.getLogger(__name__)


def _cached_master() -> MasterData:
    """Use local KNX data without triggering the automatic master download."""
    try:
        data = master_cache_path(config_dir(), "23").read_bytes()
        return parse_master_xml(data, product_cache_dir())
    except FileNotFoundError:
        pass
    except Exception as exc:
        _LOG.warning("Could not read the cached master data: %s", exc)
    return MasterData(None)


def _mcp(runtime: Runtime) -> None:
    options = host.current()
    if not options.mcp_managed and not should_autostart(
        load_settings("mcp"), _LOG.warning
    ):
        return
    config = McpSettings(
        managed_endpoint=(options.mcp_host or "127.0.0.1", options.mcp_port)
        if options.mcp_port is not None
        else None
    )
    if (
        config.host not in ("localhost", "127.0.0.1", "::1")
        and not (config.token or os.environ.get("XKNX_MCP_AUTH_TOKEN", "")).strip()
    ):
        _LOG.warning(
            "MCP server not started: a non-local address requires an authentication token."
        )
        return
    plugin = McpServerPlugin.attach(
        runtime,
        config,
        integration_tools=(register_tools,) if host.home_assistant() else (),
        allow_open_world=False,
    )
    try:
        plugin.start(config.host, int(config.port or "8765"), config.token)
    except PortInUseError as exc:
        _LOG.warning("MCP server not started: %s", exc)


def _startup_project(server: Server, arguments: Start) -> None:
    args = arguments.argv[1:]
    name = next(
        (
            arg
            for arg in args
            if arg and not arg.startswith("-") and arg not in arguments.left_out
        ),
        None,
    )
    if not name:
        return
    password = os.environ.get("XKNX_PROJECT_PASSWORD") or None
    try:
        for arg in args:
            if arg.startswith("--password-file="):
                lines = (
                    Path(arg.partition("=")[2])
                    .read_text(encoding="utf-8-sig")
                    .splitlines()
                )
                password = lines[0] if lines and lines[0] else None
                break
        server.files.open_path(
            Path(name).absolute(), password, False, lambda _done, _total, _step: None
        )
    except (ApiError, OSError, UnicodeError) as exc:
        _LOG.warning("Could not open %s: %s", name, exc)


def start(arguments: Start) -> None:
    for message in arguments.messages:
        _LOG.warning("%s", message)
    options = web.web_options([*arguments.argv, "--web"])
    assert options is not None
    try:
        password = options.password()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    if not options.local and not (password or "").strip():
        raise SystemExit(
            "Serving Concept on a non-local address requires XKNX_WEB_PASSWORD or --web-password-file."
        )
    web.tell_open_proxy(options, password)
    sock = web.server_socket(options)
    if sock is None:
        web.port_in_use(options)
        return
    with sock:
        wake = threading.Event()
        link = HostLink(wake.set)
        integrations = (
            (partial(build_home_assistant, host_link=lambda: link, automatic=False),)
            if host.home_assistant()
            else ()
        )
        config_dir().mkdir(parents=True, exist_ok=True)
        runtime = build_runtime(
            config_dir() / "catalog.xknxcatalog",
            RuntimeHooks(wake=wake.set, wake_for_request=wake.set),
            options=RuntimeOptions(
                connect_unasked=False, integrations=integrations, offline=True
            ),
            master=_cached_master(),
        )
        try:
            runtime.connection_session.skip_startup_connect = True
            runtime.connection_session.block_bus_writes_this_start()
            server = Server(
                runtime,
                Path(options.files) if options.files else config_dir() / "files",
                link,
                password=password,
                local_only=options.local_only(password),
                proxy_ips=frozenset(options.proxy_ips) or None,
            )
            _serve(server, sock, options, wake, arguments)
        finally:
            runtime.close()


def _serve(
    server: Server,
    sock: socket.socket,
    options: web.WebOptions,
    wake: threading.Event,
    arguments: Start,
) -> None:
    config = uvicorn.Config(
        server.app(),
        log_level="warning",
        proxy_headers=False,
        limit_concurrency=128,
        ws="websockets-sansio",
        ssl_certfile=options.certfile,
        ssl_keyfile=options.keyfile,
    )
    http = uvicorn.Server(config)
    thread = threading.Thread(
        target=http.run, kwargs={"sockets": [sock]}, name="concept-web"
    )
    port = sock.getsockname()[1]
    shown = "localhost" if options.local else options.host
    if shown in ("", "0.0.0.0", "::"):
        shown = socket.gethostname()
    scheme = "https" if options.certfile else "http"
    url = f"{scheme}://{shown}:{port}/"

    def stop(*_: object) -> None:
        http.should_exit = True
        server.files.cancel.set()
        server.catalog.stop()
        wake.set()

    previous = {
        sig: signal.signal(sig, stop) for sig in (signal.SIGTERM, signal.SIGINT)
    }
    try:
        _startup_project(server, arguments)
        if http.should_exit:
            return
        _mcp(server.runtime)
        thread.start()
        print(f"XKNX Editor web UI: {url}", flush=True)
        trays = web.start_tray(url, stop) if options.tray else []
        if options.local and options.open_browser:
            threading.Thread(
                target=web.open_when_listening, args=(port, url), daemon=True
            ).start()
        while thread.is_alive():
            wake.clear()
            server.runtime.tick()
            interval = 0.01 if server.observe() else 0.1
            if trays:
                trays[0].pump()
                trays[0].wait(wake, interval)
            else:
                wake.wait(interval)
        if not http.started:
            raise SystemExit("The web server could not start.")
    finally:
        stop()
        if thread.ident is not None:
            thread.join()
        for sig, handler in previous.items():
            signal.signal(sig, handler)
