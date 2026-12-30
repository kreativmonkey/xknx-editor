"""Local and cached online catalog reads, with one shared background job."""

import io
import logging
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import TypeAdapter
from starlette.requests import Request

from editor_concept import contract as api
from editor_concept.errors import ApiError
from editor_concept.model.common import busy, missing, refused, tr
from xknxeditor.app import running_tasks
from xknxeditor.app.device_info import application_version_text
from xknxeditor.app.languages import product_language
from xknxeditor.app.plugins.catalog.filters import OnlineHits
from xknxeditor.app.plugins.catalog.online_catalog import (
    BLOCKED_EXTERNAL_SOFTWARE,
    BLOCKED_NO_MARKET,
    OnlineCatalogError,
    OnlineCatalogHTTPError,
    OnlineCatalogItem,
    OnlineProductFileError,
)
from xknxeditor.app.plugins.catalog.search_words import (
    having_words,
    product_search_text,
)
from xknxeditor.app.plugins.catalog.service import match_online_product
from xknxeditor.app.runtime import Runtime
from xknxeditor.catalog import ProductSummary
from xknxeditor.prod.errors import ImportCancelled

MAX_PRODUCT = 256 * 1024 * 1024
REFRESH_SECONDS = 300
_LOG = logging.getLogger(__name__)


class Locked(Protocol):
    def __call__[T](self, action: Callable[[], T]) -> T: ...


def product_name(name: str) -> str:
    if Path(name).suffix.lower() != ".knxprod":
        refused(upload_message())
    return name


def upload_message() -> str:
    return tr("Choose a .knxprod file.", "Bitte eine .knxprod-Datei auswählen.")


