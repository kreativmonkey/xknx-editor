"""Plan changes against immutable read views. Only Plan.apply writes to services."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from editor_concept import contract as c
from editor_concept.errors import ApiError
from xknxeditor.app.dpt import dpt_from_token
from xknxeditor.app.plugins.health.type_sizes import datapoint_type_size
from xknxeditor.app.plugins.project.messages import S
from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.proj.core.addressing import format_ga, parse_ga
from xknxeditor.proj.core.service import GroupRangeInfo

from .common import missing, refused, tr
from .recognition import plain_status
from .views import Views

ORDER: tuple[c.Fit, ...] = ("fits", "possible", "check", "no")
UNKNOWN_SIZES = {"", "Variable", "LegacyVarData"}


def note(text: str, severity: c.Severity = "warning") -> c.Note:
    return c.Note(text=text, severity=severity)


def tell(
    notes: list[c.Note], about: str, text: str, severity: c.Severity = "warning"
) -> None:
    """Add a note on one object. What is true of several objects stays one note."""
    for issue in notes:
        if issue["text"] == text and issue["severity"] == severity:
            names = issue.setdefault("about", [])
            if about not in names:
                names.append(about)
            return
    notes.append(c.Note(text=text, severity=severity, about=[about]))


def require(v: Views, id: int) -> c.ObjectView:
    if id not in v.objects:
        owner = v.owners.get(id)
        if owner is None:
            missing()
        if not v.prepare(owner):
            refused(tr("Product data not ready.", "Produktdaten noch nicht geladen."))
    if id not in v.objects:
        missing()
    return v.objects[id][1]


def switching_status(a: c.ObjectView, b: c.ObjectView) -> bool:
    return (
        a["role"] == b["role"] == "status"
        and {a["dpt"], b["dpt"]} == {"1.001", "1.011"}
        and plain_status(a["function"])
    )


def command_kind(obj: c.ObjectView) -> str:
    text = " ".join(obj["function"].casefold().split())
    if re.fullmatch(r"(?:.*[:,] )?(?:output|ausgang)(?: \d+)?", text):
        text = obj["name"].casefold().rsplit(": ", 1)[-1]
    text = re.sub(r"\s*/\s*", "/", text)
    if re.search(r"\b(?:setpoint shift|sollwertverschiebung)\b", text):
        return "shift"
    if re.search(r"\bstopp?\b|lamelle|slat", text):
        return "step"
    if re.search(r"\b(?:up/down|auf/ab|hoch/runter|fahren)\b", text):
        return "move"
    return "switch"


def missing_subtype() -> tuple[c.Fit, str]:
    return "check", tr(
        "Exact DPT missing. Check the function.",
        "Genauer DPT fehlt. Funktion prüfen.",
    )


def conflict(a: c.ObjectView, b: c.ObjectView) -> tuple[c.Fit, str]:
    if a["id"] == b["id"] or not a["can_send"] or not b["can_receive"]:
        return "no", tr(
            "Check transmit and write flags.", "Sende- und Schreibflag prüfen."
        )
    if len({a["size"], b["size"]} - UNKNOWN_SIZES) > 1:
        return "no", tr("Different object sizes.", "Unterschiedliche Objektgrößen.")
    x, y = a["dpt"], b["dpt"]
    if a["can_receive"] and (
        a["role"] in {"value", "other", "status", "lock", "service"}
        or a["name"].casefold().startswith("control_")
        or a["function"].casefold() == "control"
    ):
        return "check", tr(
            "Check whether this input sends.", "Prüfen, ob dieser Eingang sendet."
        )
    if not x or not y or "." not in x or "." not in y:
        return missing_subtype()
    if a["dpt_from_text"] or b["dpt_from_text"]:
        return "check", tr(
            "Data type inferred from the manufacturer's description.",
            "Datentyp aus der Beschreibung des Herstellers.",
        )
    if "unknown" in (a["role"], b["role"]):
        return "check", tr("Function unclear.", "Funktion nicht eindeutig.")
    if a["role"] != b["role"]:
        return "check", tr("Different functions.", "Unterschiedliche Funktionen.")
    if x == "18.001" and y == "17.001" and a["role"] == "other":
        return "possible", tr(
            "Saving a scene may not work.",
            "Das Speichern einer Szene funktioniert möglicherweise nicht.",
        )
    if switching_status(a, b):
        return "fits", tr(
            "Switching status (1.001 / 1.011)", "Schaltstatus (1.001 / 1.011)"
        )
    if x == y:
        if (
            x.startswith("1.")
            and a["role"] == "command"
            and command_kind(a) != command_kind(b)
        ):
            return "check", tr(
                "Different commands. Check their functions.",
                "Verschiedene Befehle. Funktionen prüfen.",
            )
        if x == "5.001" and bool(
            re.search("position|slat|lamelle", a["function"], re.I)
        ) != bool(re.search("position|slat|lamelle", b["function"], re.I)):
            return "check", tr(
                "Check dimming versus position.", "Dimmen oder Position prüfen."
            )
        return "fits", ""
    main = x.partition(".")[0]
    if main == y.partition(".")[0] and a["size"] == b["size"] and a["size"]:
        if main in {"7", "9", "12", "13", "14"}:
            return "possible", tr(
                "Different DPT. Check the units.", "Abweichender DPT. Einheiten prüfen."
            )
        return "possible", tr("Different subtypes.", "Unterschiedliche Untertypen.")
    return "check", tr(
        "Different datapoint types.", "Unterschiedliche Datenpunkttypen."
    )


def worst(found: Iterable[tuple[c.Fit, str]]) -> tuple[c.Fit, str]:
    return max(found, key=lambda pair: (ORDER.index(pair[0]), bool(pair[1])))


def candidates(
    v: Views, chosen: list[int], *, targets: bool = False
) -> list[c.Candidate]:
    """What suits all of the chosen sources, or all of the chosen targets."""
    objects = [require(v, id) for id in chosen]
    if not objects:
        refused()
    key = targets, tuple(chosen)
    if v.last_candidates and v.last_candidates[:2] == (key, len(v.objects)):
        return v.last_candidates[2]
    result: list[c.Candidate] = []
    for id, (_, obj) in v.objects.items():
        if id in chosen:
            continue
        fit, reason = worst(
            conflict(obj, x) if targets else conflict(x, obj) for x in objects
        )
        result.append(c.Candidate(object_id=id, fit=fit, reason=reason))
    v.last_candidates = key, len(v.objects), result
    return result


def known_sizes(
    v: Views, dpt: str | None, members: Iterable[tuple[int | None, int | None]]
) -> set[str]:
    """The object sizes on an address, by the device and object ids of its members."""
    sizes: set[str] = set()
    if dpt and (size := datapoint_type_size(dpt_from_token(dpt).major)):
        sizes.add(size)
    for owner, id in members:
        if id is not None and id in v.objects:
            sizes.add(v.objects[id][1]["size"])
        elif owner is not None and owner in v.devices:
            sizes.update(
                o.object_size for o in v.devices[owner].com_objects if o.db_id == id
            )
    return sizes - UNKNOWN_SIZES


def different_dpt(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    return a != b and (("." in a and "." in b) or a.split(".")[0] != b.split(".")[0])


class AddressRating:
    """Prepare the members once when rating every object against one address."""

    def __init__(self, v: Views, ga: int) -> None:
        self.v = v
        self.ga = ga
        row, raw = v.addresses.by_id[ga], v.addresses.raw[ga]
        members = v.addresses.members.get(ga, [])
        self.sizes = known_sizes(
            v, row["dpt"], ((device, i) for device, i, _ in members)
        )
        self.mode = raw.forced_by.mode if raw.forced_by else raw.security_mode
        self.secure = v.p.secure_device_ids()
        self.required = any(v.p.com_object_requires_security(i) for _, i, _ in members)
        self.clear = any(device not in self.secure for device, _, _ in members)
        self.wanted = row["dpt"]
        self.unknown = False
        # Identical channels have the same verdict. Keep every input to conflict().
        unique: dict[tuple[object, ...], tuple[c.ObjectView, bool]] = {}
        for _, i, sends in members:
            if i not in v.objects:
                self.unknown = True
                continue
            o = v.objects[i][1]
            self.wanted = self.wanted or o["dpt"]
            key = (
                sends,
                o["role"],
                o["dpt"],
                o["dpt_from_text"],
                o["size"],
                o["can_send"],
                o["can_receive"],
                o["function"],
                o["name"],
            )
            unique[key] = (o, sends)
        self.linked = list(unique.values())
        if not self.wanted and not members:
            self.unknown = bool(v.users(ga))

    def fit(self, id: int, sending: bool | None = None) -> tuple[c.Fit, str]:
        v, ga = self.v, self.ga
        point, obj = v.objects[id]
        for link in obj["links"]:
            if link["group_address_id"] == ga:
                if not link["sending"] and obj["can_send"] and sending:
                    return "check", tr(
                        "Already linked. Change sending address?",
                        "Bereits verbunden. Sendeadresse ändern?",
                    )
                return "no", tr("Already linked.", "Bereits verbunden.")
        if not obj["can_send"] and not obj["can_receive"]:
            return "no", tr(
                "Check transmit and write flags.", "Sende- und Schreibflag prüfen."
            )
        if len(self.sizes | ({obj["size"]} - UNKNOWN_SIZES)) > 1:
            return "no", tr("Different object sizes.", "Unterschiedliche Objektgrößen.")
        clear = point["device_id"] not in self.secure
        if self.mode == "On" and clear:
            return "no", S.GA_SECURE_LINK_REFUSED
        if (self.required or v.p.com_object_requires_security(id)) and (
            clear or self.clear or self.mode == "Off"
        ):
            return "no", S.GA_SECURE_REQUIRED
        if clear and v.addresses.raw[ga].data_secure:
            return "check", tr(
                "KNX Data Secure may be lost.", "KNX Data Secure kann verloren gehen."
            )
        linked = self.linked
        ways = [
            [conflict(obj, other) for other, _ in linked if other["can_receive"]]
            if obj["can_send"] and sending is not False
            else None,
            [conflict(other, obj) for other, sends in linked if sends]
            if obj["can_receive"] and sending is not True
            else None,
        ]
        found = [worst(way) for way in ways if way]
        fit: tuple[c.Fit, str] = min(
            found, key=lambda pair: ORDER.index(pair[0]), default=("fits", "")
        )
        if fit[0] == "no":
            fit = "check", fit[1]
        wanted = self.wanted
        if self.unknown:
            return "check", tr(
                "Some participants cannot be assessed.",
                "Nicht alle Teilnehmer können geprüft werden.",
            )
        if not wanted and not linked:
            return "possible", tr(
                "No data type and no participants yet.",
                "Noch ohne Datentyp und Teilnehmer.",
            )
        if not found or fit[0] == "fits":
            if not obj["dpt"] or "." not in obj["dpt"]:
                return missing_subtype()
            if not wanted or obj["dpt_from_text"] or obj["role"] == "unknown":
                return "check", tr(
                    "Function or exact DPT unclear.",
                    "Funktion oder genauer DPT unklar.",
                )
            if different_dpt(obj["dpt"], wanted) and not found:
                return "possible", f"DPT {obj['dpt']} ≠ {wanted}"
        return fit


def object_candidates(v: Views, ga: int) -> list[c.Candidate]:
    if ga not in v.addresses.by_id:
        missing()
    rating = AddressRating(v, ga)
    return [
        c.Candidate(object_id=id, fit=fit, reason=reason)
        for id in v.objects
        for fit, reason in [rating.fit(id)]
    ]


def address_candidates(
    v: Views, ids: list[int], sources: list[int] | None = None
) -> list[c.AddressCandidate]:
    if not ids:
        refused()
    objects = {i: require(v, i) for i in ids}
    sending = (
        {i for i, o in objects.items() if o["can_send"] and not o["can_receive"]}
        if sources is None
        else set(sources)
    )
    linked = {
        i: {
            link["group_address_id"]
            for link in o["links"]
            if i not in sending or link["sending"]
        }
        for i, o in objects.items()
    }
    result: list[c.AddressCandidate] = []
    for ga in v.addresses.by_id:
        rating = AddressRating(v, ga)
        joining = [i for i in ids if ga not in linked[i]] or ids
        fit, reason = worst(
            rating.fit(i, i in sending if sources is not None or i in sending else None)
            for i in joining
        )
        result.append(c.AddressCandidate(group_address_id=ga, fit=fit, reason=reason))
    return result


@dataclass
class Plan:
    preview: c.LinkPreview
    senders: set[int]
    move: list[tuple[int, int]]
    unlink: list[int]

    def apply(self, p: ProjectService) -> None:
        if self.unlink:
            if reason := p.remove_links(self.unlink):
                refused(reason)
            return

        def write() -> bool:
            try:
                for row in self.preview["rows"]:
                    ga = row["group_address_id"]
                    if ga is None:
                        ga = p.create_group_address(row["address"], row["name"])
                        if ga is None:
                            refused()
                    for participant in row["added"]:
                        id = participant["object_id"]
                        assert id is not None
                        if (
                            p.link_com_object_to_ga(
                                id,
                                ga,
                                is_sending=id in self.senders,
                                on_refused=refused,
                            )
                            is None
                        ):
                            refused()
                for obj, address in self.move:
                    if not p.set_com_object_sending(obj, address):
                        refused()
            except (ValueError, KeyError) as e:
                refused(str(e))
            return True

        label = tr("Link group objects", "Gruppenobjekte verbinden")
        with p.one_undo_step(label, atomic=True, structural=False):
            if not p.as_one_event(write):
                refused()


class ServiceUse:
    """Finds commands that would start a service function, such as a reference run."""

    def __init__(self) -> None:
        self.found: dict[str, dict[str, None]] = defaultdict(dict)

    def add(self, v: Views, senders: list[int], receivers: list[int]) -> None:
        if not any(
            id in v.objects and v.objects[id][1]["role"] == "command" for id in senders
        ):
            return
        for id in receivers:
            if id in v.objects and id not in senders:
                pt, obj = v.objects[id]
                if obj["role"] == "service":
                    text = obj["function"] or obj["name"]
                    self.found[text][f"{pt['device_name']} · {pt['label']}"] = None

    def notes(self) -> list[c.Note]:
        return [
            note(
                tr(
                    f"“{text}” is a service function such as a reference run, a travel time measurement or a reset, not a normal command. The source would start it every time: ",
                    f"„{text}“ ist eine Servicefunktion wie Referenzfahrt, Fahrzeitmessung oder Rücksetzen, kein normaler Befehl. Die Quelle würde sie jedes Mal auslösen: ",
                )
                + ", ".join(labels)
            )
            for text, labels in self.found.items()
        ]


def empty(v: Views) -> Plan:
    return Plan(
        c.LinkPreview(
            revision=v.revision, token=None, rows=[], choices=[], unpaired=[], notes=[]
        ),
        set(),
        [],
        [],
    )


def existing(v: Views, id: int, reason: str = "") -> c.PreviewRow:
    ga = v.addresses.by_id.get(id)
    if not ga:
        missing()
    row = c.PreviewRow(
        group_address_id=id,
        name=ga["name"],
        address=ga["address"],
        reason=reason,
        request=None,
        range_id=None,
        dpt=ga["dpt"],
        added=[],
        removed=[],
        others=v.participants(id),
        notes=[],
    )
    if v.addresses.raw[id].data_secure:
        row["notes"].append(
            note(
                tr(
                    "KNX Data Secure is active. Check security after changing participants.",
                    "KNX Data Secure ist aktiv. Sicherheit nach Teilnehmerwechsel prüfen.",
                )
            )
        )
    return row


def range_label(path: list[GroupRangeInfo]) -> str:
    return f"{path[-1].address} {' / '.join(r.name for r in path)}".strip()


def first_free(v: Views, start: int, end: int, used: set[int]) -> str | None:
    raw = next(
        (n for n in range(max(start, 1), min(end, 65535) + 1) if n not in used), None
    )
    return None if raw is None else format_ga(raw, v.p.group_address_style)


def suggest(v: Views, target: int, used: set[int]) -> tuple[str, str]:
    """A new address and why: beside those of similar objects, else the next free one."""
    point, wanted = v.objects[target]
    neighbours = Counter(
        (r.range_start, r.range_end)
        for pt in v.points[point["device_id"]]
        for obj in pt["objects"]
        if obj["dpt"]
        and obj["dpt"] == wanted["dpt"]
        and obj["role"] == wanted["role"]
        and obj["role"] != "unknown"
        for link in obj["links"]
        if (r := v.addresses.ranges.get(link["group_address_id"]))
    )
    name = point["device_name"]
    for (start, end), _ in neighbours.most_common():
        if address := first_free(v, start, end, used):
            label = range_label(folder_path(v.p.get_group_range_tree(), start))
            return address, tr(
                f"New in {label}, because similar objects of “{name}” are there.",
                f"Neu in {label}, weil ähnliche Objekte von „{name}“ dort liegen.",
            )
    if address := first_free(v, 1, 65535, used):
        if neighbours:
            return address, tr(
                "Next free address of the project, because the ranges of similar objects are full.",
                "Nächste freie Adresse im Projekt, weil die Bereiche ähnlicher Objekte voll sind.",
            )
        return address, tr(
            f"Next free address of the project, because “{name}” has no similar objects with an address yet.",
            f"Nächste freie Adresse im Projekt, weil „{name}“ noch keine ähnlichen Objekte mit Adresse hat.",
        )
    refused(tr("No free address.", "Keine freie Adresse."))


def reused(v: Views, ga: int, sources: list[int], targets: list[int]) -> str:
    """Why an address that is there already is proposed."""

    def on(id: int, sending: bool) -> bool:
        return any(
            link["group_address_id"] == ga and (link["sending"] or not sending)
            for link in v.objects[id][1]["links"]
        )

    if any(on(id, True) for id in sources):
        if len(sources) == 1:
            return tr(
                "Reused, because the source already sends on it.",
                "Wiederverwendet, weil die Quelle bereits darauf sendet.",
            )
        return tr(
            "Reused, because one of the sources already sends on it.",
            "Wiederverwendet, weil eine der Quellen bereits darauf sendet.",
        )
    if any(on(id, False) for id in targets):
        if len(targets) == 1:
            return tr(
                "Reused, because the target already listens to it.",
                "Wiederverwendet, weil das Ziel bereits darauf hört.",
            )
        return tr(
            "Reused, because one of the targets already listens to it.",
            "Wiederverwendet, weil eines der Ziele bereits darauf hört.",
        )
    return tr("Reused, already linked.", "Wiederverwendet, bereits verbunden.")


def reuse(v: Views, sources: list[int], targets: list[int]) -> int | list[int] | None:
    senders = [v.objects[i][1] for i in sources]
    receivers = [v.objects[i][1] for i in targets]
    sending = {
        link["group_address_id"]
        for obj in senders
        for link in obj["links"]
        if link["sending"]
    }
    shared = set[int].intersection(
        *(
            {link["group_address_id"] for link in obj["links"]}
            for obj in senders + receivers
        )
    )
    already = shared.intersection(
        *(
            {link["group_address_id"] for link in sender["links"] if link["sending"]}
            for sender in senders
        )
    )
    if already:
        return min(already)
    own = {
        link["group_address_id"]
        for obj in receivers
        for link in obj["links"]
        if not v.addresses.raw[link["group_address_id"]].central
    }
    if shared:
        return sorted(shared | sending | own, key=lambda id: v.addresses.raw[id].raw)
    if len(sending) == 1 and all(obj["role"] == "status" for obj in senders):
        return min(sending)
    choices = sending | own
    if len(choices) > 1:
        return sorted(choices, key=lambda id: v.addresses.raw[id].raw)
    return next(iter(choices), None)


def undecided(v: Views, sources: list[int], targets: list[int]) -> str:
    """Why reuse() cannot tell which address is meant."""

    def on(id: int, sending: bool) -> set[int]:
        return {
            link["group_address_id"]
            for link in v.objects[id][1]["links"]
            if link["sending"] or not sending
        }

    if set[int].intersection(*(on(id, False) for id in sources + targets)):
        why = tr(
            "They already share an address, but not every source sends on it.",
            "Sie haben schon eine gemeinsame Adresse, aber nicht jede Quelle sendet darauf.",
        )
    elif not any(
        not v.addresses.raw[ga].central for id in targets for ga in on(id, False)
    ):
        why = tr(
            "The sources already send on different addresses.",
            "Die Quellen senden schon auf verschiedenen Adressen.",
        )
    elif any(on(id, True) for id in sources):
        why = tr(
            "Source and target already have different addresses.",
            "Quelle und Ziel haben schon verschiedene Adressen.",
        )
    elif len(targets) > 1:
        why = tr(
            "The targets already have different addresses.",
            "Die Ziele haben schon verschiedene Adressen.",
        )
    else:
        why = tr(
            "The target already has several addresses.",
            "Das Ziel hat schon mehrere Adressen.",
        )
    return f"{why} " + tr(
        "Choose one of them or create a new shared one.",
        "Wähle eine davon oder lege eine neue gemeinsame an.",
    )


def new_name(v: Views, sources: list[int], targets: list[int]) -> str:
    """The receiver's label; for several what they all do, else what the sender does."""
    if len(set(targets)) > 1:
        functions = {v.objects[id][1]["function"].strip() for id in targets}
        common = functions.pop() if len(functions) == 1 else ""
        if name := common or (
            v.objects[sources[0]][1]["function"].strip() if sources else ""
        ):
            return name
    pt, obj = v.objects[(targets or sources)[0]]
    return pt["label"] or obj["name"]


