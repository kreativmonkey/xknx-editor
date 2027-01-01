"""Read-only, revision-local history projection. Product loading is reserved for navigation."""

from __future__ import annotations

from functools import cached_property
from typing import TYPE_CHECKING, Any

from editor_concept import contract as c
from xknxeditor.app.float_format import format_float
from xknxeditor.app.plugins.project.service_mixins.history_targets import Step, Target
from xknxeditor.app.word_search import has_words, search_text, search_words

from .common import missing, tr
from .pages import TEXTS

if TYPE_CHECKING:
    from .views import Views


def shown(field: c.Parameter | None, value: str | None) -> str:
    if value is None:
        return ""
    if not field:
        return value
    if field["kind"] == "check":
        return (
            tr("Enabled", "Aktiviert")
            if value in ("1", "true")
            else tr("Disabled", "Deaktiviert")
        )
    if field["decimal"]:
        value = format_float(value)
    label = next((x["label"] for x in field["choices"] if x["value"] == value), value)
    return (label + " " + field["unit"]).strip()


class History:
    def __init__(self, v: Views) -> None:
        self.v = v
        self.traces = v.p.get_project_traces()

    @cached_property
    def steps(self) -> list[Step]:
        return self.v.p.resolved_history()

    @cached_property
    def fields(self) -> dict[tuple[int, str], c.Parameter]:
        return {
            (device, row["ref_id"]): row
            for device, pages in self.v.pages.items()
            for rows in pages.rows.values()
            for row in rows
            if row["ref_id"]
        }

    def describe(self, t: Target) -> dict[str, Any]:
        v = self.v
        field = None
        where = ""
        if not t.removed:
            if t.kind == "space":
                where = " / ".join(v.building.paths.get(t.id, []))
            elif t.kind == "group_range":
                if folder := v.addresses.folders.get(t.id):
                    where = (folder.address + " " + folder.name).strip()
            elif t.kind == "group_address":
                if ga := v.addresses.by_id.get(t.id):
                    where = (ga["address"] + " " + ga["name"]).strip()
            else:
                device = v.owners.get(t.id) if t.kind == "com_object" else t.id
                if device is not None and (node := v.building.devices.get(device)):
                    where = " ".join(filter(None, [node["address"], node["name"]]))
                    if t.ref_id:
                        field = self.fields.get((device, t.ref_id))
                    if t.kind == "com_object" and (pair := v.objects.get(t.id)):
                        where += " · " + pair[0]["label"] + " · " + pair[1]["name"]
        label = field["label"] if field else t.label or t.ref_id or ""
        before = shown(field, t.before)
        if field and t.before is None and field["default"]:
            before = (field["default"] + " " + field["unit"]).strip()
        return {
            "where": where,
            "label": label,
            "before": before,
            "after": shown(field, t.after),
            "removed": t.removed,
        }

    @staticmethod
    def label(s: Step) -> str:
        if s.removed_space_type and s.targets:
            action = {
                "Room": tr("Remove Room", "Raum entfernen"),
                "DistributionBoard": tr("Remove Cabinet", "Schaltschrank entfernen"),
                "Building": tr("Remove Building", "Gebäude entfernen"),
            }.get(s.removed_space_type, tr("Remove Space", "Bereich entfernen"))
            return " · ".join(filter(None, (action, s.targets[0].label)))
        return s.display_text

    def row(self, s: Step) -> dict[str, Any]:
        return {
            "id": s.id,
            "label": self.label(s),
            "time": s.timestamp.isoformat() if s.timestamp else "",
            "mcp": s.origin == "mcp",
            "undone": s.reverted,
            "targets": [self.describe(t) for t in s.targets],
        }

    @cached_property
    def index(self) -> list[str]:
        return [
            search_text(
                [
                    self.label(s),
                    *(
                        word
                        for t in s.targets
                        for word in self.describe(t).values()
                        if isinstance(word, str)
                    ),
                ]
            )
            for s in self.steps
        ]

    @cached_property
    def log(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = [
            {
                "id": i,
                "time": x.date,
                "label": tr("Encrypted", "Verschlüsselt")
                if x.encrypted
                else x.comment_plain or x.comment,
                "user": x.user_name,
            }
            for i, x in enumerate(self.traces)
        ]
        return sorted(rows, key=lambda r: r["time"], reverse=True)

    def part(self, ets: bool, q: str, offset: int) -> dict[str, Any]:
        words = search_words(q)
        if ets:
            rows = self.log
            if words:
                rows = [
                    r
                    for r in rows
                    if has_words(words, search_text(map(str, r.values())))
                ]
            total = len(rows)
            items = rows[offset : offset + 400]
        else:
            steps = self.steps
            if words:
                steps = [
                    s
                    for s, text in zip(steps, self.index, strict=True)
                    if has_words(words, text)
                ]
            total = len(steps)
            items = [self.row(s) for s in steps[offset : offset + 400]]
        return {
            "items": items,
            "total": total,
            "ets": bool(self.traces),
            "revision": self.v.revision,
        }

    def destination(self, step: int, index: int) -> dict[str, Any]:
        s = next((s for s in self.steps if s.id == step), None)
        if not s or index >= len(s.targets):
            missing()
        t = s.targets[index]
        v = self.v
        if t.fallback_device in v.building.devices:
            return {"kind": "device", "id": t.fallback_device, "hidden": True}
        if not t.removed:
            if t.kind == "space" and t.id in v.building.spaces:
                return {"kind": "space", "id": t.id}
            if t.kind == "group_range" and t.id in v.addresses.folders:
                return {"kind": "groups", "range": t.id, "revealRange": True}
            if t.kind == "group_address" and t.id in v.addresses.by_id:
                return {"kind": "groups", "id": t.id}
            if t.kind in {"device", "parameter", "com_object"}:
                device = v.owners.get(t.id) if t.kind == "com_object" else t.id
                if device is not None and device in v.building.devices:
                    if t.kind == "device":
                        return {"kind": "device", "id": device}
                    if v.prepare(device, parameters=True):
                        if t.kind == "com_object" and (pair := v.objects.get(t.id)):
                            return {
                                "kind": "links",
                                "id": device,
                                "point": pair[0]["id"],
                            }
                        if t.kind == "parameter":
                            for page, rows in v.pages[device].rows.items():
                                if any(
                                    r["ref_id"] == t.ref_id
                                    and r["kind"] not in (*TEXTS, "ruler")
                                    for r in rows
                                ):
                                    return {
                                        "kind": "parameters",
                                        "page": page,
                                        "id": device,
                                        "find": t.ref_id,
                                    }
                    return {"kind": "device", "id": device, "hidden": True}
        return {"removed": True}
