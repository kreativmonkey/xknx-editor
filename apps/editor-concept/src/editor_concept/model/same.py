"""Compare visible parameters and try the exact same edits on a project snapshot."""

from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from threading import Event

from editor_concept import contract as c
from xknxeditor.app.device import Device
from xknxeditor.app.plugins.project.device_diff import diff_devices, snapshot_device
from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.app.siemens_dali2_assignments import mapping_parameter_ref_ids
from xknxeditor.prod.app_id import parse_app_id

from .common import missing, page_locale, refused, tr
from .pages import Pages
from .views import Views


def applications(v: Views) -> dict[int, str]:
    return {i: d.app.id for i, d in v.devices.items() if d.app} | {
        d.node_id: d.application_ref for d in v.p.unloaded_devices if d.application_ref
    }


def peers(v: Views, node: int) -> list[int]:
    programs = applications(v)
    return [i for i, program in programs.items() if program == programs.get(node)]


def other_versions(v: Views, node: int) -> list[str]:
    programs = applications(v)

    def parse(program: str):
        return parse_app_id(program.split("-O", 1)[0])

    current = parse(programs[node])
    if not current:
        return []
    return [
        v.building.devices[i]["name"]
        for i, program in programs.items()
        if program != programs[node]
        and (other := parse(program))
        and current.same_application(other)
        and current.version != other.version
    ]


def problem(p: ProjectService, d: Device) -> str:
    clip = p.copy_device_config(d.node_id)
    if not clip or not d.app or not d.app.loaded:
        return tr("Product data missing.", "Produktdaten fehlen.")
    if (
        clip.addin_data
        or clip.plugin_data.entries
        or clip.plugin_data.provider
        or p.is_carel(d)
        or mapping_parameter_ref_ids(d)
    ):
        return tr(
            "Plug-in data or assignments cannot be transferred. Device excluded.",
            "Plug-in-Daten oder Zuordnungen sind nicht übertragbar. Gerät ausgeschlossen.",
        )
    return ""


def fields(pages: Pages) -> dict[str, tuple[str, c.Parameter]]:
    return {
        r["ref_id"]: (pages.labels.get(page, ""), r)
        for page, rows in pages.rows.items()
        for r in rows
        if r["ref_id"]
        and r["kind"] in ("text", "number", "choice", "check", "unsupported")
    }


def pages_for(v: Views, node: int) -> Pages | None:
    # The regular form caches only four devices. Waiting for all evaluations to
    # be resident together can loop forever when the runtime releases idle ones.
    if node in v.pages:
        return v.pages[node]
    d = v.devices.get(node)
    if not d or node in v.problems:
        return None
    if not d.app or not d.app.loaded:
        if v.prepare(node, parameters=True):
            return v.pages[node]
        if node in v.pending:
            refused(tr("Parameters loading.", "Parameter werden geladen."))
        return None
    try:
        pages = Pages()
        pages.visit(d.get_ui())
        return pages
    except (ValueError, KeyError, IndexError, RuntimeError) as exc:
        v.problems[node] = str(exc)
        return None


def view(v: Views, node: int) -> c.SameView:
    ids = peers(v, node)
    if not ids:
        missing()
    devices: list[c.SameDevice] = []
    rows: dict[str, c.SameRow] = {}
    for index, i in enumerate(ids):
        d = v.devices.get(i)
        pages = pages_for(v, i)
        path = v.building.locations.get(i, [])
        issue = (
            problem(v.p, d)
            if pages and d
            else v.card(i)["problem"]
            or tr("Product data missing.", "Produktdaten fehlen.")
        )
        if not issue and pages and not pages.roots:
            issue = tr("No parameter pages.", "Keine Parameterseiten.")
        devices.append(
            c.SameDevice(
                id=i,
                name=v.building.devices[i]["name"],
                address=v.building.devices[i]["address"] or "",
                room=path[-1] if path else "",
                problem=issue,
            )
        )
        if not pages:
            continue
        for ref, (page, r) in fields(pages).items():
            if ref not in rows:
                rows[ref] = c.SameRow(
                    page=page,
                    field=r,
                    values=[None] * len(ids),
                    shown=[None] * len(ids),
                    editable=[False] * len(ids),
                )
            row = rows[ref]
            row["values"][index] = r["value"]
            row["shown"][index] = r["shown"]
            row["editable"][index] = r["editable"] and not issue
    return c.SameView(
        other_versions=other_versions(v, node),
        revision=v.revision,
        devices=devices,
        rows=list(rows.values()),
    )


