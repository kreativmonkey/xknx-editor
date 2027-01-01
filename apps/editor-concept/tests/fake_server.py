"""Loopback-only development fixture. No editor imports, storage or bus access."""

from copy import deepcopy
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.datastructures import UploadFile
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

type Data = dict[str, Any]
STATIC = Path(__file__).parents[1] / "src/editor_concept/static"
HOUSE = "Haus Lindenweg.xknx"
LARGE = "Campus.knxproj"
TRIAL = "Werkstatt (Trial).xknx"
# id, address, name with the groups above, group above
RANGES = [
    (3, "1", "Licht", None),
    (1, "1/0", "Licht / Erdgeschoss", 3),
    (2, "2/0", "Technik", None),
]
MARKUP = '<img src=x onerror="alert(1)"> & Test'
PREFIX = "/ingress/demo/"
CSP = "default-src 'self'; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'"


def node(
    i: int, name: str, kind: str, *children: Data, address: str | None = None
) -> Data:
    return dict(
        id=i,
        name=name,
        type=kind,
        kind="device" if kind == "Device" else "space",
        holds_devices=kind in ("Room", "DistributionBoard", "Corridor", "Stairway"),
        children=list(children),
        address=address,
    )


BLANK: Data = dict(
    ref_id="",
    label="",
    own_label="",
    kind="choice",
    value="",
    shown="",
    changed=False,
    default="",
    editable=True,
    choices=[],
    minimum=None,
    maximum=None,
    step=None,
    decimal=False,
    radio=False,
    slider=False,
    unit="",
    indent=0,
    cell=None,
    help="",
)


