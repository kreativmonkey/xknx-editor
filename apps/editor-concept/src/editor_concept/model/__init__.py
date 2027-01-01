"""Main-thread projection of the editor services for the concept browser."""

from collections import OrderedDict
from collections.abc import Callable, Generator
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from itertools import count
from secrets import token_urlsafe
from time import perf_counter

from editor_concept import contract as c
from editor_concept.errors import ApiError
from xknxeditor.app import __version__
from xknxeditor.app.concurrency import raise_on_refusal
from xknxeditor.app.device import Device
from xknxeditor.app.i18n import get_locale
from xknxeditor.app.plugins.project.device_names import NumberedNameTooLongError
from xknxeditor.app.plugins.project.service_mixins.topology import (
    additional_address_error_text,
)
from xknxeditor.app.plugins.project.service_mixins.views import RemovesLinks
from xknxeditor.app.plugins.project.space_text import space_error_text, space_type_name
from xknxeditor.app.runtime import Runtime
from xknxeditor.app.word_search import has_words, search_text, search_words
from xknxeditor.prod.baggage import Baggages
from xknxeditor.prod.errors import ParseError
from xknxeditor.proj import ProjectWriteError
from xknxeditor.proj.core.medium import MediumError
from xknxeditor.proj.core.project_secrets import ProjectPasswordRequired
from xknxeditor.proj.core.service import (
    AdditionalAddressError,
    IndividualAddressInUseError,
)
from xknxeditor.proj.core.space_rules import SpaceRuleError

from . import adding, building, same
from .common import busy, missing, page_locale, reason, refused, stale, tr
from .details import apply_details, described
from .history import History
from .links import (
    Plan,
    address_candidates,
    build,
    candidates,
    folder_paths,
    object_candidates,
    remove,
)
from .pages import TEXTS, Pages
from .views import Views

_REVISIONS = count(1)