def validate(data: bytes) -> None:
    # Match the ZIP branch of knxprod_from_source. Other formats may fetch master data.
    try:
        if data.startswith(b"PK"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "knx_master.xml" in archive.namelist():
                    return
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        pass
    refused(
        tr(
            "Choose a .knxprod file containing knx_master.xml. Use the classic interface for other formats.",
            "Bitte eine .knxprod-Datei mit knx_master.xml wählen. Für andere Formate die klassische Oberfläche verwenden.",
        )
    )


def product(p: ProductSummary) -> api.CatalogProduct:
    version = p.application_version
    return api.CatalogProduct(
        product_ref_id=p.product_ref_id,
        hardware2program_ref_id=p.hardware2program_ref_id,
        name=p.name or p.product_ref_id,
        main_name=p.main_name or "",
        order_number=p.order_number or "",
        manufacturer_id=p.manufacturer_id,
        manufacturer=(p.manufacturer_name or p.manufacturer_id).replace("\n", " "),
        version="" if version is None else "V" + application_version_text(version),
        has_application=bool(p.application_id),
    )


class Index:
    def __init__(self, source: list[ProductSummary]) -> None:
        self.source = source
        self.programs: dict[str, list[ProductSummary]] = {}
        unique: dict[tuple[str, str], ProductSummary] = {}
        for p in source:
            self.programs.setdefault(p.hardware2program_ref_id, []).append(p)
            unique.setdefault((p.product_ref_id, p.hardware2program_ref_id), p)
        ordered = sorted(
            unique.values(),
            key=lambda p: (
                (p.manufacturer_name or p.manufacturer_id).replace("\n", " ").lower(),
                (p.name or p.product_ref_id).lower(),
                (p.order_number or "").lower(),
                -(p.application_version or 0),
            ),
        )
        self.rows = [(product_search_text(p), product(p)) for p in ordered]
        names = {row["manufacturer_id"]: row["manufacturer"] for _, row in self.rows}
        self.manufacturers = [api.Choice(value=k, label=v) for k, v in names.items()]

    def online_row(self, item: OnlineCatalogItem, language: str) -> api.OnlineProduct:
        # Longest program prefix ending on an underscore boundary.
        program = item.id
        local = None
        while program:
            if candidates := self.programs.get(program):
                local = match_online_product(candidates, item.id, item.order_number)
                break
            program = program.rpartition("_")[0]
        version = item.application_version
        return api.OnlineProduct(
            id=item.id,
            name=item.name_in(language),
            order_number=item.order_number,
            manufacturer=item.manufacturer_name,
            version="" if version is None else "V" + application_version_text(version),
            application=item.application_program_name,
            blocked=blocked(item),
            local=product(local) if local else None,
        )

    def page(self, query: str, manufacturer: str, limit: int) -> api.CatalogPage:
        hits = having_words(
            (
                (text, row)
                for text, row in self.rows
                if not manufacturer or row["manufacturer_id"] == manufacturer
            ),
            query,
        )
        return api.CatalogPage(
            products=hits[:limit],
            total=len(hits),
            catalog_size=len(self.rows),
            manufacturers=self.manufacturers,
        )


class Catalog:
    def __init__(
        self, runtime: Runtime, locked: Locked, changed: Callable[[], None]
    ) -> None:
        self.runtime = runtime
        self.locked = locked
        self.changed = changed
        self._index: Index | None = None
        self._index_lock = threading.Lock()
        self._search_lock = threading.Lock()
        self._search_index: dict[int, list[OnlineCatalogItem]] | None = None
        self._search_key: tuple[str, bool, tuple[str | None, str | None]] | None = None
        self._hits = OnlineHits([], 0)
        self._lock = threading.Lock()
        self._job: api.CatalogJob | None = None
        self._cancel = threading.Event()
        self._stopping = threading.Event()

    def _local(self) -> Index:
        source = self.runtime.executor.run(
            lambda: self.locked(self.runtime.api.catalog.get_products)
        )
        with self._index_lock:
            if self._index is None or self._index.source is not source:
                self._index = Index(source)
            return self._index

    def _online(self, query: str, hidden: bool, limit: int) -> api.OnlinePage:
        if not query:
            return api.OnlinePage(products=[], total=0, hidden=0)
        catalog = self.runtime.api.catalog
        with self._search_lock:
            index = catalog.online_index()
            key = (query, hidden, catalog.online_filters.key())
            if index is not self._search_index or key != self._search_key:
                self._hits = catalog.search_online_products(
                    query, limit=None, show_hidden=hidden
                )
                self._search_index, self._search_key = index, key
            hits = self._hits
        local = self._local()
        language = product_language()
        return api.OnlinePage(
            products=[local.online_row(item, language) for item in hits.items[:limit]],
            total=hits.total,
            hidden=hits.hidden.market + hits.hidden.language + hits.hidden.both,
        )

    def handle(self, request: Request, data: dict[str, Any]) -> object:
        q = request.query_params
        catalog = self.runtime.api.catalog
        match request.method, request.path_params["path"]:
            case "GET", ("catalog/products" | "catalog/online/products") as path:
                limit = q.get("limit", "200")
                if not limit.isdecimal() or int(limit) <= 0:
                    raise ValueError
                query = q.get("q", "").strip()
                if path == "catalog/online/products":
                    return self._online(query, q.get("hidden") == "1", int(limit))
                return self._local().page(query, q.get("manufacturer", ""), int(limit))
            case "GET", "catalog/online":
                status = catalog.online_index_status()
                return api.OnlineStatus(
                    manufacturers=status.manufacturers,
                    products=status.products,
                    fetched_at=status.fetched_at,
                    remaining=status.remaining,
                )
            case "POST", "catalog/online/refresh":
                return self.start(
                    "index",
                    tr("Product list", "Produktliste"),
                    tr("Loading manufacturers…", "Hersteller werden geladen …"),
                    self._build,
                )
            case "POST", "catalog/online/download":
                item_id = TypeAdapter(str).validate_python(data["id"], strict=True)
                index = catalog.online_index() or {}
                item = next(
                    (i for items in index.values() for i in items if i.id == item_id),
                    None,
                )
                if item is None:
                    refused(tr("Unknown product.", "Unbekanntes Produkt."))
                if not item.downloadable:
                    refused(blocked(item))
                return self.start(
                    "download",
                    item.name_in(product_language()),
                    tr("Downloading…", "Wird heruntergeladen …"),
                    lambda job, _: self._download(job, item),
                )
            case "POST", "catalog/import":
                validate(data["contents"])
                return self.start(
                    "import",
                    data["name"],
                    tr("Reading products…", "Produkte werden gelesen …"),
                    lambda job, cancel: self._import(job, data["contents"], cancel),
                )
            case "GET", "catalog/job":
                with self._lock:
                    return self._job
            case "POST", "catalog/job/cancel":
                wanted = TypeAdapter(int).validate_python(data["id"], strict=True)
                with self._lock:
                    if not self._job or self._job["id"] != wanted:
                        raise ApiError(
                            409, "stale", tr("Job changed.", "Auftrag hat gewechselt.")
                        )
                    if self._job["can_cancel"]:
                        self._cancel.set()
                        self._job = {**self._job, "can_cancel": False}
                    return self._job
            case _:
                missing()

    def stop(self) -> None:
        with self._lock:
            self._stopping.set()
            self._cancel.set()

    def _available(self) -> None:
        if self._stopping.is_set() or (self._job and self._job["state"] == "running"):
            busy()

    def before_upload(self) -> None:
        with self._lock:
            self._available()

    def start(
        self,
        kind: Literal["import", "index", "download"],
        name: str,
        phase: str,
        work: Callable[[api.CatalogJob, threading.Event], None],
    ) -> api.CatalogJob:
        with self._lock:
            self._available()
            cancel = self._cancel = threading.Event()
            job = api.CatalogJob(
                id=self._job["id"] + 1 if self._job else 1,
                kind=kind,
                state="running",
                label=name,
                phase=phase,
                done=0,
                total=100 if kind == "import" else 0,
                can_cancel=kind != "download",
                error="",
                result=None,
            )
            running_tasks.start(
                job["phase"],
                lambda: work(job, cancel),
                name=f"catalog-{kind}",
                cancel=cancel.set if job["can_cancel"] else None,
            )
            self._job = job
            return job

    def _refresh(self) -> bool:
        def refresh() -> None:
            project = self.runtime.project
            if project.is_open:
                project.refresh_catalog_resolution()
            self.changed()

        # A late import cancellation cannot undo a successful store. Only
        # shutdown should interrupt retries while the project is busy.
        deadline = time.monotonic() + REFRESH_SECONDS
        while True:
            try:
                self.runtime.executor.run(lambda: self.locked(refresh), timeout=1)
                return True
            except ApiError as exc:
                if exc.status != 423:
                    raise
            except TimeoutError:
                pass
            if time.monotonic() >= deadline or self._stopping.wait(0.1):
                return False

    def _import(
        self, job: api.CatalogJob, contents: bytes, cancel: threading.Event
    ) -> None:
        def parsed(share: float) -> None:
            with self._lock:
                if self._job:
                    self._job = {**self._job, "done": round(100 * share)}

        catalog = self.runtime.api.catalog
        generation = catalog.generation
        final = job.copy()
        final["can_cancel"] = False
        try:
            try:
                imported = catalog.import_product_source_contents(
                    contents, cancel=cancel, parsed_share=parsed, hold_lock=False
                )
            except Exception:
                if generation != catalog.generation:
                    self._refresh()
                raise
            with self._lock:
                self._job = {
                    **final,
                    "done": 100,
                    "phase": tr("Updating project…", "Projekt wird aktualisiert …"),
                }
            final.update(
                state="done",
                done=100,
                phase=tr("Imported", "Import abgeschlossen"),
                result=api.CatalogResult(
                    products=[product(p) for p in imported.products],
                    new=len(imported.new),
                    failed_manufacturers=0,
                    refreshed=self._refresh(),
                ),
            )
        except ImportCancelled:
            final.update(state="cancelled", phase=tr("Cancelled", "Abgebrochen"))
        except Exception:
            _LOG.exception("Product import failed")
            final.update(
                state="failed",
                phase=tr("Import failed", "Import fehlgeschlagen"),
                error=tr(
                    "Could not import the product file.",
                    "Die Produktdatei konnte nicht importiert werden.",
                ),
            )
        with self._lock:
            self._job = final

    def _build(self, job: api.CatalogJob, cancel: threading.Event) -> None:
        def progress(done: int, total: int) -> None:
            with self._lock:
                if self._job:
                    self._job = {
                        **self._job,
                        "done": done,
                        "total": total,
                        "phase": tr("Loading products…", "Produkte werden geladen …"),
                    }

        catalog = self.runtime.api.catalog
        final = job.copy()
        final["can_cancel"] = False
        try:
            manufacturers = catalog.refresh_online_manufacturers(cancel.is_set)
            if not cancel.is_set():
                progress(0, len(manufacturers))
                status = catalog.build_online_index(progress, cancel.is_set)
                final.update(
                    state="done",
                    phase=tr("List updated", "Liste aktualisiert"),
                    result=api.CatalogResult(
                        products=[],
                        new=0,
                        failed_manufacturers=status.failed,
                        refreshed=True,
                    ),
                )
        except Exception as exc:
            final.update(
                state="failed",
                phase=tr("Update failed", "Aktualisierung fehlgeschlagen"),
                error=online_error(exc),
            )
        with self._lock:
            if self._job:
                final.update(done=self._job["done"], total=self._job["total"])
            if cancel.is_set():
                final.update(
                    state="cancelled",
                    phase=tr("Cancelled", "Abgebrochen"),
                    error="",
                    result=None,
                )
            self._job = final

    def _download(self, job: api.CatalogJob, item: OnlineCatalogItem) -> None:
        catalog = self.runtime.api.catalog
        final = job.copy()
        generation = catalog.generation
        try:
            try:
                added = catalog.download_online_products([item.id])
            except Exception:
                if generation != catalog.generation:
                    self._refresh()
                raise
            refreshed = self._refresh()
            local = catalog.local_product_of(item.id, item.order_number)
            final.update(
                state="done",
                phase=tr("Downloaded", "Heruntergeladen"),
                result=api.CatalogResult(
                    products=[product(local)] if local else [],
                    new=int(local in added),
                    failed_manufacturers=0,
                    refreshed=refreshed,
                ),
            )
        except Exception as exc:
            final.update(
                state="failed",
                phase=tr("Download failed", "Download fehlgeschlagen"),
                error=online_error(exc),
            )
        with self._lock:
            self._job = final


def blocked(item: OnlineCatalogItem) -> str:
    if item.downloadable:
        return ""
    reason = item.download_block_reason
    if reason == BLOCKED_EXTERNAL_SOFTWARE:
        return tr("Requires external software", "Externe Software erforderlich")
    if reason == BLOCKED_NO_MARKET:
        return tr("Not offered in any market", "In keinem Markt angeboten")
    return reason or tr("Unavailable", "Nicht verfügbar")


def online_error(exc: Exception) -> str:
    if isinstance(exc, OnlineCatalogHTTPError):
        if exc.not_offered:
            return tr(
                "No market offers this product.", "Kein Markt bietet dieses Produkt an."
            )
        return tr(
            "The online catalog refused the request.",
            "Der Online-Katalog hat die Anfrage abgelehnt.",
        )
    if isinstance(exc, (OnlineCatalogError, OSError)) and not isinstance(
        exc, OnlineProductFileError
    ):
        return tr(
            "Cannot reach the online catalog.",
            "Der Online-Katalog ist nicht erreichbar.",
        )
    return tr(
        "Cannot read the product file.", "Die Produktdatei kann nicht gelesen werden."
    )