class Sample:
    def __init__(self) -> None:
        self.files = [HOUSE, LARGE, TRIAL]
        self.last_open: Data = {}
        self.state: Data = dict(
            project=None,
            file=None,
            revision=0,
            is_copy=False,
            busy=None,
            undo=None,
            redo=None,
            language="de",
            home_assistant=True,
            version="2027",
        )
        self.clients: set[WebSocket] = set()
        self.pending: Data = {}
        self.history: list[Data] = []
        self.future: list[Data] = []
        self.data: Data = {}
        self.serial = 0
        self.online_loaded = False
        self.online_local = False
        self.online_resume = False
        self.online_failure = False
        self.catalog_size = 501
        self.job: Data | None = None

    def open(self, name: str, copy: bool, new: bool = False) -> None:
        large = name == LARGE
        self.state.update(
            project=Path(name).stem, file=name, is_copy=copy, undo=None, redo=None
        )
        self.history.clear()
        self.future.clear()
        self.pending.clear()
        self.data = dict(
            spaces=[], unplaced=[], devices={}, groups={}, values={}, texts={}
        )
        if new:
            return
        living = node(3, "Wohnzimmer", "Room")
        kitchen = node(7, "Küche", "Room")
        self.data["spaces"] = [
            node(
                1,
                "Wohnhaus",
                "Building",
                node(2, "Erdgeschoss", "Floor", living, kitchen),
            )
        ]
        names = [
            "Deckenlicht",
            "Stehlampe",
            "Leselicht",
            "Wandleuchte",
            "Küchenlicht",
            "Arbeitsplatte",
            "Esstisch",
            "Vitrine",
        ]
        for g, label in enumerate(names, 1):
            self.data["groups"][g] = dict(
                id=g,
                address=f"1/0/{g}",
                name=label if not large or g != 8 else "",
                dpt="1.001",
                range=["Licht", "Erdgeschoss"],
                links=0,
            )
        self.device(living, 4, "Taster Eingang", "1.1.12", [1, 2, 0, 0])
        self.device(living, 5, "Taster Sofa", "1.1.13", [0, 0, 3, 4])
        self.device(living, 6, "Schaltaktor", "1.1.20", [1, 2, 3, 4], True)
        self.device(kitchen, 8, "Taster Küche", "1.1.14", [5, 6, 7, 8])
        self.device(kitchen, 9, "Küchenaktor", "1.1.21", [5, 6, 7, 8], True)
        if name == TRIAL:
            self.workshop(living)
        if large:
            for i in range(10, 305):
                self.device(
                    living,
                    i,
                    MARKUP if i == 10 else f"Gerät {i}",
                    f"1.{i // 250 + 2}.{i % 250}",
                    [0] * 4,
                    i % 2 == 0,
                )
            self.data["unplaced"].append(living["children"].pop())

    def workshop(self, room: Data) -> None:
        """A small installation with distinct command and feedback paths."""
        for g, label in enumerate(
            ["Klima Betrieb", "Klima Rückmeldung", "Bewegung"], 9
        ):
            self.data["groups"][g] = dict(
                id=g,
                address=f"2/0/{g}",
                name=label,
                dpt="1.001",
                range=["Technik"],
                links=1,
            )

        def obj(
            oid: int,
            label: str,
            send: bool,
            role: str = "command",
            dpt: str = "1.001",
            group: int = 0,
        ) -> Data:
            return dict(
                id=oid,
                number=oid % 100,
                name=label,
                function=label,
                dpt=dpt,
                dpt_name=None,
                dpt_from_text=oid == 1203,
                size="1 bit" if dpt.startswith("1.") else "2 bytes",
                flags="C--T-" if send else "C-W--",
                role=role,
                can_send=send,
                can_receive=not send,
                links=[self.link(group, send)] if group else [],
            )

        def add(i: int, name: str, side: str) -> Data:
            self.device(room, i, name, f"1.2.{i}", [])
            d: Data = self.data["devices"][i]
            d["card"].update(
                product=name, side=side, loaded=True, problem=None, points=0
            )
            return d

        def point(
            d: Data,
            label: str,
            kind: str,
            source: int | None,
            target: int | None,
            *functions: tuple[str, list[Data]],
        ) -> None:
            card = d["card"]
            objects = [o for _, items in functions for o in items]
            d["points"].append(
                dict(
                    id=f"{card['id']}:{len(d['points'])}",
                    device_id=card["id"],
                    device_name=card["name"],
                    device_address=card["address"],
                    product=card["product"],
                    space=room["name"],
                    label=label,
                    kind=kind,
                    side=card["side"],
                    reason="Herstellerangabe",
                    objects=objects,
                    functions=[
                        dict(label=k, objects=[o["id"] for o in items])
                        for k, items in functions
                    ],
                    main_source_id=source,
                    main_target_id=target,
                )
            )
            card["points"] += 1
            card["linked_points"] += int(any(o["links"] for o in objects))

        for i in [10, 11]:
            detector = add(i, f"Melder {i}", "control")
            point(
                detector,
                "Lichtkanal 1",
                "channel",
                i * 100,
                None,
                (
                    "Schalten",
                    [obj(i * 100, "Schalten", True, group=11 if i == 10 else 0)],
                ),
                ("Sperre", [obj(i * 100 + 1, "Sperre", False, "lock", "1.003")]),
                (
                    "Externe Bewegung",
                    [
                        obj(
                            i * 100 + 2,
                            "Externe Bewegung (Slave)",
                            False,
                            group=11 if i == 10 else 0,
                        )
                    ],
                ),
            )
            point(
                detector,
                "Helligkeit",
                "other",
                None,
                None,
                ("Lux", [obj(i * 100 + 3, "Lux", True, "value", "9.004")]),
            )
            point(
                detector,
                "Szenen",
                "other",
                None,
                None,
                ("Szene", [obj(i * 100 + 4, "Szene", False)]),
            )
        climate = add(12, "Klimaanlage", "load")
        point(
            climate,
            "Klimagerät",
            "unit",
            None,
            1200,
            (
                "Ein/Aus",
                [
                    obj(1200, "Control_ On/Off", False, group=9),
                    obj(1201, "Status_ On/Off", True, "status", "1.011", 10),
                ],
            ),
            ("Temperatur", [obj(1202, "Solltemperatur", False, "command", "9.001")]),
            ("Lüfter", [obj(1203, "Lüfter", False, "command", "1.007")]),
            ("Hersteller", [obj(1204, "MFG X", False, "unknown")]),
        )
        keys = add(13, "Bedienfeld", "control")
        point(
            keys,
            "Taste 1",
            "channel",
            1300,
            None,
            (
                "Schalten",
                [
                    obj(1300, "Schalten", True),
                    obj(1301, "Anzeige", False, "status", "1.011"),
                ],
            ),
        )
        point(
            keys,
            "Taste 2",
            "channel",
            1302,
            None,
            ("Auf/Ab", [obj(1302, "Auf/Ab", True, dpt="1.008")]),
        )
        shutter = add(14, "Jalousieaktor", "load")
        point(
            shutter,
            "Kanal A",
            "channel",
            None,
            1401,
            ("Position", [obj(1400, "Position", False, dpt="9.001")]),
            ("Fahren", [obj(1401, "Fahren", False, dpt="1.008")]),
        )
        dali = add(15, "DALI", "load")
        point(
            dali,
            "Zentral Licht",
            "central",
            None,
            None,
            ("Zentral", [obj(1500, "Zentral schalten", False)]),
        )
        point(
            dali,
            "Gruppe 1",
            "channel",
            None,
            1501,
            ("Licht", [obj(1501, "Licht", False)]),
        )
        point(
            dali,
            "Sammelstatus",
            "other",
            None,
            None,
            (
                "Status",
                [
                    dict(
                        obj(1502, "Status", False, "status"),
                        can_receive=False,
                        flags="CR---",
                    )
                ],
            ),
        )
        add(16, "Koppler", "unknown")["pages"] = [
            dict(id="0", label="Optionen", children=[])
        ]
        point(
            add(17, "Modul", "unknown"),
            "In 1",
            "other",
            None,
            None,
            ("A", [obj(1700, "A", True, "unknown"), obj(1701, "B", False, "unknown")]),
        )
        room["children"].insert(1, room["children"].pop(-2))
        # A non-sending address on the source must not produce an extra line.
        self.data["devices"][4]["points"][0]["objects"][0]["links"].append(
            self.link(2, False)
        )

    def device(
        self,
        room: Data,
        i: int,
        name: str,
        address: str,
        groups: list[int],
        load: bool = False,
    ) -> None:
        room["children"].append(node(i, name, "Device", address=address))
        loaded = i % 13 != 0
        unknown = i >= 10 and i % 5 == 0
        side = "unknown" if unknown else "load" if load else "control"
        product = "Schaltaktor 4-fach" if load else "Tastsensor 4-fach"
        if i >= 10:
            product += (
                " mit individueller Konfiguration für jede einzelne Funktionsgruppe" * 5
            )
        card = dict(
            id=i,
            name=name,
            address=address,
            product=product,
            manufacturer="Lindenweg",
            order_number=f"KNX-{i}",
            side=side,
            points=4 if loaded else 0,
            linked_points=sum(bool(g) for g in groups) if loaded else 0,
            loaded=loaded,
            problem=None if loaded else "Produktdaten fehlen",
        )
        points: list[Data] = []
        for j, g in enumerate(groups if loaded else []):
            label = (
                self.data["groups"][g]["name"]
                if load and g
                else f"Wippe {j + 1}"
                if not load
                else f"Kanal {j + 1}"
            )
            oid = i * 10 + j
            obj: Data = dict(
                id=oid,
                number=j + 1,
                name=label,
                function="Schalten",
                dpt="1.001",
                dpt_name="Schalten",
                dpt_from_text=False,
                size="1 bit",
                flags="C-W--" if load else "C--T-",
                role="unknown" if unknown else "command",
                can_send=not load,
                can_receive=load,
                links=[],
            )
            if g:
                obj["links"].append(self.link(g, not load))
            objects = [obj]
            if unknown:
                objects.append(
                    dict(obj, id=oid + 10000, function="Status", number=j + 5, links=[])
                )
            points.append(
                dict(
                    id=f"{i}:{j}",
                    device_id=i,
                    device_name=name,
                    device_address=address,
                    product=product,
                    space=room["name"],
                    label=label,
                    side=side,
                    reason="Herstellerangabe · " + label,
                    objects=objects,
                    kind="channel",
                    functions=[
                        dict(label=o["function"], objects=[o["id"]]) for o in objects
                    ],
                    main_source_id=None if unknown or load else oid,
                    main_target_id=None if unknown or not load else oid,
                )
            )
        self.data["devices"][i] = dict(
            card=card,
            points=points,
            pages=[
                dict(id=str(j), label=p["label"], children=[])
                for j, p in enumerate(points)
            ],
        )

    def described(self, kind: str, i: int) -> Data:
        return dict(
            dict(description="", comment="", comment_formatted=False),
            **self.data["texts"].get(f"{kind}:{i}", {}),
        )

    def spaces(self) -> list[Data]:
        found: list[Data] = []
        pending = list(self.data["spaces"])
        while pending:
            space = pending.pop(0)
            found.append(space)
            pending += [n for n in space["children"] if n["kind"] == "space"]
        return found

    def room_of(self, i: int) -> Data | None:
        return next(
            (s for s in self.spaces() if any(n["id"] == i for n in s["children"])),
            None,
        )

    def details(self, b: Data) -> None:
        kind, i = b["kind"], b["id"]
        if kind == "space":
            spaces = self.spaces()
            space = next(s for s in spaces if s["id"] == i)
            if "space_type" in b:
                space["type"] = b["space_type"]
                space["holds_devices"] = node(i, "", space["type"])["holds_devices"]
            if "parent_id" in b:
                next(s for s in spaces if space in s["children"])["children"].remove(
                    space
                )
                next(s for s in spaces if s["id"] == b["parent_id"])["children"].append(
                    space
                )
        if "space_id" in b:
            old = self.room_of(i)
            before = old["children"] if old else self.data["unplaced"]
            moved = next(n for n in before if n["id"] == i)
            before.remove(moved)
            new = next((s for s in self.spaces() if s["id"] == b["space_id"]), None)
            (new["children"] if new else self.data["unplaced"]).append(moved)
            for p in self.data["devices"][i]["points"]:
                p["space"] = new["name"] if new else ""
        texts = self.data["texts"].setdefault(f"{kind}:{i}", {})
        texts.update({k: b[k] for k in ("description", "comment") if k in b})
        if "comment" in b:
            texts["comment_formatted"] = False
        if "name" not in b:
            return
        if kind == "device":
            self.data["devices"][i]["card"]["name"] = b["name"]
            for p in self.data["devices"][i]["points"]:
                p["device_name"] = b["name"]
        if kind == "group_address":
            self.data["groups"][i]["name"] = b["name"]
            return
        children = [n for s in self.spaces() for n in s["children"]]
        for n in self.data["spaces"] + self.data["unplaced"] + children:
            if n["id"] == i:
                n["name"] = b["name"]

    def link(self, g: int, sending: bool) -> Data:
        group = self.data["groups"][g]
        return dict(
            group_address_id=g,
            address=group["address"],
            name=group["name"],
            sending=sending,
        )

    def objects(self) -> dict[int, tuple[Data, Data]]:
        return {
            o["id"]: (p, o)
            for d in self.data["devices"].values()
            for p in d["points"]
            for o in p["objects"]
        }

    def participants(self) -> dict[int, Data]:
        return {
            i: dict(
                object_id=i,
                device_id=p["device_id"],
                device=p["device_name"],
                space=p["space"],
                label=o["name"],
                role=o["role"],
                sends=o["can_send"],
                receives=o["can_receive"],
            )
            for i, (p, o) in self.objects().items()
        }

    def members(self, g: int) -> list[int]:
        return [
            i
            for i, (_, o) in self.objects().items()
            if any(link["group_address_id"] == g for link in o["links"])
        ]

    def preview(self, b: Data) -> Data:
        people = self.participants()
        objects = self.objects()
        groups = self.data["groups"]
        rows: list[Data] = []
        extra: list[int] = []
        choices: list[Data] = []
        specs: list[tuple[int | None, list[int], list[int], Data]]
        if "links" in b:
            specs = [
                (x["group_address_id"], [], [x["object_id"]], {}) for x in b["links"]
            ]
        else:
            left, right = b["sources"], b["targets"]
            pairs = b["mode"] == "pairs"
            if pairs:
                extra = left[len(right) :] + right[len(left) :]
            specs = []
            for j, a in enumerate(b["addresses"]):
                ids = [left[j], right[j]] if pairs else left + right
                g = a.get("group_address_id")
                fresh = "range_id" in a or a.get("fresh")
                if a["kind"] == "suggest" and left and right and not fresh:
                    links = objects[ids[-1]][1]["links"]
                    if links:
                        g = links[0]["group_address_id"]
                    own = {
                        link["group_address_id"]
                        for i in right
                        for link in objects[i][1]["links"]
                    }
                    if not pairs and len(right) > 1 and len(own) > 1:
                        choices.append(
                            dict(
                                request=j,
                                reason="Die Ziele haben schon verschiedene Adressen.",
                                group_address_ids=sorted(own),
                                new=dict(
                                    address=f"1/0/{len(groups) + j + 1}",
                                    name="Licht",
                                    reason="Nächste freie Adresse.",
                                ),
                            )
                        )
                        specs += [(x, [], [], a) for x in sorted(own)]
                        continue
                specs.append((g, ids, [], a))
        for j, (g, add, remove, a) in enumerate(specs):
            group = groups.get(
                g,
                dict(
                    address=a.get("address", f"1/0/{len(groups) + j + 1}"),
                    name=a.get("name", "Licht"),
                ),
            )
            problem = ""
            if not g and a.get("range_id") in self.data.get("full", []):
                problem = "Dieser Gruppenbereich ist voll."
                group["address"] = ""
            elif not g and int(group["address"].split("/")[0]) > 31:
                problem = f"„{group['address']}“ ist keine Gruppenadresse."
            ids = self.members(g) if g else []
            rows.append(
                dict(
                    group_address_id=g,
                    reason="Weil es passt." if g else "Nächste freie Adresse.",
                    request=None if "links" in b else j,
                    # A typed one is in a main group, but in none of its middle groups.
                    range_id=None
                    if g
                    else a.get("range_id", 3 if a["kind"] == "new" else 1),
                    address=group["address"],
                    name=group["name"],
                    dpt="1.001",
                    added=[people[i] for i in add if i not in ids],
                    removed=[people[i] for i in remove],
                    others=[people[i] for i in ids if i not in remove],
                    notes=[dict(severity="error", text=problem)] if problem else [],
                )
            )
        token = None
        if not choices and not any(r["notes"] for r in rows):
            self.serial += 1
            token = str(self.serial)
            self.pending[token] = rows
        return dict(
            revision=self.state["revision"],
            rows=rows,
            token=token,
            choices=choices,
            unpaired=extra,
            notes=[dict(severity="error", text=x["reason"]) for x in choices],
        )

    def apply(self, rows: list[Data]) -> None:
        objects = self.objects()
        groups = self.data["groups"]
        for change in rows:
            g = change["group_address_id"]
            if g is None:
                g = max(groups, default=0) + 1
                groups[g] = dict(
                    id=g,
                    address=change["address"],
                    name=change["name"],
                    range=[],
                    dpt="1.001",
                    links=0,
                )
            for x in change["added"]:
                objects[x["object_id"]][1]["links"].append(self.link(g, x["sends"]))
            for x in change["removed"]:
                o = objects[x["object_id"]][1]
                o["links"] = [
                    link for link in o["links"] if link["group_address_id"] != g
                ]

    def reply(self, path: str, b: Data, q: dict[str, str]) -> Any:
        rev = self.state["revision"]
        if path == "state":
            return self.state
        if path == "files":
            return [
                dict(
                    name=f,
                    modified="2026-12-01",
                    size=123456,
                    open=f == self.state["file"],
                    trial=f == TRIAL,
                )
                for f in self.files
            ]
        if path == "interface/classic":
            return dict(text="Ab dem nächsten Start")
        if path.startswith("project/"):
            self.last_open = b
            self.open(
                b["name"],
                b.get("copy", False) or b["name"] == TRIAL,
                path == "project/new",
            )
            self.state["revision"] += 1
            return self.state
        devices: dict[int, Data] = self.data["devices"]
        groups: dict[int, Data] = self.data["groups"]
        spaces: list[Data] = self.data["spaces"]
        nodes = self.spaces()
        if path == "cards":
            return [devices[int(i)]["card"] for i in q["ids"].split(",")]
        labels = {
            "Building": ("Gebäude", "Building"),
            "BuildingPart": ("Gebäudeteil", "Building Part"),
            "Floor": ("Stockwerk", "Floor"),
            "Room": ("Raum", "Room"),
            "DistributionBoard": ("Schaltschrank", "Cabinet"),
            "Corridor": ("Flur", "Corridor"),
            "Stairway": ("Treppenhaus", "Stairway"),
        }
        lang = int(self.state["language"] == "en")
        building_types = [
            "Floor",
            "Room",
            "BuildingPart",
            "Stairway",
            "Corridor",
        ]

        def choices(kind: str) -> list[Data]:
            children = {
                "Building": building_types,
                "BuildingPart": building_types,
                "Floor": ["Room", "BuildingPart", "Corridor"],
                "DistributionBoard": [],
            }.get(kind, ["DistributionBoard"])
            return [dict(value=k, label=labels[k][lang]) for k in children]

        if path == "tree":
            return dict(
                revision=rev,
                fold_after=5,
                child_types={k: choices(k) for k in labels},
                device_types=["Room", "Corridor", "Stairway", "DistributionBoard"],
                spaces=spaces,
                unplaced=self.data["unplaced"],
            )
        if path == "devices/placement":
            return dict(
                revision=rev,
                product=self.product(int(b["product_ref_id"])),
                automatic=1,
                secure="no_password",
                lines=[
                    dict(
                        segment_id=1,
                        prefix="1.1.",
                        label="1.1 Erdgeschoss",
                        next_number=22,
                        refusal="",
                    ),
                    dict(
                        segment_id=2,
                        prefix="1.2.",
                        label="1.2 Dach",
                        next_number=None,
                        refusal="",
                    ),
                    dict(
                        segment_id=3,
                        prefix="1.3.",
                        label="1.3 Garten",
                        next_number=7,
                        refusal="falsches Medium",
                    ),
                ],
            )
        parts = path.split("/")
        extra: Data = {}
        if (
            len(parts) > 1
            and parts[0] in ("spaces", "devices")
            and parts[-1] not in ("copy", "remove")
        ):
            i = int(parts[1])
            if parts[0] == "spaces":
                space = next(s for s in nodes if s["id"] == i)
                kind = space["type"]
                path = [space["name"]]
                current = space
                while parent := next(
                    (s for s in nodes if current in s["children"]), None
                ):
                    path.insert(0, parent["name"])
                    current = parent
                return dict(
                    id=i,
                    revision=rev,
                    name=space["name"],
                    type=kind,
                    type_label=labels[kind][lang],
                    holds_devices=space["holds_devices"],
                    child_types=choices(kind),
                    path=path,
                    **self.described("space", i),
                    devices=[
                        devices[n["id"]]["card"]
                        for n in space["children"]
                        if q.get("cards") != "0" and n["kind"] == "device"
                    ],
                )
            if len(parts) == 2:
                room = self.room_of(i)
                return dict(
                    devices[i],
                    revision=rev,
                    path=["Erdgeschoss", room["name"]] if room else [],
                    space_id=room and room["id"],
                    **self.described("device", i),
                )
            if parts[2] == "same":
                return dict(self.data["same"], revision=rev)
            if parts[2] == "help":
                return dict(text=self.data["texts"][q["page"]])
            if parts[2] == "find":
                return [
                    dict(page=page, ref_id=x["ref_id"], label=x["label"], path=[page])
                    for page, form in self.data.get("forms", {}).items()
                    for x in form["parameters"]
                    if x["ref_id"] and q["q"].lower() in x["label"].lower()
                ]
            if not b:
                page = q["page"]
                ref = f"{i}:{page}"
                value = self.data["values"].get(ref, "0")
                choices: list[dict[str, str]] = [
                    dict(value=str(j), label=s)
                    for j, s in enumerate(
                        ["Umschalten", "Einschalten", "Ausschalten", "Dimmen", "Szene"]
                    )
                ]
                choices = self.data.get("choices", {}).get(ref, choices)
                parameter = dict(
                    BLANK,
                    ref_id=ref,
                    label="Tastendruck",
                    kind="choice",
                    value=value,
                    shown=next(
                        (c["label"] for c in choices if c["value"] == value), value
                    ),
                    changed=value != "0",
                    default="Umschalten" if value != "0" else "",
                    choices=choices,
                )
                view = dict(
                    revision=rev, page=page, tables=[], help="", device_help="none"
                )
                if form := self.data.get("forms", {}).get(page):
                    return dict(view, **self.form(form))
                fields = [parameter]
                values = self.data["values"]
                if value == "2":
                    fields.append(
                        dict(
                            parameter,
                            ref_id=ref + "X",
                            kind="check",
                            label="Sperre",
                            value=values.get(ref + "X", "0"),
                        )
                    )
                keys = ["A", "C" if values.get(ref + "A") == "1" else "B"]
                if values.get(ref + "X") == "1":
                    keys.insert(1, "D")
                for key in keys:
                    delay = self.data["values"].get(
                        ref + key, "0" if key == "C" else "85"
                    )
                    fields.append(
                        dict(
                            parameter,
                            ref_id=ref + key,
                            label="Sendeverzögerung",
                            kind="number",
                            choices=[],
                            value=delay,
                            shown=delay,
                        )
                    )
                return dict(view, parameters=fields)
        if path == "points":
            pending = [s for s in nodes if str(s["id"]) == q.get("space")]
            allowed: set[int] = set()
            while pending:
                for child in pending.pop()["children"]:
                    if child["kind"] == "device":
                        allowed.add(child["id"])
                    else:
                        pending.append(child)
            return [
                p
                for d in devices.values()
                for p in d["points"]
                if q.get("side", p["side"]) == p["side"]
                and q.get("device", str(p["device_id"])) == str(p["device_id"])
                and ("space" not in q or p["device_id"] in allowed)
            ]
        if path == "group-addresses":
            return [
                dict(
                    g,
                    links=len(self.members(i)),
                    unlisted=self.data.get("unlisted", {}).get(i, []),
                    range_id={"1/0": 1, "2/0": 2}.get(
                        g["address"].rpartition("/")[0], g.get("range_id")
                    ),
                )
                for i, g in groups.items()
            ]
        if path == "group-ranges":
            return [
                dict(
                    id=i,
                    address=address,
                    name=name,
                    label=name.rsplit(" / ", 1)[-1],
                    parent_id=parent,
                    leaf=i != 3,
                )
                for i, address, name, parent in self.data.get("ranges", RANGES)
            ]
        if parts[0] == "group-addresses" and parts[1] != "remove":
            i = int(parts[1])
            people = self.participants()
            members = self.members(i)
            return dict(
                revision=rev,
                address=dict(groups[i], links=len(members)),
                range_ids=[3, 1] if groups[i]["address"].startswith("1/0/") else [2],
                uses=groups[i].get("uses", []),
                participants=[people[x] for x in members],
                **self.described("group_address", i),
            )
        if path == "check":
            return [
                dict(
                    severity="info",
                    text=f"{d['card']['name']} · {p['label']} frei",
                    device_id=i,
                    group_address_id=None,
                )
                for i, d in devices.items()
                for p in d["points"]
                if not p["objects"][0]["links"]
            ]
        if path == "search":
            hits: list[Data] = []
            for kind, items in [
                ("space", nodes),
                ("device", [d["card"] for d in devices.values()]),
                ("group_address", list(groups.values())),
            ]:
                for n in items:
                    text = n["name"] + " " + (n.get("address") or "")
                    if q["q"].lower() in text.lower():
                        hits.append(
                            dict(
                                kind=kind,
                                id=str(n["id"]),
                                title=n["name"],
                                context=n.get("address") or "",
                                exact=q["q"] == n.get("address"),
                            )
                        )
            for d in devices.values():
                for point in d["points"]:
                    for kind, label in [
                        ("point", point["label"]),
                        ("parameter", "Tastendruck"),
                    ]:
                        if q["q"].lower() in label.lower():
                            hits.append(
                                dict(
                                    kind=kind,
                                    id=point["id"],
                                    title=label,
                                    context=point["device_name"],
                                    exact=False,
                                )
                            )
            return sorted(hits, key=lambda x: not x["exact"])
        if path == "links/addresses":
            objects = self.objects()
            own = [objects[i][1] for i in b["objects"]]
            linked = {x["group_address_id"] for o in own for x in o["links"]}
            return [
                dict(group_address_id=i, fit="no", reason="Bereits verbunden.")
                if i in linked
                else dict(group_address_id=i, fit="no", reason="Andere Größe")
                if own[0]["size"] != "1 bit"
                else dict(group_address_id=i, fit="fits", reason="")
                for i in groups
            ]
        if path == "links/candidates" and "group_address_id" in b:
            return [
                dict(object_id=i, fit="no", reason="Bereits verbunden.")
                if any(
                    x["group_address_id"] == b["group_address_id"] for x in o["links"]
                )
                else dict(object_id=i, fit="fits", reason="")
                for i, (_, o) in self.objects().items()
            ]
        if path == "links/candidates":
            objects = self.objects()
            back = "targets" in b
            src = [objects[i][1] for i in b["targets" if back else "sources"]]

            def fit(o: Data) -> str:
                way = "can_send" if back else "can_receive"
                if not o[way] or any(s["size"] != o["size"] for s in src):
                    return "no"
                if o["role"] == "unknown":
                    return "check"
                if any(s["dpt"] != o["dpt"] for s in src):
                    return "possible"
                return "fits"

            reasons = {
                "fits": "",
                "no": "Andere Größe oder Richtung",
                "possible": "Untertyp prüfen",
                "check": "Funktion unklar",
            }
            return [
                dict(object_id=i, fit=fit(o), reason=reasons[fit(o)])
                for i, (_, o) in objects.items()
            ]
        if path.startswith("links/preview"):
            return self.preview(b)
        if path in ("undo", "redo"):
            source, target = (
                (self.history, self.future)
                if path == "undo"
                else (self.future, self.history)
            )
            target.append(self.data)
            self.data = source.pop()
        else:
            self.history.append(deepcopy(self.data))
            self.future.clear()
            if path == "group-addresses/remove":
                for ga in b["ids"]:
                    del groups[ga]
                for _, obj in self.objects().values():
                    obj["links"] = [
                        link
                        for link in obj["links"]
                        if link["group_address_id"] not in b["ids"]
                    ]
            elif path.startswith("group-ranges/"):
                self.data["ranges"] = [
                    row
                    for row in self.data.get("ranges", RANGES)
                    if row[0] != int(parts[1])
                ]
            elif path == "devices":
                room = next(
                    (s for s in nodes if s["id"] == b["space_id"]),
                    {"name": "", "children": self.data["unplaced"]},
                )
                first = max(devices, default=0) + 1
                ids = list(range(first, first + b["count"]))
                for index, new in enumerate(ids):
                    name = b["name"] or "Taster"
                    if len(ids) > 1:
                        name += f" {index + 1}"
                    self.device(
                        room,
                        new,
                        name,
                        "1.1." + str(b.get("number", 22) + index),
                        [0, 0],
                    )
                extra["device_ids"] = ids
            elif path == "spaces":
                parent = next((s for s in nodes if s["id"] == b["parent_id"]), None)
                children = parent["children"] if parent else spaces
                new = len(nodes) + 100
                children.append(node(new, b["name"], b["type"]))
                extra["space_id"] = new
            elif parts[0] == "spaces" and path.endswith("/remove"):
                removed = next(s for s in nodes if s["id"] == int(parts[1]))
                siblings = next(
                    (s["children"] for s in nodes if removed in s["children"]), spaces
                )
                siblings.remove(removed)
                pending = [removed]
                while pending:
                    for child in pending.pop()["children"]:
                        if child["kind"] == "device":
                            self.data["unplaced"].append(child)
                        else:
                            pending.append(child)
            elif path.endswith(("/copy", "/remove")):
                i = int(parts[1])
                room = self.room_of(i) or {
                    "children": self.data["unplaced"],
                    "name": "",
                }
                if path.endswith("/remove"):
                    del devices[i]
                    room["children"] = [n for n in room["children"] if n["id"] != i]
                else:
                    ids = list(range(101, 101 + b["count"]))
                    for new in ids:
                        self.device(
                            room, new, "Kopie " + str(new), "1.1." + str(new), [0, 0]
                        )
                    extra["device_ids"] = ids
            elif path == "links/apply":
                self.apply(self.pending[b["token"]])
            elif path == "details":
                self.details(b)
            elif path.endswith("/parameters"):
                self.data["values"][b["ref_id"]] = b["value"]
        self.pending.clear()
        self.state.update(
            revision=rev + 1,
            undo="Bearbeiten" if self.history else None,
            redo="Bearbeiten" if self.future else None,
        )
        for d in self.data["devices"].values():
            d["card"]["linked_points"] = sum(
                any(o["links"] for o in p["objects"]) for p in d["points"]
            )
        return dict(revision=rev + 1, step="Gespeichert", notes=[], **extra)

    def form(self, form: Data) -> Data:
        """A page a test describes: rows with current values; "needs" hides a dependent one."""
        values = self.data["values"]
        rows: list[Data] = []
        for x in form["parameters"]:
            row = dict(BLANK, **x)
            ref, needed = row.pop("needs", (None, None))
            if ref and values.get(ref) != needed:
                continue
            start = row["value"]
            value = row["value"] = values.get(row["ref_id"], start)
            shown = {c["value"]: c["label"] for c in row["choices"]}
            row.update(
                shown=shown.get(value, value),
                changed=value != start,
                default=shown.get(start, start) if value != start else "",
            )
            rows.append(row)
        return dict(form, parameters=rows)

    @staticmethod
    def product(i: int) -> Data:
        return dict(
            product_ref_id=str(i),
            hardware2program_ref_id="hp",
            name=MARKUP if i == 0 else f"Taster {i}",
            main_name="",
            order_number=f"AB-{i}",
            manufacturer_id=str(i % 2),
            manufacturer=("Nord", "Süd")[i % 2],
            version="V2.1",
            has_application=True,
        )

    async def catalog(self, request: Request, path: str) -> Response:
        if path == "catalog/products":
            q = request.query_params
            hits = [
                p
                for i in range(self.catalog_size)
                if (p := self.product(i))
                and (
                    not q.get("manufacturer")
                    or p["manufacturer_id"] == q["manufacturer"]
                )
                and all(
                    word in p["name"].lower() for word in q.get("q", "").lower().split()
                )
            ]
            return JSONResponse(
                dict(
                    products=hits[: int(q["limit"])],
                    total=len(hits),
                    catalog_size=self.catalog_size,
                    manufacturers=[
                        dict(value="0", label="Nord"),
                        dict(value="1", label="Süd"),
                    ],
                )
            )
        if path == "catalog/online":
            return JSONResponse(
                dict(
                    products=3 if self.online_loaded else 0,
                    manufacturers=1,
                    remaining=int(self.online_resume),
                    fetched_at="2026-09-10T12:00:00Z" if self.online_loaded else None,
                )
            )
        if path == "catalog/online/products":
            q = request.query_params
            hits = [
                dict(
                    id=str(i),
                    name=f"Schalter {i}",
                    manufacturer="Nord",
                    version="V2.1",
                    order_number=f"AB-{i}",
                    application="Schalten",
                    blocked="Externe Software erforderlich" if i == 2 else "",
                    local=self.product(i) if self.online_local and i == 1 else None,
                )
                for i in range(1, 4)
                if q.get("q") and q["q"].lower() in f"schalter {i}"
            ]
            hidden = int(len(hits) == 3 and q["hidden"] != "1")
            return JSONResponse(
                dict(
                    products=hits[: len(hits) - hidden],
                    total=len(hits) - hidden,
                    hidden=hidden,
                )
            )
        if path in ("catalog/online/refresh", "catalog/online/download"):
            index = path.endswith("refresh")
            if not index:
                assert (await request.json())["id"] == "1"
            self.serial += 1
            self.job = dict(
                id=self.serial,
                kind="index" if index else "download",
                label="Produktliste" if index else "Schalter 1",
                phase="Laden",
                state="running",
                done=0,
                total=10,
                can_cancel=index,
                error="",
                result=None,
            )
            return JSONResponse(self.job)
        if self.job and self.job["kind"] != "import":
            job = self.job
            if job["state"] == "running":
                if path == "catalog/job/cancel":
                    job.update(can_cancel=False)
                elif job["kind"] == "index" and not job["can_cancel"]:
                    self.online_resume = True
                    job.update(state="cancelled", phase="Abgebrochen")
                elif self.online_failure:
                    job.update(
                        state="failed",
                        phase="Fehler",
                        error="Dienst nicht erreichbar",
                        can_cancel=False,
                    )
                elif (
                    job["kind"] == "index"
                    and self.online_loaded
                    and not self.online_resume
                ):
                    job.update(done=4)
                else:
                    index = job["kind"] == "index"
                    self.online_loaded = True
                    self.online_resume = False
                    self.online_local |= not index
                    job.update(
                        state="done",
                        phase="Fertig",
                        can_cancel=False,
                        result=dict(
                            products=[] if index else [self.product(1)],
                            new=int(not index),
                            failed_manufacturers=0,
                            refreshed=True,
                        ),
                    )
            if path != "catalog/import":
                return JSONResponse(job)
        if path == "catalog/import":
            async with request.form() as form:
                file = form["file"]
                assert isinstance(file, UploadFile)
                self.serial += 1
                self.job = dict(
                    id=self.serial,
                    kind="import",
                    label=file.filename,
                    phase="Lesen",
                    state="running",
                    done=0,
                    total=100,
                    can_cancel=True,
                    error="",
                    result=None,
                )
        elif self.job and self.job["state"] == "running":
            if path == "catalog/job/cancel":
                assert (await request.json())["id"] == self.job["id"]
                self.job.update(
                    state="cancelled", phase="Abgebrochen", can_cancel=False
                )
            else:
                self.job["done"] += 5 if self.job["label"] == "slow.knxprod" else 50
                if self.job["done"] >= 100:
                    if self.job["label"] == "bad.knxprod":
                        self.job.update(
                            state="failed",
                            phase="Fehler",
                            error="Datei beschädigt",
                            can_cancel=False,
                        )
                    else:
                        self.catalog_size += 2
                        self.job.update(
                            state="done",
                            phase="Fertig",
                            can_cancel=False,
                            result=dict(
                                products=[self.product(i) for i in range(3)],
                                new=2,
                                failed_manufacturers=0,
                                refreshed=True,
                            ),
                        )
        return JSONResponse(self.job)

    async def api(self, request: Request) -> Response:
        path = request.path_params["path"]
        if path.startswith("catalog/"):
            return await self.catalog(request, path)
        body: Data = {}
        rev = self.state["revision"]
        if request.method == "POST":
            if path == "files":
                async with request.form() as form:
                    file = form["file"]
                    assert isinstance(file, UploadFile) and file.filename
                    self.files.append(file.filename)
                    return JSONResponse(self.reply("files", {}, {})[-1])
            body = await request.json()
            if (
                path == "devices/4/parameters"
                and (body["ref_id"] == "4:0" or body["value"] == "99")
                and not body["confirm_lost_links"]
            ):
                return JSONResponse(
                    {
                        "error": {
                            "code": "loses_links",
                            "text": "Deckenlicht 1/0/1\nStehlampe 1/0/2",
                        }
                    },
                    422,
                )
            if path == "details" and not body.get("name", "x").strip():
                return JSONResponse(
                    {"error": {"code": "refused", "text": "Name fehlt"}}, 422
                )
            if body.get("revision", rev) != rev or (
                path == "links/apply" and body["token"] not in self.pending
            ):
                return JSONResponse(
                    {"error": {"code": "stale", "text": "Geändert"}}, 409
                )
            if self.state["busy"]:
                return JSONResponse(
                    {"error": {"code": "busy", "text": self.state["busy"]}}, 423
                )
        if (
            path.startswith("group-addresses/")
            and request.method == "GET"
            and int(path.split("/")[1]) not in self.data["groups"]
        ):
            return JSONResponse(
                {"error": {"code": "not_found", "text": "Gelöscht"}}, 404
            )
        result = self.reply(path, body, dict(request.query_params))
        if self.state["revision"] != rev:
            for ws in list(self.clients):
                await ws.send_json(
                    dict(kind="changed", revision=self.state["revision"])
                )
        return JSONResponse(result)

    async def events(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            self.clients.discard(ws)


async def headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    return response


def app(sample: Sample) -> Starlette:
    application = Starlette(
        routes=[
            WebSocketRoute(PREFIX + "api/events", sample.events),
            Route(PREFIX + "api/{path:path}", sample.api, methods=["GET", "POST"]),
            Mount(PREFIX, app=StaticFiles(directory=STATIC, html=True)),
        ]
    )
    application.add_middleware(BaseHTTPMiddleware, dispatch=headers)
    return application


if __name__ == "__main__":
    uvicorn.run(app(Sample()), host="127.0.0.1", port=8741)
