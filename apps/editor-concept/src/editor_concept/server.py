"""ASGI front end. Only the services thread calls the model."""

import logging
import threading
from collections.abc import AsyncGenerator, Callable
from pathlib import Path
from typing import Any, BinaryIO

from editor_gui.web.access import FRAMING, MAX_UPLOAD, WebAccess, login_page
from pydantic import TypeAdapter, ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket

from editor_concept import catalog, events
from editor_concept import contract as api
from editor_concept.errors import ApiError
from editor_concept.files import Files, checked, file_errors, is_trial
from editor_concept.model.common import tr
from xknxeditor.app import interfaces, running_tasks
from xknxeditor.app.i18n import in_locale
from xknxeditor.app.messages import S
from xknxeditor.app.runtime import Runtime
from xknxeditor.home_assistant.host_link import HostLink

_STATIC = Path(__file__).with_name("static")
_HEADERS = {
    **FRAMING,
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'self'; object-src 'none'; base-uri 'none'; form-action 'self'",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}
_LOG = logging.getLogger(__name__)


class TooLarge(MultiPartException):
    pass


class StagedUpload(MultiPartParser):
    """Keep Starlette's validation and threaded writes, directing them to the file folder."""

    def __init__(
        self,
        request: Request,
        target: BinaryIO,
        check_name: Callable[[str], str],
        message: str,
        limit: int,
    ) -> None:
        async def limited() -> AsyncGenerator[bytes]:
            size = 0
            async for part in request.stream():
                size += len(part)
                if size > limit + 65536:
                    raise TooLarge(tr("File too large.", "Datei zu groß."))
                yield part

        super().__init__(request.headers, limited(), max_files=1, max_fields=0)
        self.target = target
        self.check_name = check_name
        self.message = message
        self.complete = False

    def on_headers_finished(self) -> None:
        super().on_headers_finished()
        item = self._current_part.file
        if not item or not item.filename or self._current_part.field_name != "file":
            raise MultiPartException(self.message)
        self.check_name(item.filename)
        # Starlette has only read headers. Its empty in-memory spool never receives data.
        item.file.close()
        item.file = self.target

    def on_end(self) -> None:
        self.complete = True


async def upload(
    request: Request,
    target: BinaryIO,
    check_name: Callable[[str], str],
    message: str,
    limit: int,
) -> str:
    try:
        parser = StagedUpload(request, target, check_name, message, limit)
        form = await parser.parse()
    except TooLarge as exc:
        raise ApiError(413, "refused", exc.message) from exc
    except MultiPartException as exc:
        raise ApiError(422, "refused", message) from exc
    try:
        item = form.get("file")
        if not parser.complete or not isinstance(item, UploadFile) or not item.filename:
            raise ApiError(422, "refused", message)
        if item.size is None or item.size > limit:
            raise ApiError(413, "refused", tr("File too large.", "Datei zu groß."))
        return item.filename
    finally:
        await form.close()


def error(exc: ApiError) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": exc.code, "text": exc.text}},
        status_code=exc.status,
        headers=_HEADERS,
    )


def busy(text: str | None = None) -> ApiError:
    if text is None:
        text = tr(
            "The editor is busy. Try again shortly.",
            "Der Editor ist beschäftigt. Bitte gleich noch einmal versuchen.",
        )
    return ApiError(423, "busy", text)


def classic() -> dict[str, str]:
    interfaces.choose(interfaces.CLASSIC, lambda _: None)
    if interfaces.preference() != interfaces.CLASSIC:
        raise ApiError(
            422,
            "refused",
            tr(
                "Could not save the selected interface.",
                "Die gewählte Oberfläche konnte nicht gespeichert werden.",
            ),
        )
    with in_locale(tr("en", "de")):
        return {"text": S.INTERFACE_NEXT_START}