def proposed(
    v: Views, sources: list[int], targets: list[int], used: set[int]
) -> c.NewAddress | None:
    try:
        address, reason = suggest(v, (targets or sources)[0], used)
    except ApiError:
        return None
    # The next pair that has to be decided is offered another one.
    used.add(parse_ga(address, v.p.group_address_style))
    return c.NewAddress(
        address=address, name=new_name(v, sources, targets), reason=reason
    )


def folder_path(folders: list[GroupRangeInfo], raw: int) -> list[GroupRangeInfo]:
    for folder in folders:
        if folder.range_start <= raw <= folder.range_end:
            return [folder, *folder_path(folder.children, raw)]
    return []


def folder_paths(
    folders: list[GroupRangeInfo], above: tuple[GroupRangeInfo, ...] = ()
) -> Iterator[tuple[GroupRangeInfo, ...]]:
    """The path to every group range, each before those below it."""
    for folder in folders:
        path = (*above, folder)
        yield path
        yield from folder_paths(folder.children, path)


def check_sizes(v: Views, row: c.PreviewRow) -> None:
    known = known_sizes(
        v,
        row["dpt"],
        ((x["device_id"], x["object_id"]) for x in row["others"] + row["added"]),
    )
    if len(known) > 1:
        row["notes"].append(
            note(
                tr("Different object sizes.", "Unterschiedliche Objektgrößen.")
                + " · "
                + " / ".join(sorted(known)),
                "error",
            )
        )