def check(v: Views, node: int, targets: list[int]) -> None:
    if (
        not targets
        or len(set(targets)) != len(targets)
        or not set(targets) <= set(peers(v, node))
    ):
        refused()
    for i in targets:
        if i not in v.devices:
            refused(v.card(i)["problem"] or "")
        if issue := problem(v.p, v.devices[i]):
            refused(issue)


def edit(v: Views, node: int, request: c.SameEdit) -> None:
    ids = request["targets"]
    check(v, node, ids)
    ref, value = request["ref_id"], request["value"]
    changed = False
    with (
        v.p.one_undo_step(atomic=True),
        nullcontext() if request["confirm_lost_links"] else v.p.refuse_removed_links(),
    ):
        for i in ids:
            entry = fields_for(v, i).get(ref)
            if not entry or not entry[1]["editable"]:
                refused()
            if entry[1]["value"] != value:
                if not v.p.edit_params(v.devices[i], [(ref, value)]):
                    refused()
                changed = True
        if not changed:
            refused()


def transfer(p: ProjectService, d: Device, edits: list[tuple[str, str]]) -> Device:
    """A controlling parameter can reveal another field or change its choices.
    Retry only while the number of unsatisfied requests decreases."""
    previous = len(edits) + 1
    while True:
        pages = Pages()
        pages.visit(d.get_ui())
        visible = fields(pages)
        remaining = [
            (ref, value)
            for ref, value in edits
            if ref not in visible or visible[ref][1]["value"] != value
        ]
        if not remaining or len(remaining) >= previous:
            return d
        previous = len(remaining)
        available = [
            (ref, value)
            for ref, value in remaining
            if ref in visible and visible[ref][1]["editable"]
        ]
        if not available or not p.edit_params(d, available, skip_invalid=True):
            return d
        updated = p.find_device_by_node_id(d.node_id)
        if not updated:
            refused()
        # The final snapshot checks the value. Only a batch needs a second
        # visibility pass for dependencies between the selected parameters.
        if len(edits) == 1:
            return updated
        d = updated


@dataclass
class Plan:
    revision: int
    edits: dict[int, list[tuple[str, str]]]
    expected: list[c.SameChange]

    def perform(self, p: ProjectService) -> list[c.SameChange]:
        result: list[c.SameChange] = []
        with p.one_undo_step(atomic=True):
            for i, edits in self.edits.items():
                d = p.find_device_by_node_id(i)
                if not d or not d.app:
                    refused()
                prefix = d.app.id + "_"
                before = snapshot_device(d, lambda _: [], str)
                with p.collect_removed_links() as removed:
                    updated = transfer(p, d, edits)
                after = snapshot_device(updated, lambda _: [], str)
                delta = diff_devices(before, after)
                failed = [
                    ref
                    for ref, value in edits
                    if (cell := after.parameters.get(ref.removeprefix(prefix))) is None
                    or cell.value != value
                ]
                result.append(
                    c.SameChange(
                        id=i,
                        changes=[
                            [row.label, row.a, row.b]
                            for row in delta.parameters
                            if row.kind != "same"
                        ],
                        lost=[
                            f"{link.group_object} → {link.group_address}"
                            for link in removed
                        ],
                        refused=failed,
                    )
                )
            if self.expected and result != self.expected:
                refused(
                    tr(
                        "The transfer no longer matches the preview.",
                        "Die Übertragung stimmt nicht mehr mit der Vorschau überein.",
                    )
                )
        return result


def capture(v: Views, node: int, request: c.SameCopy) -> Callable[[], Plan]:
    ids = request["targets"]
    check(v, node, [node, *ids])
    if not ids:
        refused()
    source = fields_for(v, node)
    refs = set(request["refs"])
    if (
        not refs
        or not refs <= source.keys()
        or any(not source[r][1]["editable"] for r in refs)
    ):
        refused()
    edits: dict[int, list[tuple[str, str]]] = {}
    for i in ids:
        target = fields_for(v, i)
        changes = [
            (ref, r["value"])
            for ref, (_, r) in source.items()
            if ref in refs
            and (ref not in target or r["value"] != target[ref][1]["value"])
        ]
        if changes:
            edits[i] = changes
    plan = Plan(v.revision, edits, [])
    if not edits:
        return lambda: plan
    captured = v.p.capture_edit_preview()
    if not captured:
        refused()
    snapshot, busy = captured

    def evaluate() -> Plan:
        # Only the captured snapshot and plain edit values cross threads.
        cancel = Event()
        with page_locale():
            plan.expected, _ = snapshot.settled(cancel).preview_edits(
                cancel, plan.perform, busy
            )
        return plan

    return evaluate


def fields_for(v: Views, node: int) -> dict[str, tuple[str, c.Parameter]]:
    pages = pages_for(v, node)
    if not pages:
        refused()
    return fields(pages)
