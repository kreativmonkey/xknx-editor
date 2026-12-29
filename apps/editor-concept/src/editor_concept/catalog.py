"""Local catalog reads and the current background import."""

import io
import logging
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from pydantic import TypeAdapter
from starlette.requests import Request

from editor_concept import contract as api
from editor_concept.errors import ApiError
from editor_concept.model.common import busy, missing, refused, tr
from xknxeditor.app import running_tasks
from xknxeditor.app.device_info import application_version_text
from xknxeditor.app.plugins.catalog.search_words import (
    having_words,
    product_search_text,
)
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
        unique: dict[tuple[str, str], ProductSummary] = {}
        for p in source:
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
        self._lock = threading.Lock()
        self._job: api.CatalogJob | None = None
        self._cancel = threading.Event()
        self._stopping = threading.Event()

    def handle(self, request: Request, data: dict[str, Any]) -> object:
        q = request.query_params
        match request.method, request.path_params["path"]:
            case "GET", "catalog/products":
                limit = q.get("limit", "200")
                if not limit.isdecimal() or int(limit) <= 0:
                    raise ValueError
                source = self.runtime.executor.run(
                    lambda: self.locked(self.runtime.api.catalog.get_products)
                )
                with self._index_lock:
                    if self._index is None or self._index.source is not source:
                        self._index = Index(source)
                    index = self._index
                return index.page(q.get("q", ""), q.get("manufacturer", ""), int(limit))
            case "POST", "catalog/import":
                validate(data["contents"])
                return self.start(data["name"], data["contents"])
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

    def start(self, name: str, contents: bytes) -> api.CatalogJob:
        with self._lock:
            self._available()
            cancel = self._cancel = threading.Event()
            job = api.CatalogJob(
                id=self._job["id"] + 1 if self._job else 1,
                kind="import",
                state="running",
                label=name,
                phase=tr("Reading products…", "Produkte werden gelesen …"),
                done=0,
                total=100,
                can_cancel=True,
                error="",
                result=None,
            )
            running_tasks.start(
                job["phase"],
                lambda: self._import(job, contents, cancel),
                name="catalog-import",
                cancel=cancel.set,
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