def resolve(
    v: Views, spec: c.LinkTarget, sources: list[int], targets: list[int], used: set[int]
) -> c.PreviewRow | list[int]:
    if spec["kind"] == "existing":
        return existing(
            v,
            spec.get("group_address_id", -1),
            tr("You chose this address.", "Diese Adresse hast du gewählt."),
        )
    first = (targets or sources)[0]
    folders = v.p.get_group_range_tree()
    folder = None
    if spec["kind"] == "new":
        address = spec.get("address", "").strip()
        reason = tr(
            "New, with the address you entered.",
            "Neu, mit der Adresse, die du eingetragen hast.",
        )
    elif (range_id := spec.get("range_id")) is not None:
        path = next(
            (
                p
                for p in folder_paths(folders)
                if p[-1].id == range_id and not p[-1].children
            ),
            None,
        )
        if path is None:
            missing()
        folder = path[-1]
        # A full range is told beside it, so that another one can be chosen there.
        address = first_free(v, folder.range_start, folder.range_end, used) or ""
        label = range_label([*path])
        reason = tr(
            f"Next free address in {label}, which you chose.",
            f"Nächste freie Adresse in {label}, wie von dir gewählt.",
        )
    else:
        # An object by itself has nothing to share an address with.
        shares = sources and targets and not spec.get("fresh")
        ga = reuse(v, sources, targets) if shares else None
        if isinstance(ga, list):
            return ga
        if ga is not None:
            return existing(v, ga, reused(v, ga, sources, targets))
        address, reason = suggest(v, first, used)
    name = spec.get("name", "").strip() or new_name(v, sources, targets)
    row = c.PreviewRow(
        group_address_id=None,
        address=address,
        reason=reason,
        request=None,
        range_id=folder.id if folder else None,
        name=name,
        dpt=None,
        added=[],
        removed=[],
        others=[],
        notes=[],
    )
    style = v.p.group_address_style
    problem = None
    try:
        raw = parse_ga(address, style)
        if any(g.raw == raw for g in v.addresses.raw.values()):
            problem = tr("Address already used.", "Adresse bereits vergeben.")
        elif raw in used:
            problem = tr(
                "Another pair here already gets this address.",
                "Ein anderes Paar hier bekommt diese Adresse schon.",
            )
        used.add(raw)
        if path := folder_path(folders, raw):
            row["range_id"] = path[-1].id
    except ValueError:
        low, high = format_ga(1, style), format_ga(0xFFFF, style)
        if folder:
            problem = tr("This group range is full.", "Dieser Gruppenbereich ist voll.")
        elif not address:
            problem = tr("Enter a group address.", "Bitte gib eine Gruppenadresse ein.")
        else:
            problem = tr(
                f"“{address}” is not a group address ({low} to {high}).",
                f"„{address}“ ist keine Gruppenadresse ({low} bis {high}).",
            )
    if problem:
        row["notes"].append(note(problem, "error"))
    return row


