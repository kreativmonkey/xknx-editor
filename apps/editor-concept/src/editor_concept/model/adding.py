"""Catalog choices and all-or-nothing additions to the current project."""

from dataclasses import dataclass

from editor_concept import catalog
from editor_concept import contract as c
from xknxeditor.app.plugins.catalog.messages import S
from xknxeditor.app.plugins.catalog.service import CatalogService
from xknxeditor.app.plugins.project.medium_text import medium_error_text
from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.app.plugins.project.service_mixins.topology import line_display_name
from xknxeditor.app.plugins.project.service_mixins.views import DeviceProduct
from xknxeditor.catalog import ProductSummary
from xknxeditor.prod import Application
from xknxeditor.proj.core.medium import MediumError, medium_name

from .common import missing, refused, tr
from .views import Views


@dataclass(frozen=True)
class Prepared:
    product: ProductSummary
    shown: str
    app: Application | None


def prepare(source: CatalogService, ref: c.ProductRef) -> Prepared:
    for p in source.get_products():
        if (p.product_ref_id, p.hardware2program_ref_id) == (
            ref["product_ref_id"],
            ref["hardware2program_ref_id"],
        ):
            # The XML schema version is known only after loading the application.
            app = (
                source.unloaded_application(
                    p.application_id, p.application_name or "", "", p.manufacturer_id
                )
                if p.application_id
                else None
            )
            return Prepared(p, source.product_name(p), app)
    missing()


def room(v: Views, space: int | None) -> None:
    if space is None:
        return
    node = v.building.spaces.get(space)
    if node is None:
        missing()
    if not node["holds_devices"]:
        refused(
            tr(
                "Choose a room, corridor, stairway or cabinet.",
                "Wähle einen Raum, Flur, ein Treppenhaus oder einen Schaltschrank.",
            )
        )


def medium_refusal(error: MediumError) -> str:
    """Keep the editor's translated reasons, using line terminology on the page."""
    if error.reason == "device_segment_medium":
        error = MediumError("device_line_medium", **error.fields)
    if error.reason == "coupler_no_segments":
        return tr(
            "This coupler needs the same medium on both line sections.",
            "Dieser Koppler benötigt auf beiden Linienabschnitten dasselbe Medium.",
        )
    if error.reason == "coupler_segments_full":
        return tr(
            "This line cannot take another line section for the coupler.",
            "Auf dieser Linie ist kein weiterer Linienabschnitt für den Koppler möglich.",
        )
    if error.reason in ("coupler_media_above", "coupler_media_below"):
        return tr(
            "This coupler cannot connect these line media.",
            "Dieser Koppler kann die Medien dieser Linien nicht verbinden.",
        )
    return medium_error_text(error)


def lines(p: ProjectService, item: Prepared) -> list[c.LineChoice]:
    labels: dict[int, tuple[str, str]] = {}
    for area in p.get_areas():
        for line in p.get_lines(area.id):
            prefix = f"{area.area_number}.{line.line_number}"
            if line.main_segment_id is not None:
                labels[line.main_segment_id] = (
                    prefix,
                    line_display_name(area.area_number, line).strip(),
                )
            for section in line.segments:
                name = section.name.strip() or tr(
                    "additional line section ({})", "weiterer Linienabschnitt ({})"
                ).format(medium_name(section.medium_type))
                labels[section.id] = prefix, name
    choices: list[c.LineChoice] = []
    program = item.product.hardware2program_ref_id
    for segment, _ in p.segment_choices():
        prefix, name = labels[segment]
        _, number = p.new_device_place(program, segment)
        why = ""
        try:
            p.check_device_medium(program, segment, item.shown)
        except MediumError as exc:
            why = medium_refusal(exc)
        choices.append(
            c.LineChoice(
                segment_id=segment,
                prefix=prefix + ".",
                label=f"{prefix} {name}".strip(),
                next_number=number,
                refusal=why,
            )
        )
    return choices


def placement(v: Views, item: Prepared, space: int | None) -> c.Placement:
    room(v, space)
    segment, _ = v.p.new_device_place(
        item.product.hardware2program_ref_id, space_id=space
    )
    facts = item.app.available_facts() if item.app else None
    return c.Placement(
        revision=v.revision,
        product=catalog.product(item.product),
        lines=lines(v.p, item),
        automatic=segment,
        secure="no"
        if not facts or not facts.is_secure_enabled
        else "no_password"
        if v.p.project_password is None
        else "yes",
    )


def add(v: Views, edit: c.NewDevice, item: Prepared) -> tuple[list[int], list[c.Note]]:
    p = v.p
    space, segment = edit["space_id"], edit["segment_id"]
    room(v, space)
    if segment is not None and not any(i == segment for i, _ in p.segment_choices()):
        missing()
    count = edit["count"]
    if not 1 <= count <= 20:
        refused(tr("Choose 1 to 20 devices.", "Wähle 1 bis 20 Geräte."))
    program = item.product.hardware2program_ref_id
    product = DeviceProduct.of(item.product, item.shown)
    if len(edit["name"]) > 255:
        refused(
            tr("Use at most 255 characters.", "Höchstens 255 Zeichen sind erlaubt.")
        )

    def label(n: int) -> str:
        return S.CATALOG_ADDED(n).format(count=n, name=item.shown)

    notes: list[c.Note] = []
    with p.one_undo_step(label(count), atomic=True):
        if "number" in edit:
            number = edit["number"]
            resolved, suggested = p.new_device_place(program, segment, space)
            if resolved is None:
                refused(
                    tr(
                        "This project has no line for the device number.",
                        "Das Projekt hat keine Linie für die Gerätenummer.",
                    )
                )
            if count != 1 or not (1 <= number <= 255 or number == suggested == 0):
                refused(
                    tr(
                        "Choose a number from 1 to 255 for a single device.",
                        "Wähle für ein einzelnes Gerät eine Nummer von 1 bis 255.",
                    )
                )
            node = p.add_device(
                item.product.product_ref_id,
                hardware2program_ref_id=program,
                app=item.app,
                product=product,
                name=edit["name"],
                space_id=space,
                segment_id=resolved,
                address=number,
            )
            if node is None:
                refused()
            ids = [node]
        else:
            added = p.add_same_devices(
                count,
                label,
                product_ref_id=item.product.product_ref_id,
                hardware2program_ref_id=program,
                app=item.app,
                product=product,
                name=edit["name"],
                space_id=space,
                segment_id=segment,
            )
            ids = added.node_ids
            if len(ids) != count:
                why = (
                    tr(
                        "No free address on this line.",
                        "Auf dieser Linie ist keine Adresse frei.",
                    )
                    if added.line_full
                    else added.refused
                )
                refused(
                    tr(
                        "Nothing added. Possible additions: {} of {}.",
                        "Nichts hinzugefügt. Möglich sind {} von {}.",
                    ).format(len(ids), count)
                    + " "
                    + why
                )
        expected = item.app.facts.additional_addresses_count if item.app else 0
        if expected:
            for node in ids:
                actual = len(p.additional_addresses(node))
                if actual < expected:
                    notes.append(
                        c.Note(
                            severity="warning",
                            text=tr(
                                "{} · Additional addresses assigned: {} of {}.",
                                "{} · Zugewiesene zusätzliche Adressen: {} von {}.",
                            ).format(
                                p.get_device_infos()[node].name or item.shown,
                                actual,
                                expected,
                            ),
                        )
                    )
    return ids, notes