class Model:
    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime
        self.p = runtime.project
        self._views: Views | None = None
        self._stamp: str | None = None
        self._revision = 0
        self._tokens: OrderedDict[str, tuple[int, Plan]] = OrderedDict()
        self._copies: OrderedDict[str, same.Plan] = OrderedDict()
        self._locale = get_locale()

    @property
    def revision(self) -> int:
        # A failed as_one_event invalidates views too. Only committed changes
        # and project switches invalidate a user's revision.
        stamp = self.p.project_revision
        if stamp != self._stamp:
            self._stamp = stamp
            self._revision = next(_REVISIONS)
            if self._views and self._views.generation != self.p.generation:
                self._views = None
        return self._revision

    def _busy(self) -> str | None:
        if self.p.loading:
            return tr("Project busy.", "Projekt belegt.")
        return self.p.programming_conflict(None)

    def _view(self, revision: int | None = None) -> Views:
        if reason := self._busy():
            busy(reason)
        if not self.p.is_open:
            raise ApiError(
                409, "no_project", tr("No open project.", "Kein Projekt geöffnet.")
            )
        if revision is not None and revision != self.revision:
            stale()
        if (
            self._views is None
            or self._views.revision != self.revision
            or self._views.service_revision != self.p.revision
            or self._locale != get_locale()
        ):
            current = Views(self.p, self.revision, self.runtime.connection.master)
            if (
                self._views
                and self._locale == get_locale()
                and self._views.generation == self.p.generation
            ):
                current.retain(self._views)
            self._views = current
            self._locale = get_locale()
        return self._views

    def poll(self) -> bool:
        """Continue requested product loads on the services thread."""
        v = self._views
        if not v or self._busy() or v.revision != self.revision or not v.pending:
            return False
        before = len(v.pending)
        self._load(v, [*v.priority, *(v.pending - v.priority)])
        return before != len(v.pending)

    def _load(self, v: Views, ids: list[int]) -> None:
        deadline = perf_counter() + 0.035
        waiting = 0
        for i, id in enumerate(ids):
            if id in v.points and id not in v.pending:
                continue
            if waiting >= 4 or perf_counter() >= deadline:
                v.pending.update(
                    k for k in ids[i:] if k not in v.points and k not in v.problems
                )
                break
            if not v.prepare(id, parameters=id in v.priority):
                waiting += 1

    def state(self) -> c.State:
        busy = self._busy()
        history = self.p.history() if not busy else []
        return c.State(
            revision=self.revision,
            project=self.p.project_name if not busy else None,
            file=self.p.path.name if self.p.path else None,
            mirrored=self.p.mirroring_active,
            is_copy=False,
            busy=busy,
            undo=next((e.display_text for e in history if not e.reverted), None),
            redo=next((e.display_text for e in reversed(history) if e.reverted), None),
            language=get_locale(),
            home_assistant=any(
                i.name == "home_assistant" for i in self.runtime.integrations
            ),
            version=__version__,
        )

    def tree(self) -> c.Tree:
        return self._view().building.tree

    def space(self, id: int, *, cards: bool = True) -> c.SpaceView:
        v = self._view()
        node = v.building.spaces.get(id)
        if not node:
            missing()
        with page_locale():
            label = space_type_name(node["type"])
        return c.SpaceView(
            type_label=label,
            holds_devices=node["holds_devices"],
            child_types=building.choices(node["type"]),
            id=id,
            name=node["name"],
            type=node["type"],
            revision=v.revision,
            path=v.building.paths[id],
            devices=[
                v.card(n["id"])
                for n in node["children"]
                if cards and n["kind"] == "device"
            ],
            **described(v, "space", id, v.building.descriptions[id]),
        )

    def cards(self, ids: list[int]) -> list[c.DeviceCard]:
        view = self._view()
        return [view.card(id) for id in ids]

    def device(self, id: int) -> c.DeviceView:
        v = self._view()
        card = v.card(id)
        if id in v.pending:
            v.priority.add(id)
        info = v.stored.get(id)
        pages = v.menus.get(id, [])
        return c.DeviceView(
            same_count=len(same.peers(v, id)),
            revision=v.revision,
            card=card,
            space_id=v.building.space_of.get(id),
            path=v.building.locations[id],
            points=v.points.get(id, []),
            pages=pages,
            **described(v, "device", id, info.description if info else ""),
        )

    def history(self, revision: int | None) -> History:
        return self._view(revision).history

    def _pages(self, id: int) -> tuple[Views, Pages]:
        v = self._view()
        if id not in v.building.devices:
            missing()
        if not v.prepare(id, parameters=True):
            refused(
                v.card(id)["problem"]
                or tr("Parameters loading.", "Parameter werden geladen.")
            )
        return v, v.pages[id]

    def _help(self, device: Device) -> tuple[str | None, Baggages | None]:
        """The file with the product's help texts and the archive it is in."""
        facts = device.app.available_facts() if device.app else None
        file = facts.context_help_file if facts else None
        found = self.runtime.api.generic_views.device_baggages(device) if file else None
        return file, found

    def help_text(self, id: int, page: str) -> c.HelpText:
        v = self._view()
        if id not in v.devices:
            missing()
        file, archive = self._help(v.devices[id])
        text = archive.help_text(file, page) if archive else None
        if text is None:
            missing()
        return c.HelpText(text=text)

    def find_parameters(self, id: int, q: str) -> list[c.FoundParameter]:
        """The device's parameters whose label or value has all words, in their order."""
        _, pages = self._pages(id)
        words = search_words(q)
        found: list[c.FoundParameter] = []

        def walk(level: list[c.Page], parents: list[str]) -> None:
            for page in level:
                path = [*parents, page["label"]]
                found.extend(
                    c.FoundParameter(
                        page=page["id"],
                        ref_id=row["ref_id"],
                        label=row["label"],
                        path=path,
                    )
                    for row in pages.rows.get(page["id"], [])
                    if row["kind"] not in (*TEXTS, "ruler")
                    and has_words(words, search_text([row["label"], row["shown"]]))
                )
                walk(page["children"], path)

        if words:
            walk(pages.roots, [])
        return found

    def parameters(self, id: int, page: str | None = None) -> c.ParameterView:
        v, pages = self._pages(id)
        key = page or next((k for k, rows in pages.rows.items() if rows), "")
        if key and key not in pages.rows:
            missing()
        if key and not pages.rows[key]:
            # A channel may only be a folder. Show its first populated descendant.
            key = pages.first_page.get(key, key)
        file, archive = self._help(v.devices[id])

        def known(context: str) -> str:
            has = context and archive and archive.has_help(file, context)
            return context if has else ""

        return c.ParameterView(
            revision=v.revision,
            page=key,
            parameters=[
                {**row, "help": known(row["help"])} if row["help"] else row
                for row in pages.rows.get(key, [])
            ],
            tables=pages.tables.get(key, []),
            help=known(pages.help.get(key, "")),
            device_help="none"
            if not file
            else "available"
            if archive and archive.file(file)
            else "missing",
        )

    def points(
        self,
        side: str | None = None,
        device: int | None = None,
        space: int | None = None,
    ) -> list[c.Point]:
        v = self._view()
        if device is not None and device not in v.building.devices:
            missing()
        if space is not None and space not in v.building.spaces:
            missing()
        allowed: set[int] | None = None
        if space is not None:
            allowed = set()
            pending = [v.building.spaces[space]]
            while pending:
                for child in pending.pop()["children"]:
                    if child["kind"] == "space":
                        pending.append(child)
                    else:
                        allowed.add(child["id"])
        ids = [
            id
            for id in v.devices
            if (device is None or id == device) and (allowed is None or id in allowed)
        ]
        self._load(v, ids)
        # Wait for the complete board so a central address is counted only once.
        points = v.points if v.pending or len(ids) != len(v.devices) else v.board_points
        return [
            pt
            for id in ids
            for pt in points.get(id, [])
            if not side
            or pt["side"] == side
            or (side in ("control", "load") and pt["side"] == "both")
        ]

    def group_addresses(self) -> list[c.ListedAddress]:
        v = self._view()
        return [
            c.ListedAddress(
                **ga,
                unlisted=(extra := v.unlisted(id)),
                uses=v.address_uses(id, extra),
                range_id=folder.id if (folder := v.addresses.ranges.get(id)) else None,
            )
            for id, ga in v.addresses.by_id.items()
        ]

    def group_ranges(self) -> list[c.GroupRange]:
        return [
            c.GroupRange(
                id=path[-1].id,
                address=path[-1].address,
                name=" / ".join(folder.name for folder in path),
                label=path[-1].name,
                parent_id=next((folder.id for folder in path[-2:-1]), None),
                leaf=not path[-1].children,
            )
            for path in folder_paths(self._view().p.get_group_range_tree())
        ]

    def group_address(self, id: int) -> c.GroupAddressView:
        v = self._view()
        ga = v.addresses.by_id.get(id)
        if not ga:
            missing()
        return c.GroupAddressView(
            revision=v.revision,
            address=ga,
            participants=(people := v.participants(id)),
            uses=v.address_uses(id, people),
            range_ids=v.addresses.range_ids.get(id, []),
            **described(v, "group_address", id, v.addresses.raw[id].description),
        )

    def search(self, q: str) -> list[c.Hit]:
        v = self._view()
        if not q.strip():
            return []
        self._load(v, list(v.devices))
        return v.index.search(q)

    def check(self) -> list[c.Finding]:
        self._view()
        return [
            c.Finding(
                severity="info"
                if f.category == "download-pending"
                else f.severity.value,
                pending=f.category == "download-pending",
                text=f.message,
                device_id=f.device_node_id,
                group_address_id=f.ga_id,
            )
            for f in self.runtime.health.findings()
        ]

    def candidates(
        self, chosen: list[int], *, targets: bool = False
    ) -> list[c.Candidate]:
        v = self._view()
        self._load(v, list(v.devices))
        return candidates(v, chosen, targets=targets)

    def object_candidates(self, group_address_id: int) -> list[c.Candidate]:
        v = self._view()
        self._load(v, list(v.devices))
        return object_candidates(v, group_address_id)

    def address_candidates(
        self, objects: list[int], sources: list[int] | None = None
    ) -> list[c.AddressCandidate]:
        v = self._view()
        self._load(v, list(v.devices))
        return address_candidates(v, objects, sources)

    def _remember(self, plan: Plan) -> c.LinkPreview:
        preview = plan.preview
        if not any(
            n["severity"] == "error"
            for notes in [preview["notes"], *(r["notes"] for r in preview["rows"])]
            for n in notes
        ):
            token = token_urlsafe(24)
            preview["token"] = token
            self._tokens[token] = (self.p.generation, deepcopy(plan))
            if len(self._tokens) > 32:
                self._tokens.popitem(last=False)
        return preview

    def preview(self, request: c.LinkRequest) -> c.LinkPreview:
        return self._remember(build(self._view(request["revision"]), request))

    def preview_removal(self, request: c.RemovalRequest) -> c.LinkPreview:
        return self._remember(remove(self._view(request["revision"]), request))

    @contextmanager
    def _edit(self, revision: int) -> Generator[Views]:
        with self.p.reading() as ready, page_locale():
            if not ready:
                busy()
            v = self._view(revision)
            if notice := self.p.read_only_notice:
                refused(notice)
            token = raise_on_refusal.set(True)
            try:
                self.p.require_unchanged()
                yield v
            except RemovesLinks as e:
                names = "\n".join(
                    f"{link.group_object} → {link.group_address}" for link in e.links
                )
                raise ApiError(
                    422,
                    "loses_links",
                    tr(
                        "These links would be removed.",
                        "Diese Verbindungen werden entfernt.",
                    )
                    + "\n"
                    + names,
                ) from e
            except MediumError as e:
                refused(adding.medium_refusal(e))
            except SpaceRuleError as e:
                refused(space_error_text(e))
            except AdditionalAddressError as e:
                refused(additional_address_error_text(e))
            except IndividualAddressInUseError:
                refused(
                    tr(
                        "This individual address is already in use.",
                        "Diese physikalische Adresse ist bereits vergeben.",
                    )
                )
            except NumberedNameTooLongError:
                refused(
                    tr(
                        "The numbered name is too long.",
                        "Der Name ist mit Nummer zu lang.",
                    )
                )
            except ProjectPasswordRequired:
                refused(
                    tr(
                        "The project password is required.",
                        "Das Projektpasswort ist erforderlich.",
                    )
                )
            except ParseError:
                refused(
                    tr(
                        "Could not read the product data.",
                        "Die Produktdaten konnten nicht gelesen werden.",
                    )
                )
            except KeyError:
                missing()
            except (ValueError, ProjectWriteError) as e:
                refused(reason(str(e)))
            finally:
                raise_on_refusal.reset(token)

    def _result(self, step: str | None = None) -> c.EditResult:
        return c.EditResult(
            revision=self.revision, step=step or self.state()["undo"] or "", notes=[]
        )

    def apply(self, token: str) -> c.EditResult:
        stored = self._tokens.pop(token, None)
        if not stored or stored[0] != self.p.generation:
            stale()
        plan = stored[1]
        with self._edit(plan.preview["revision"]) as view:
            plan.apply(self.p)
            changed = {
                id
                for row in plan.preview["rows"]
                for part in row["added"] + row["removed"]
                if (id := part["object_id"]) is not None
            }
            view.link_edit = self.p.revision, changed | plan.senders
        return self._result()

    def create_space(self, edit: c.SpaceCreation) -> c.SpaceCreated:
        with self._edit(edit["revision"]) as v:
            space = building.create_space(v, edit)
        return c.SpaceCreated(**self._result(), space_id=space)

    def remove_addresses(self, ids: list[int], revision: int) -> c.EditResult:
        with self._edit(revision) as v:
            if not ids or not all(i in v.addresses.raw for i in ids):
                missing()
            if len(ids) == 1:
                v.p.remove_group_address(ids[0])
            elif error := v.p.remove_group_addresses(ids):
                refused(error)
        return self._result()

    def remove_range(self, id: int, revision: int) -> c.EditResult:
        with self._edit(revision) as v:
            folder = next(
                (
                    path[-1]
                    for path in folder_paths(v.p.get_group_range_tree())
                    if path[-1].id == id
                ),
                None,
            )
            if folder is None:
                missing()
            if folder.children or folder.group_addresses:
                refused(
                    tr(
                        "Only empty groups can be deleted.",
                        "Nur leere Gruppen können gelöscht werden.",
                    )
                )
            v.p.remove_group_range(id)
        return self._result()

    def remove_space(self, id: int, revision: int) -> c.EditResult:
        with self._edit(revision) as v:
            if id not in v.building.spaces:
                missing()
            v.p.remove_space(id)
        return self._result()

    def remove_device(self, id: int, edit: c.DeviceRemoval) -> c.EditResult:
        with self._edit(edit["revision"]) as v:
            building.remove_device(v, id, edit)
        return self._result()

    def placement(self, request: c.PlacementRequest) -> c.Placement:
        with page_locale():
            return adding.placement(
                self._view(),
                adding.prepare(self.runtime.api.catalog, request),
                request["space_id"],
            )

    def prepare_devices(self, edit: c.NewDevice) -> adding.Prepared:
        self._view(edit["revision"])
        return adding.prepare(self.runtime.api.catalog, edit)

    def add_devices(self, edit: c.NewDevice, item: adding.Prepared) -> c.AddedResult:
        with self._atomic_edit(edit["revision"]) as v:
            ids, notes = adding.add(v, edit, item)
        result = self._result()
        result["notes"] = notes
        return c.AddedResult(**result, device_ids=ids)

    @contextmanager
    def _atomic_edit(self, revision: int) -> Generator[Views]:
        with self._edit(revision) as v:
            try:
                yield v
            except ProjectWriteError:
                raise
            except Exception:
                # Atomic rollback restores the project and history, but its undo
                # advances the service counter. The form can retry this revision.
                self._stamp = self.p.project_revision
                raise

    def copy_device(self, id: int, edit: c.DeviceCopy) -> c.AddedResult:
        with self._atomic_edit(edit["revision"]) as v:
            ids, notes = building.copy_device(v, id, edit)
        result = self._result()
        result["notes"] = notes
        return c.AddedResult(**result, device_ids=ids)

    def details(self, edit: c.Details) -> c.EditResult:
        with self._edit(edit["revision"]) as v:
            apply_details(v, edit)
        return self._result()

    def same_devices(self, id: int) -> c.SameView:
        return same.view(self._view(), id)

    def edit_same(self, id: int, edit: c.SameEdit) -> c.EditResult:
        with self._atomic_edit(edit["revision"]) as v:
            same.edit(v, id, edit)
        return self._result()

    def preview_same(self, id: int, request: c.SameCopy) -> c.SamePreview:
        evaluate = self.capture_same(id, request)
        return self.finish_same(evaluate())

    def capture_same(self, id: int, request: c.SameCopy) -> Callable[[], same.Plan]:
        with self._edit(request["revision"]) as v:
            return same.capture(v, id, request)

    def finish_same(self, plan: same.Plan) -> c.SamePreview:
        self._view(plan.revision)
        token = None
        if (
            plan.expected
            and not any(d["refused"] for d in plan.expected)
            and any(d["changes"] for d in plan.expected)
        ):
            token = token_urlsafe()
            self._copies[token] = plan
            if len(self._copies) > 16:
                self._copies.popitem(last=False)
        return c.SamePreview(token=token, devices=plan.expected)

    def apply_same(self, token: str) -> c.EditResult:
        plan = self._copies.pop(token, None)
        if not plan:
            stale()
        with self._atomic_edit(plan.revision):
            plan.perform(self.p)
        return self._result()

    def edit_parameter(self, id: int, edit: c.ParameterEdit) -> c.EditResult:
        with self._edit(edit["revision"]) as v:
            if id not in v.devices:
                missing()
            if not v.prepare(id, parameters=True):
                refused(tr("Parameters loading.", "Parameter werden geladen."))
            ref, value = edit["ref_id"], edit["value"]
            row = next(
                (
                    r
                    for rows in v.pages[id].rows.values()
                    for r in rows
                    if r["ref_id"] == ref and r["editable"]
                ),
                None,
            )
            if not row or row["value"] == value:
                refused()
            with (
                nullcontext()
                if edit["confirm_lost_links"]
                else self.p.refuse_removed_links()
            ):
                if not self.p.edit_params(v.devices[id], [(ref, value)]):
                    refused()
        return self._result()

    def undo(self, revision: int) -> c.EditResult:
        with self._edit(revision):
            step = self.state()["undo"]
            if not self.p.undo():
                refused()
        return self._result(
            tr("Undone: ", "Rückgängig: ") + step
            if step
            else tr("Undone", "Rückgängig")
        )

    def redo(self, revision: int) -> c.EditResult:
        with self._edit(revision):
            step = self.state()["redo"]
            if not self.p.redo():
                refused()
        return self._result(
            tr("Redone: ", "Wiederholt: ") + step
            if step
            else tr("Redone", "Wiederholt")
        )