def check_security(v: Views, row: c.PreviewRow) -> None:
    """Check all links together, including those absent during per-link preflight."""
    ga = row["group_address_id"]
    mode = None
    if ga is not None:
        address = v.addresses.raw[ga]
        mode = address.forced_by.mode if address.forced_by else address.security_mode
    else:
        try:
            raw = parse_ga(row["address"], v.p.group_address_style)
        except ValueError:
            return
        if path := folder_path(v.p.get_group_range_tree(), raw):
            folder = path[-1]
            mode = folder.forced_by.mode if folder.forced_by else folder.security_mode
            if mode == "On":
                row["notes"].append(
                    note(
                        tr(
                            "KNX Data Secure will be active.",
                            "KNX Data Secure wird aktiviert.",
                        ),
                        "info",
                    )
                )
    participants = row["others"] + row["added"]
    required = any(
        v.p.com_object_requires_security(id)
        for part in participants
        if (id := part["object_id"]) is not None
    )
    if not required and mode != "On":
        return
    secure = v.p.secure_device_ids()
    clear = any(
        id not in secure
        for part in participants
        if (id := part["device_id"]) is not None
    )
    if mode == "On" and clear:
        issue = note(S.GA_SECURE_LINK_REFUSED, "error")
    elif required:
        issue = note(
            S.GA_SECURE_REQUIRED, "error" if clear or mode == "Off" else "warning"
        )
    else:
        return
    if issue not in row["notes"]:
        row["notes"].append(issue)


