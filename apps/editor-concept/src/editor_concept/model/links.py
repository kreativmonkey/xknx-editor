"""Plan changes against immutable read views. Only Plan.apply writes to services."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from editor_concept import contract as c
from xknxeditor.app.dpt import dpt_from_token
from xknxeditor.app.plugins.health.service import datapoint_type_size
from xknxeditor.app.plugins.project.messages import S
from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.proj.core.addressing import format_ga, parse_ga
from xknxeditor.proj.core.service import GroupRangeInfo

from .common import missing, refused, tr
from .recognition import plain_status
from .views import Views


def note(text: str, severity: c.Severity = "warning") -> c.Note:
    return c.Note(text=text, severity=severity)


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


def conflict(a: c.ObjectView, b: c.ObjectView) -> tuple[c.Fit, str]:
    if a["id"] == b["id"] or not a["can_send"] or not b["can_receive"]:
        return "no", tr(
            "Check transmit and write flags.", "Sende- und Schreibflag prüfen."
        )
    if a["size"] and b["size"] and a["size"] != b["size"]:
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
    if (
        not x
        or not y
        or "." not in x
        or "." not in y
        or a["dpt_from_text"]
        or b["dpt_from_text"]
        or "unknown" in (a["role"], b["role"])
        or a["role"] != b["role"]
    ):
        return "check", tr(
            "Check the function and DPT manually.", "Funktion und DPT manuell prüfen."
        )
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


def candidates(v: Views, sources: list[int]) -> list[c.Candidate]:
    objects = [require(v, id) for id in sources]
    if not objects:
        refused()
    key = tuple(sources)
    if v.last_candidates and v.last_candidates[:2] == (key, len(v.objects)):
        return v.last_candidates[2]
    result: list[c.Candidate] = []
    for id, (_, obj) in v.objects.items():
        if id in sources:
            continue
        fit, reason = max(
            (conflict(src, obj) for src in objects),
            key=lambda pair: (
                ("fits", "possible", "check", "no").index(pair[0]),
                bool(pair[1]),
            ),
        )
        result.append(c.Candidate(object_id=id, fit=fit, reason=reason))
    v.last_candidates = key, len(v.objects), result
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


def empty(v: Views) -> Plan:
    return Plan(
        c.LinkPreview(revision=v.revision, token=None, rows=[], unpaired=[], notes=[]),
        set(),
        [],
        [],
    )


def existing(v: Views, id: int) -> c.PreviewRow:
    ga = v.addresses.by_id.get(id)
    if not ga:
        missing()
    row = c.PreviewRow(
        group_address_id=id,
        name=ga["name"],
        address=ga["address"],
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


def suggest(v: Views, target: int, used: set[int]) -> str:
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
    if not neighbours:
        try:
            free = v.p.next_free_group_address()
        except ValueError as exc:
            refused(str(exc))
        if free and parse_ga(free, v.p.group_address_style) not in used:
            return free
    for start, end in [*(k for k, _ in neighbours.most_common()), (1, 65535)]:
        for raw in range(max(start, 1), min(end, 65535) + 1):
            if raw not in used:
                return format_ga(raw, v.p.group_address_style)
    refused(tr("No free address.", "Keine freie Adresse."))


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


def folder_path(folders: list[GroupRangeInfo], raw: int) -> list[GroupRangeInfo]:
    for folder in folders:
        if folder.range_start <= raw <= folder.range_end:
            return [folder, *folder_path(folder.children, raw)]
    return []


def check_sizes(v: Views, row: c.PreviewRow) -> None:
    sizes: set[str] = set()
    if row["dpt"] and (size := datapoint_type_size(dpt_from_token(row["dpt"]).major)):
        sizes.add(size)
    for participant in row["others"] + row["added"]:
        owner = participant["device_id"]
        id = participant["object_id"]
        if id is not None and id in v.objects:
            sizes.add(v.objects[id][1]["size"])
        elif owner is not None and owner in v.devices:
            sizes.update(
                o.object_size for o in v.devices[owner].com_objects if o.db_id == id
            )
    known = sizes - {"", "Variable", "LegacyVarData"}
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
        return existing(v, spec.get("group_address_id", -1))
    first = targets[0]
    pt, obj = v.objects[first]
    if spec["kind"] == "suggest":
        if (ga := reuse(v, sources, targets)) is not None:
            return ga if isinstance(ga, list) else existing(v, ga)
        address = suggest(v, first, used)
    else:
        address = spec.get("address", "").strip()
    name = spec.get("name", "").strip()
    if not name and len(set(targets)) > 1:
        pt, obj = v.objects[sources[0]]
        name = obj["function"].strip()
    name = name or pt["label"] or obj["name"]
    row = c.PreviewRow(
        group_address_id=None,
        address=address,
        name=name,
        dpt=None,
        added=[],
        removed=[],
        others=[],
        notes=[],
    )
    try:
        raw = parse_ga(address, v.p.group_address_style)
        if raw in used:
            row["notes"].append(
                note(tr("Address already used.", "Adresse bereits vergeben."), "error")
            )
        used.add(raw)
        if path := folder_path(v.p.get_group_range_tree(), raw):
            folder = path[-1]
            row["notes"].append(
                note(
                    tr("Group range", "Gruppenbereich")
                    + " · "
                    + folder.address
                    + " "
                    + " / ".join(r.name for r in path),
                    "info",
                )
            )
    except ValueError as e:
        row["notes"].append(note(str(e), "error"))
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
    if (
        not sources
        or not targets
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
    choices: set[int] = set()
    new_senders: set[int] = set()
    for (send, receive), spec in zip(pairs, request["addresses"], strict=True):
        ids = list(dict.fromkeys(send + receive))
        for id in ids:
            require(v, id)
        proposal = resolve(v, spec, send, receive, used)
        if isinstance(proposal, list):
            choices.update(proposal)
            for candidate in proposal:
                address = v.addresses.by_id[candidate]["address"]
                if address not in rows:
                    rows[address] = existing(v, candidate)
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
        row = rows.setdefault(proposal["address"], proposal)
        if row is not proposal and proposal["group_address_id"] is None:
            row["notes"].extend(proposal["notes"])
        ga = row["group_address_id"]
        notes = row["notes"]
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
        compatible = all(
            switching_status(v.objects[s][1], v.objects[t][1])
            for s in send
            for t in receive
        )
        for id in ids:
            pt, obj = v.objects[id]
            label = f"{pt['device_name']} · {pt['label']} #{obj['number']}"
            sending = id in send
            if (sending and not obj["can_send"]) or (
                not sending and not obj["can_receive"]
            ):
                notes.append(
                    note(
                        label + " · " + tr("Incompatible flags.", "Unpassende Flags."),
                        "error",
                    )
                )
            if not row["dpt"] and not obj["dpt_from_text"]:
                row["dpt"] = obj["dpt"]
            if obj["dpt"] and row["dpt"] != obj["dpt"]:
                notes.append(
                    note(
                        f"{label} · DPT {obj['dpt']} ≠ {row['dpt']}",
                        "info"
                        if compatible and row["dpt"] in {"1.001", "1.011"}
                        else "warning",
                    )
                )
            if obj["role"] == "unknown" or not obj["dpt"] or obj["dpt_from_text"]:
                notes.append(
                    note(
                        label
                        + " · "
                        + tr("Check function and DPT.", "Funktion und DPT prüfen.")
                    )
                )
            links = obj["links"]
            old = next((link for link in links if link["sending"]), None)
            if sending:
                plan.senders.add(id)
                if old and old["group_address_id"] != ga:
                    notes.append(
                        note(
                            label
                            + " · "
                            + tr("Sending address changes", "Sendeadresse wechselt")
                            + f" {old['address']} → {row['address']}"
                        )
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
                notes.append(note(reason, "error"))
            if (
                ga is not None
                and v.addresses.raw[ga].data_secure
                and pt["device_id"] not in v.p.secure_device_ids()
            ):
                notes.append(
                    note(
                        label
                        + " · "
                        + tr(
                            "This device is commissioned in the clear. The address may lose KNX Data Secure.",
                            "Dieses Gerät ist ungesichert. Die Adresse kann KNX Data Secure verlieren.",
                        )
                    )
                )
        for s in send:
            for t in receive:
                a, b = v.objects[s][1], v.objects[t][1]
                if {a["role"], b["role"]} == {"command", "status"}:
                    notes.append(
                        note(
                            tr(
                                "Command and feedback share the address.",
                                "Befehl und Rückmeldung teilen die Adresse.",
                            )
                        )
                    )
    for old_id, objects in stopped.items():
        address = v.addresses.by_id[old_id]["address"]
        if address not in rows:
            rows[address] = existing(v, old_id)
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
    if choices:
        addresses = ", ".join(
            r["address"] for r in preview["rows"] if r["group_address_id"] in choices
        )
        preview["notes"].append(
            note(tr("Choose an address", "Adresse wählen") + " · " + addresses, "error")
        )
    elif not plan.move and not any(r["added"] for r in preview["rows"]):
        preview["notes"].append(
            note(tr("Already linked.", "Bereits verbunden."), "error")
        )
    for row in preview["rows"]:
        if row["added"]:
            check_sizes(v, row)
            check_security(v, row)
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