class Server(WebAccess):
    def __init__(
        self,
        runtime: Runtime,
        files: Path,
        link: HostLink,
        *,
        password: str | None = None,
        local_only: bool = True,
        proxy_ips: frozenset[str] | None = None,
    ) -> None:
        super().__init__(password, local_only, proxy_ips)
        self.theme = {}
        self.host_link = link
        self.runtime = runtime
        self.files = Files(files, runtime.project)
        self._upload = threading.Lock()
        from editor_concept.model import Model

        self.model = Model(runtime)
        self._event = api.Event(kind="changed", revision=self.model.revision)
        self._opening: api.State | None = None
        _ = runtime.api.catalog.online_filters  # Warm both cached properties.
        self.catalog = catalog.Catalog(runtime, self._locked, self._changed)

    def _changed(self) -> None:
        self._event = api.Event(kind="changed", revision=self.model.revision)

    def observe(self) -> bool:
        """Advance product loads and publish complete states after every tick."""
        with self.runtime.project.reading() as ready:
            if self._opening is not None or not ready:
                return False
            loaded = self.model.poll()
            revision = self.model.revision
            if loaded or revision != self._event["revision"]:
                self._event = api.Event(kind="changed", revision=revision)
            return loaded

    async def _events(self, socket: WebSocket) -> None:
        if not self._authorized(socket) or not self._same_origin(socket):
            await socket.close(code=4403)
            return
        await events.serve(socket, lambda: self._event)

    async def _classic_socket(self, socket: WebSocket) -> None:
        # Classic reloads on 4403. A refused handshake only makes it retry.
        if self._host_allowed(socket) and self._same_origin(socket):
            await socket.accept()
        await socket.close(code=4403)

    async def _static(self, request: Request) -> Response:
        if not self._host_allowed(request):
            return PlainTextResponse(tr("Forbidden", "Zugriff verweigert"), 403)
        if (
            request.method == "HEAD"
            and request.path_params.get("name") == "favicon.png"
        ):
            return Response(headers=_HEADERS)
        if not self._authorized(request):
            return login_page(self.theme, error=False)
        name = request.path_params.get("name", "index.html")
        path = _STATIC / name
        if not path.resolve().is_relative_to(_STATIC.resolve()) or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, headers=_HEADERS)

    def app(self) -> Starlette:
        return Starlette(
            routes=[
                Route("/login", self._login, methods=["POST"]),
                WebSocketRoute("/host", self._host_socket),
                WebSocketRoute("/ws", self._classic_socket),
                WebSocketRoute("/api/events", self._events),
                Route(
                    "/api/{path:path}",
                    self._api,
                    methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
                ),
                Route("/", self._static),
                Route("/{name:path}", self._static),
            ]
        )

    def _state(self) -> api.State:
        state = self.model.state()
        state["is_copy"] = is_trial(self.runtime.project.working_path)
        return state

    def _locked[T](self, action: Callable[[], T]) -> T:
        with self.runtime.project.reading() as ready:
            if self._opening is not None or not ready:
                raise busy()
            return action()

    def _begin(self) -> None:
        if reason := self.runtime.project.programming_conflict(None):
            raise busy(reason)
        self._opening = self._state()
        self._progress(0, 0)

    def _progress(self, done: int, total: int, step: api.OpeningStep = "open") -> None:
        text = tr("Opening project…", "Projekt wird geöffnet…") + (
            f" {done}/{total}" if total else ""
        )
        self._event = api.Event(
            kind="busy",
            revision=self._event["revision"],
            text=text,
            step=step,
            done=done,
            total=total,
        )

    def _finish(self) -> None:
        self._opening = None
        self._changed()

    def _switch(self, change: Callable[[], None]) -> api.State:
        run = self.runtime.executor.run
        run(lambda: self._locked(self._begin))
        try:
            with (
                running_tasks.running(tr("Opening project", "Projekt wird geöffnet")),
                self.runtime.project.io_lock,
            ):
                project = self.runtime.project
                previous = project.build_progress
                project.build_progress = lambda done, total, _: self._progress(
                    done, total, "devices"
                )
                try:
                    change()
                finally:
                    project.build_progress = previous
        finally:
            self.runtime.executor.submit(self._finish)
        return run(lambda: self._locked(self._state))

    async def _receive_file(self, request: Request) -> Response:
        if not self._upload.acquire(blocking=False):
            raise busy(
                tr("Another upload is in progress.", "Es läuft bereits ein Upload.")
            )
        try:
            with self.files.staging() as (staged, target):
                name = await upload(
                    request,
                    target,
                    checked,
                    tr("Choose a project file.", "Bitte eine Projektdatei auswählen."),
                    MAX_UPLOAD,
                )

                def publish() -> api.ProjectFile:
                    return self._locked(lambda: self.files.publish(name, staged))

                result = await run_in_threadpool(self.runtime.executor.run, publish)
                return JSONResponse(result, headers=_HEADERS)
        finally:
            self._upload.release()

    async def _product(self, request: Request) -> dict[str, Any]:
        self.catalog.before_upload()
        if not self._upload.acquire(blocking=False):
            raise busy()
        try:
            with self.files.staging() as (staged, target):
                name = await upload(
                    request,
                    target,
                    catalog.product_name,
                    catalog.upload_message(),
                    catalog.MAX_PRODUCT,
                )
                return {
                    "name": name,
                    "contents": await run_in_threadpool(staged.read_bytes),
                }
        finally:
            self._upload.release()

    async def _api(self, request: Request) -> Response:
        try:
            if not self._authorized(request) or not self._same_origin(request):
                raise ApiError(
                    403, "refused", tr("Access denied.", "Zugriff verweigert.")
                )
            path = request.path_params["path"]
            data: dict[str, Any] = {}
            deleting = request.method == "DELETE" and path == "files"
            if request.method == "POST" or deleting:
                media = (
                    request.headers.get("content-type", "")
                    .partition(";")[0]
                    .strip()
                    .lower()
                )
                if not deleting and path == "files" and media == "multipart/form-data":
                    return await self._receive_file(request)
                elif path == "catalog/import" and media == "multipart/form-data":
                    data = await self._product(request)
                elif media == "application/json" and (
                    deleting or path not in ("files", "catalog/import")
                ):
                    data = TypeAdapter(dict[str, Any]).validate_json(
                        await request.body(), strict=True
                    )
                else:
                    raise ApiError(
                        415,
                        "refused",
                        tr(
                            "Expected JSON or a file upload.",
                            "JSON oder ein Dateiupload erwartet.",
                        ),
                    )
            result = await run_in_threadpool(self._handle, request, data)
            return JSONResponse(result, headers=_HEADERS)
        except ApiError as exc:
            return error(exc)
        except TimeoutError:
            return error(busy())
        except (ValidationError, KeyError, ValueError):
            return error(
                ApiError(422, "refused", tr("Invalid request.", "Ungültige Anfrage."))
            )
        except Exception:
            _LOG.exception("Request failed")
            return error(
                ApiError(
                    500,
                    "refused",
                    tr(
                        "The editor could not complete the request.",
                        "Der Editor konnte die Anfrage nicht abschließen.",
                    ),
                )
            )

    def _handle(self, request: Request, data: dict[str, Any]) -> object:
        path: str = request.path_params["path"]
        if path.startswith("catalog/"):
            return self.catalog.handle(request, data)
        if request.method == "POST":
            match path.split("/"):
                case ["devices", node, "preview"] if node.isdecimal():
                    source = int(node)
                    selection = TypeAdapter(api.SameCopy).validate_python(
                        data, strict=True
                    )
                    run = self.runtime.executor.run
                    evaluate = run(
                        lambda: self._locked(
                            lambda: self.model.capture_same(source, selection)
                        )
                    )
                    with running_tasks.running(
                        tr("Comparing devices", "Geräte werden verglichen")
                    ):
                        plan = evaluate()
                    return run(
                        lambda: self._locked(lambda: self.model.finish_same(plan))
                    )
                case _:
                    pass
            if path == "devices":
                edit = TypeAdapter(api.NewDevice).validate_python(data, strict=True)
                run = self.runtime.executor.run
                item = run(
                    lambda: self._locked(lambda: self.model.prepare_devices(edit))
                )
                if item.app is not None:
                    with running_tasks.running(
                        tr("Loading product", "Produkt wird geladen")
                    ):
                        try:
                            item.app.resolved()
                        except Exception as exc:
                            _LOG.exception("Loading application %s failed", item.app.id)
                            raise ApiError(
                                422,
                                "refused",
                                tr(
                                    "The product data could not be read.",
                                    "Die Produktdaten konnten nicht gelesen werden.",
                                ),
                            ) from exc
                return run(
                    lambda: self._locked(lambda: self.model.add_devices(edit, item))
                )
            if path == "project/open":
                opening = TypeAdapter(api.OpenRequest).validate_python(
                    data, strict=True
                )
                return self._switch(lambda: self.files.open(opening, self._progress))
            if path == "project/new":
                name = TypeAdapter(str).validate_python(data["name"], strict=True)
                return self._switch(lambda: self.files.new(name))

        def dispatch() -> object:
            if (
                request.method == "GET"
                and path == "state"
                and self._opening is not None
            ):
                return {**self._opening, "busy": self._event.get("text")}
            return self._locked(lambda: self._route(request, path, data))

        # Take the file lock before joining the services queue. Otherwise a
        # second delete could wait for the first one and run directly after it.
        if request.method == "DELETE" and path == "files":
            if not self._upload.acquire(blocking=False):
                raise busy()
            try:
                return self.runtime.executor.run(dispatch)
            finally:
                self._upload.release()
        return self.runtime.executor.run(dispatch)

    def _route(self, request: Request, path: str, data: dict[str, Any]) -> object:
        m = self.model
        q = request.query_params

        def number(text: str) -> int:
            if not text.isdecimal():
                raise ApiError(
                    422, "refused", tr("Expected an ID.", "Eine ID wurde erwartet.")
                )
            return int(text)

        def optional(key: str) -> int | None:
            return number(q[key]) if q.get(key) else None

        match request.method, path.split("/"):
            case "GET", ["state"]:
                return self._state()
            case "GET", ["files"]:
                with file_errors():
                    return self.files.list_files()
            case "DELETE", ["files"]:
                target = TypeAdapter(api.DeleteFile).validate_python(data, strict=True)
                with file_errors():
                    self.files.delete(target)
                self._event = api.Event(kind="files", revision=m.revision)
                return None
            case "GET", ["tree"]:
                return m.tree()
            case "POST", ["spaces"]:
                return m.create_space(
                    TypeAdapter(api.SpaceCreation).validate_python(data, strict=True)
                )
            case "POST", ["spaces", i, "remove"]:
                return m.remove_space(
                    number(i),
                    TypeAdapter(int).validate_python(data["revision"], strict=True),
                )
            case "POST", ["devices", "placement"]:
                return m.placement(
                    TypeAdapter(api.PlacementRequest).validate_python(data, strict=True)
                )
            case "POST", ["devices", i, "remove"]:
                return m.remove_device(
                    number(i),
                    TypeAdapter(api.DeviceRemoval).validate_python(data, strict=True),
                )
            case "POST", ["devices", i, "copy"]:
                return m.copy_device(
                    number(i),
                    TypeAdapter(api.DeviceCopy).validate_python(data, strict=True),
                )
            case "GET", ["spaces", i]:
                return m.space(number(i), cards=q.get("cards") != "0")
            case "GET", ["cards"]:
                ids = q.get("ids", "").split(",")
                if len(ids) > 32:
                    raise ApiError(
                        422, "refused", tr("Too many devices.", "Zu viele Geräte.")
                    )
                return m.cards([number(i) for i in ids])
            case "GET", ["devices", i]:
                return m.device(number(i))
            case "GET", ["devices", i, "same"]:
                return m.same_devices(number(i))
            case "POST", ["devices", i, "same"]:
                return m.edit_same(
                    number(i),
                    TypeAdapter(api.SameEdit).validate_python(data, strict=True),
                )
            case "POST", ["same", "apply"]:
                return m.apply_same(
                    TypeAdapter(str).validate_python(data.get("token"), strict=True)
                )
            case "GET", ["devices", i, "parameters"]:
                return m.parameters(number(i), q.get("page"))
            case "POST", ["devices", i, "parameters"]:
                return m.edit_parameter(
                    number(i),
                    TypeAdapter(api.ParameterEdit).validate_python(data, strict=True),
                )
            case "GET", ["devices", i, "find"]:
                return m.find_parameters(number(i), q.get("q", ""))
            case "GET", ["devices", i, "help"]:
                return m.help_text(number(i), q.get("page", ""))
            case "GET", ["points"]:
                side = q.get("side")
                if side not in (None, "control", "load", "both", "unknown"):
                    raise ApiError(
                        422, "refused", tr("Invalid side.", "Ungültige Seite.")
                    )
                return m.points(side, optional("device"), optional("space"))
            case "POST", ["group-addresses", "remove"]:
                removal = TypeAdapter(api.AddressRemoval).validate_python(
                    data, strict=True
                )
                return m.remove_addresses(removal["ids"], removal["revision"])
            case "POST", ["group-ranges", i, "remove"]:
                return m.remove_range(
                    number(i),
                    TypeAdapter(int).validate_python(data["revision"], strict=True),
                )
            case "GET", ["group-addresses"]:
                return m.group_addresses()
            case "GET", ["group-addresses", i]:
                return m.group_address(number(i))
            case "GET", ["group-ranges"]:
                return m.group_ranges()
            case "GET", ["history"]:
                return m.history(optional("revision")).part(
                    q.get("ets") == "1", q.get("q", ""), optional("offset") or 0
                )
            case "GET", ["history", step, index]:
                return m.history(number(q.get("revision", ""))).destination(
                    number(step), number(index)
                )
            case "GET", ["search"]:
                return m.search(q.get("q", ""))
            case "POST", ["links", "candidates"]:
                wanted = TypeAdapter(api.CandidateRequest).validate_python(
                    data, strict=True
                )
                if "group_address_id" in wanted:
                    return m.object_candidates(wanted["group_address_id"])
                if "targets" in wanted:
                    return m.candidates(wanted["targets"], targets=True)
                return m.candidates(wanted.get("sources", []))
            case "POST", ["links", "addresses"]:
                return m.address_candidates(
                    TypeAdapter(list[int]).validate_python(
                        data["objects"], strict=True
                    ),
                    TypeAdapter(list[int]).validate_python(data["sources"], strict=True)
                    if "sources" in data
                    else None,
                )
            case "POST", ["links", "preview"]:
                return m.preview(
                    TypeAdapter(api.LinkRequest).validate_python(data, strict=True)
                )
            case "POST", ["links", "preview-removal"]:
                return m.preview_removal(
                    TypeAdapter(api.RemovalRequest).validate_python(data, strict=True)
                )
            case "POST", ["links", "apply"]:
                return m.apply(
                    TypeAdapter(str).validate_python(data["token"], strict=True)
                )
            case "POST", ["details"]:
                return m.details(
                    TypeAdapter(api.Details).validate_python(data, strict=True)
                )
            case "POST", ["undo"]:
                return m.undo(
                    TypeAdapter(int).validate_python(data["revision"], strict=True)
                )
            case "POST", ["redo"]:
                return m.redo(
                    TypeAdapter(int).validate_python(data["revision"], strict=True)
                )
            case "GET", ["check"]:
                return m.check()
            case "POST", ["interface", "classic"]:
                return classic()
            case _:
                raise ApiError(
                    404, "not_found", tr("Unknown request.", "Unbekannte Anfrage.")
                )