def tables(v: Views, plan: Plan) -> None:
    added: dict[int, list[str]] = defaultdict(list)
    for row in plan.preview["rows"]:
        for participant in row["added"]:
            if (id := participant["device_id"]) is not None:
                added[id].append(row["address"])
    for id, new in added.items():
        d = v.devices[id]
        limits = d.table_limits
        if not limits or d.native_objects is not None or d.download_plugin_required:
            continue
        all_addresses = new + [
            link["address"]
            for pt in v.points[id]
            for obj in pt["objects"]
            for link in obj["links"]
        ]
        count = len(set(all_addresses))
        if not limits.hold(count, len(all_addresses)):
            link_places = limits.link_places(count)
            plan.preview["notes"].append(
                note(
                    f"{d.display_name} · "
                    + tr("Group tables full", "Gruppentabellen voll")
                    + f" ({count}/{limits.addresses if limits.addresses is not None else '?'}, {len(all_addresses)}/{link_places if link_places is not None else '?'})",
                    "error",
                )
            )


def build(v: Views, request: c.LinkRequest) -> Plan:
    plan = empty(v)
    preview = plan.preview
    sources, targets = request["sources"], request["targets"]
    alone = not sources or not targets
    if (
        not (sources or targets)
        or (alone and request["mode"] == "pairs")
        or set(sources) & set(targets)
        or len(set(sources)) != len(sources)
    ):
        refused()
    if request["mode"] == "pairs":
        pairs = [([s], [t]) for s, t in zip(sources, targets, strict=False)]
        preview["unpaired"] = sources[len(targets) :] + targets[len(sources) :]
    else:
        pairs = [(sources, targets)]
    if len(pairs) != len(request["addresses"]):
        refused()
    used = {g.raw for g in v.addresses.raw.values()}
    rows: dict[str, c.PreviewRow] = {}
    stopped: dict[int, list[int]] = defaultdict(list)
    new_senders: set[int] = set()
    service = ServiceUse()
    for index, ((send, receive), spec) in enumerate(
        zip(pairs, request["addresses"], strict=True)
    ):
        ids = list(dict.fromkeys(send + receive))
        for id in ids:
            require(v, id)
        proposal = resolve(v, spec, send, receive, used)
        if isinstance(proposal, list):
            preview["choices"].append(
                c.AddressChoice(
                    request=index,
                    reason=undecided(v, send, receive),
                    group_address_ids=proposal,
                    new=None,
                )
            )
            service.add(v, send, receive)
            for candidate in proposal:
                address = v.addresses.by_id[candidate]["address"]
                if address not in rows:
                    rows[address] = existing(
                        v, candidate, reused(v, candidate, send, receive)
                    )
                    rows[address]["request"] = index
                if any(
                    link["group_address_id"] == candidate and not link["sending"]
                    for id in send
                    for link in v.objects[id][1]["links"]
                ):
                    rows[address]["notes"].append(
                        note(
                            tr(
                                "A linked source does not send on this address.",
                                "Eine verbundene Quelle sendet nicht auf dieser Adresse.",
                            ),
                            "info",
                        )
                    )
            continue
        # Every new address keeps a row of its own, also when two pairs name the same one.
        fresh = proposal["group_address_id"] is None
        row = rows.setdefault(
            f"new {index}" if fresh else proposal["address"], proposal
        )
        if row["request"] is None:
            row["request"] = index
        ga = row["group_address_id"]
        notes = row["notes"]
        service.add(
            v,
            send + [i for p in row["others"] if p["sends"] and (i := p["object_id"])],
            ids + [i for p in row["others"] if (i := p["object_id"])],
        )
        if (
            spec["kind"] == "suggest"
            and ga is not None
            and all(
                any(
                    link["group_address_id"] == ga
                    and (id not in send or link["sending"])
                    for link in v.objects[id][1]["links"]
                )
                for id in ids
            )
        ):
            notes.append(note(tr("Already linked.", "Bereits verbunden."), "info"))
            continue
        if alone and ga is not None:
            for id in ids:
                fit, reason = AddressRating(v, ga).fit(id, id in send)
                if fit in ("possible", "check"):
                    pt = v.objects[id][0]
                    tell(notes, f"{pt['device_name']} · {pt['label']}", reason)
        compatible = not alone and all(
            switching_status(v.objects[s][1], v.objects[t][1])
            for s in send
            for t in receive
        )
        if not row["dpt"]:
            row["dpt"] = next(
                (
                    o["dpt"]
                    for i in ids
                    if (o := v.objects[i][1])["dpt"] and not o["dpt_from_text"]
                ),
                None,
            )
        for id in ids:
            pt, obj = v.objects[id]
            label = f"{pt['device_name']} · {pt['label']} #{obj['number']}"
            sending = id in send
            if (sending and not obj["can_send"]) or (
                not sending and not obj["can_receive"]
            ):
                tell(
                    notes,
                    label,
                    tr("Incompatible flags.", "Unpassende Flags."),
                    "error",
                )
            if different_dpt(obj["dpt"], row["dpt"]):
                tell(
                    notes,
                    label,
                    f"DPT {obj['dpt']} ≠ {row['dpt']}",
                    "info"
                    if compatible and row["dpt"] in {"1.001", "1.011"}
                    else "warning",
                )
            if obj["role"] == "unknown" or not obj["dpt"] or obj["dpt_from_text"]:
                tell(
                    notes,
                    label,
                    tr("Check function and DPT.", "Funktion und DPT prüfen."),
                )
            links = obj["links"]
            old = next((link for link in links if link["sending"]), None)
            if sending:
                plan.senders.add(id)
                if old and old["group_address_id"] != ga:
                    tell(
                        notes,
                        label,
                        tr("Sending address changes", "Sendeadresse wechselt")
                        + f" {old['address']} → {row['address']}",
                    )
                    stopped[old["group_address_id"]].append(id)
                    if not v.p.sending_can_be_chosen(id):
                        notes.append(note(S.PLUGIN_DECIDES_SENDING, "error"))
            if ga is not None and any(link["group_address_id"] == ga for link in links):
                if sending and (not old or old["group_address_id"] != ga):
                    plan.move.append((id, ga))
                    for other in row["others"]:
                        if other["object_id"] == id:
                            other.update(v.participant(id, True))
                continue
            if any(part["object_id"] == id for part in row["added"]):
                continue
            starts = obj["can_send"] and (
                sending or (not old and id not in new_senders)
            )
            row["added"].append(v.participant(id, starts))
            if starts:
                new_senders.add(id)
            if ga is not None and (
                reason := v.p.link_refusal(id, ga, is_sending=sending)
            ):
                tell(notes, label, reason, "error")
            if (
                ga is not None
                and v.addresses.raw[ga].data_secure
                and pt["device_id"] not in v.p.secure_device_ids()
            ):
                tell(
                    notes,
                    label,
                    tr(
                        "Commissioned in the clear. The address may lose KNX Data Secure.",
                        "Ungesichert in Betrieb. Die Adresse kann KNX Data Secure verlieren.",
                    ),
                )
        for s in send:
            for t in receive:
                a, b = v.objects[s][1], v.objects[t][1]
                if {a["role"], b["role"]} == {"command", "status"}:
                    issue = note(
                        tr(
                            "Command and feedback share the address.",
                            "Befehl und Rückmeldung teilen die Adresse.",
                        )
                    )
                    if issue not in notes:
                        notes.append(issue)
    for old_id, objects in stopped.items():
        address = v.addresses.by_id[old_id]["address"]
        if address not in rows:
            rows[address] = existing(
                v,
                old_id,
                tr(
                    "Affected, because a source stops sending here.",
                    "Betroffen, weil eine Quelle hier nicht mehr sendet.",
                ),
            )
        for participant in rows[address]["others"]:
            if participant["object_id"] in objects:
                participant["sends"] = False
                rows[address]["notes"].append(
                    note(
                        participant["device"]
                        + " · "
                        + participant["label"]
                        + " · "
                        + tr(
                            "Stays linked and stops sending here.",
                            "Bleibt verbunden und sendet hier nicht mehr.",
                        )
                    )
                )
    preview["rows"] = list(rows.values())
    for choice in preview["choices"]:
        # Last, so that it differs from every address the other pairs get.
        send, receive = pairs[choice["request"]]
        choice["new"] = proposed(v, send, receive, used)
        issue = note(choice["reason"], "error")
        if issue not in preview["notes"]:
            preview["notes"].append(issue)
    if (
        not preview["choices"]
        and not plan.move
        and not any(r["added"] for r in preview["rows"])
    ):
        preview["notes"].append(
            note(tr("Already linked.", "Bereits verbunden."), "error")
        )
    for row in preview["rows"]:
        if row["added"]:
            check_sizes(v, row)
            check_security(v, row)
    preview["notes"].extend(service.notes())
    tables(v, plan)
    return plan


def remove(v: Views, request: c.RemovalRequest) -> Plan:
    plan = empty(v)
    rows: dict[int, c.PreviewRow] = {}
    deleted = {
        (item["object_id"], item["group_address_id"]) for item in request["links"]
    }
    if not deleted:
        refused()
    for obj, id in sorted(deleted):
        if id not in rows:
            rows[id] = existing(v, id)
        row = rows[id]
        participant = next((p for p in row["others"] if p["object_id"] == obj), None)
        if not participant:
            missing()
        row["others"].remove(participant)
        row["removed"].append(participant)
        links = sorted(
            v.p.get_links_for_com_object(obj), key=lambda assignment: assignment.id
        )
        link = next(
            (assignment for assignment in links if assignment.group_address_id == id),
            None,
        )
        if not link:
            missing()
        plan.unlink.append(link.id)
        if link.is_sending:
            remaining = next(
                (
                    assignment
                    for assignment in links
                    if (obj, assignment.group_address_id) not in deleted
                ),
                None,
            )
            if remaining:
                next_id = remaining.group_address_id
                new = v.addresses.by_id[next_id]["address"]
                if next_id not in rows:
                    rows[next_id] = existing(v, next_id)
                for other in rows[next_id]["others"]:
                    if other["object_id"] == obj:
                        other["sends"] = participant["sends"]
                row["notes"].append(
                    note(
                        f"{participant['device']} · {participant['label']} · "
                        + tr("Sending address changes", "Sendeadresse wechselt")
                        + f" {row['address']} → {new}"
                    )
                )
    plan.preview["rows"] = list(rows.values())
    return plan
