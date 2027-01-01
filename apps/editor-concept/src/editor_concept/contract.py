"""The JSON the server and the page exchange. Both sides are written against this module.

Every path is relative to the page (Home Assistant serves it below a sub-path). Requests and
answers are JSON unless noted. Errors: ``{"error": {"code", "text"}}`` with ``text`` ready to show;
409 ``stale`` when the project changed since ``revision`` (the page reloads what it shows and asks
again), 409 ``no_project``, 423 ``busy`` while an import or a programming run holds the project,
422 ``password_required`` when opening a protected file without a password,
422 ``refused`` when the project refuses an edit (nothing has changed then), 404 ``not_found``.

=======  ==========================  =====================================  ======================
GET      api/state                                                          State
GET      api/files                                                          list[ProjectFile]
DELETE   api/files                   DeleteFile                             null
POST     api/files                   multipart ``file`` (.xknx, .knxproj)   ProjectFile
POST     api/project/open            OpenRequest                            State
POST     api/project/new             ``{"name"}``                           State
GET      api/tree                                                           Tree
POST     api/spaces                  SpaceCreation                          SpaceCreated
POST     api/spaces/{id}/remove      ``{"revision"}``                        EditResult
POST     api/devices/placement       PlacementRequest                       Placement
POST     api/devices                 NewDevice                              AddedResult
POST     api/devices/{id}/remove     DeviceRemoval                          EditResult
POST     api/devices/{id}/copy       DeviceCopy                             AddedResult
GET      api/spaces/{id}             ``?cards=0`` skips device cards         SpaceView
GET      api/cards                   ``?ids=1,2`` (up to 32 devices)         list[DeviceCard]
GET      api/devices/{id}                                                   DeviceView
GET      api/devices/{id}/same                                              SameView
POST     api/devices/{id}/same       SameEdit                               EditResult
POST     api/devices/{id}/preview    SameCopy                               SamePreview
POST     api/same/apply              token                                  EditResult
GET      api/devices/{id}/parameters ``?page=``                             ParameterView
POST     api/devices/{id}/parameters ParameterEdit                          EditResult
GET      api/devices/{id}/find       ``?q=``                                list[FoundParameter]
GET      api/devices/{id}/help       ``?page=`` (a ``help`` key)            HelpText
GET      api/points                  ``?side=&device=&space=`` (subtree)   list[Point]
GET      api/group-addresses                                                list[ListedAddress]
GET      api/group-addresses/{id}                                           GroupAddressView
POST     api/group-addresses/remove  AddressRemoval                         EditResult
POST     api/group-ranges/{id}/remove ``{"revision"}``                        EditResult
GET      api/group-ranges                                                   list[GroupRange]
GET      api/search                  ``?q=``                                list[Hit]
POST     api/links/candidates        CandidateRequest                       list[Candidate]
POST     api/links/addresses         ``{"objects": [object id]}``           list[AddressCandidate]
POST     api/links/preview           LinkRequest                            LinkPreview
POST     api/links/preview-removal   RemovalRequest                         LinkPreview
POST     api/links/apply             ``{"token"}``                          EditResult
POST     api/details                 Details                                EditResult
POST     api/undo, api/redo          ``{"revision"}``                       EditResult
GET      api/check                                                          list[Finding]
GET      api/catalog/products        ``?q=&manufacturer=&limit=200``        CatalogPage
POST     api/catalog/import          multipart ``file`` (.knxprod)           CatalogJob
GET      api/catalog/job                                                    CatalogJob or null
POST     api/catalog/job/cancel      ``{"id"}``                             CatalogJob
GET      api/catalog/online                                                  OnlineStatus
GET      api/catalog/online/products ``?q=&limit=200&hidden=1``              OnlinePage
POST     api/catalog/online/refresh  ``{}``                                  CatalogJob
POST     api/catalog/online/download ``{"id"}``                              CatalogJob
POST     api/interface/classic                                              ``{"text"}``
WS       api/events                                                         Event
=======  ==========================  =====================================  ======================
"""

from typing import Literal, NotRequired, TypedDict

type Severity = Literal["info", "warning", "error"]
type DeviceClass = Literal[
    "button",
    "presence",
    "switch",
    "blind",
    "dimmer",
    "climate",
    "weather",
    "system",
    "unknown",
]
# What a point is for. "unknown": the product data does not tell; the page then shows the
# manufacturer's texts only and never guesses.
type Side = Literal["control", "load", "both", "unknown"]
# "value": reports a measurement, a time or a text. "lock": lock, enable, forced operation or alarm
# input. "service": reset, reference run and the like. "other": known, but none of these.
type Role = Literal["command", "status", "value", "lock", "service", "other", "unknown"]
# "fits": same datapoint type and matching roles. "possible": same main type and size, with a reason.
# "check": role or datapoint type unclear. "no": different size or direction, cannot be linked.
type Fit = Literal["fits", "possible", "check", "no"]
# "unit": a device without channels (air conditioning, ventilation) as one thing with functions.
# "central": acts on several channels; listed after them and never preselected.
type PointKind = Literal["channel", "unit", "central", "other"]
type DetailsKind = Literal["device", "space", "group_address"]


class State(TypedDict):
    revision: (
        int  # Changes with every edit, whoever made it (this page, another one, MCP).
    )
    project: str | None  # Name of the open project, None without one.
    file: str | None
    mirrored: bool  # Local working file, written back on close.
    is_copy: bool  # Opened as a trial copy.
    busy: str | None  # What holds the project now, ready to show.
    undo: str | None  # Name of the step to undo, None without one.
    redo: str | None
    language: str
    home_assistant: bool
    version: str


class DeleteFile(TypedDict):
    name: str
    size: int
    modified: str  # ISO 8601


class ProjectFile(DeleteFile):
    open: bool
    trial: bool  # Made as a trial copy, also after a restart; opened again without a new copy.


class OpenRequest(TypedDict):
    name: str
    copy: bool  # Work on a copy beside it; the file itself stays as it is.
    password: NotRequired[str]


class Node(TypedDict):
    device_class: DeviceClass
    description: str
    product: str
    is_rail_mounted: bool | None
    device_name: str  # As entered, before the display name falls back to the product.
    id: int
    kind: Literal["space", "device"]
    type: str  # KNX space type ("Building", "Floor", "Room", …) or "Device".
    name: str
    address: str | None  # Individual address of a device.
    holds_devices: bool  # A space devices can be put into; False for a device.
    children: list["Node"]


class Tree(TypedDict):
    device_types: list[str]
    child_types: dict[str, list["Choice"]]
    fold_after: int
    revision: int
    spaces: list[Node]
    unplaced: list[Node]  # Devices in no space.


class DeviceCard(TypedDict):
    device_class: DeviceClass
    id: int
    name: str
    address: str | None
    product: str
    manufacturer: str
    order_number: str
    side: Side
    points: int
    linked_points: int
    loaded: bool  # False: its product data is still read or missing; counts are 0 then.
    problem: str | None


class Described(TypedDict):
    description: str
    comment: str  # Plain text, lines separated by "\n".
    comment_formatted: bool  # Has formatting that editing it as plain text loses.


class SpaceView(Described):
    type_label: str
    holds_devices: bool
    child_types: list["Choice"]
    revision: int
    id: int
    name: str
    type: str
    path: list[str]
    devices: list[DeviceCard]


class Link(TypedDict):
    group_address_id: int
    address: str
    name: str
    sending: bool


class ObjectView(TypedDict):
    id: int  # Database id.
    number: int
    name: str
    function: str
    dpt: str | None  # "1.001"
    dpt_name: str | None
    dpt_from_text: (
        bool  # Only the manufacturer's text names it, the product data does not.
    )
    size: str
    flags: str  # "CRWTU", missing ones as "-".
    role: Role
    can_send: bool
    can_receive: bool
    links: list[Link]


class Function(TypedDict):
    """What belongs together inside a point: a command with its status, or a single object."""

    label: str
    objects: list[int]  # Object ids, the command first, then its status.


class RoomEvidence(TypedDict):
    room: int
    via: Literal["link", "function", "name"]
    text: str


class ChannelName(TypedDict):
    ref_id: str
    maximum: int | None


class Point(TypedDict):
    """What a person would call one thing: a rocker, an actuator channel."""

    id: str  # Stable while the device's parameters stay the same.
    device_id: int
    device_name: str
    device_address: str | None
    product: str  # The same for devices of the same product.
    space: str
    room_id: NotRequired[int | None]
    serves: NotRequired[list[RoomEvidence]]
    name_parameter: NotRequired[ChannelName]
    additional_text: NotRequired[str]
    label: str
    kind: PointKind
    side: Side
    reason: str  # Why it is grouped and named like this, for the details.
    objects: list[ObjectView]
    functions: list[Function]  # Every object once, the most important function first.
    # The object a simple link takes from or to this point; None when that is not clear. A lock,
    # status or unknown object is never taken without asking.
    main_source_id: int | None
    main_target_id: int | None


class DeviceView(Described):
    same_count: NotRequired[int]
    revision: int
    card: DeviceCard
    space_id: int | None  # None: in no space.
    path: list[str]
    points: list[Point]
    pages: list["Page"]


class Page(TypedDict):
    id: str
    label: str
    additional_text: NotRequired[str]
    # Parameters on this page alone that differ from their default; absent for none.
    changed: NotRequired[int]
    children: list["Page"]


class Choice(TypedDict):
    value: str
    label: str


class Cell(TypedDict):
    table: int  # Index in ParameterView.tables.
    row: int  # TableRow.number
    column: int  # From 1.


class Parameter(TypedDict):
    """A parameter, or a text or line the product puts between them."""

    ref_id: str
    label: str  # Names it on its own, also inside a table ("K1 · Use").
    own_label: (
        str  # In a table: what the product calls the field itself, "" if nothing.
    )
    kind: Literal[
        "choice",
        "number",
        "text",
        "check",
        "info",
        "heading",
        "note",
        "error",
        "ruler",
        "unsupported",
    ]
    value: str
    shown: str
    changed: bool  # Not the product's default.
    # The default as shown; "" while the value is the default, and for a choice whose
    # default is none of the choices.
    default: str
    editable: bool
    choices: list[Choice]
    minimum: float | None
    maximum: float | None
    step: float | None  # What one step up or down adds; other values are allowed.
    decimal: bool  # Whether a number may have a fraction.
    radio: bool  # The product shows the choices side by side.
    slider: bool
    unit: str
    indent: int  # 0 to 3
    cell: Cell | None
    help: str  # Key of its help text, "" without one.


class TableRow(TypedDict):
    number: int
    label: str


class Table(TypedDict):
    # Column headings, some may be "". An empty list: no table to look at, each row is one line of
    # the form with several fields, its label in front.
    columns: list[str]
    rows: list[TableRow]


class ParameterView(TypedDict):
    revision: int
    page: str
    parameters: list[Parameter]
    tables: list[Table]
    help: str  # Key of the page's own help text, "" without one.
    # Whether the manufacturer ships help texts for this device. "missing": the product names them,
    # but its file is not in the catalog.
    device_help: Literal["available", "none", "missing"]


class HelpText(TypedDict):
    text: str  # Markdown as the manufacturer wrote it.


class FoundParameter(TypedDict):
    page: str
    ref_id: str
    label: str
    path: list[str]  # Labels of its page and the pages above.


class ParameterEdit(TypedDict):
    revision: int
    ref_id: str
    value: str
    # False: refused with code "loses_links" when links would go; the text names them.
    confirm_lost_links: bool


class GroupAddress(TypedDict):
    id: int
    address: str
    name: str
    dpt: str | None
    range: list[str]  # Names of its main and middle group.
    links: int


class Participant(TypedDict):
    object_id: int | None  # None: no group object, such as Home Assistant.
    device_id: int | None
    device: str
    space: str
    label: str
    role: Role
    sends: bool
    receives: bool  # Whether it can; one that does neither is only linked.
    interface: NotRequired[bool]  # A bus interface, only entered for KNX Data Secure.


class AddressRemoval(TypedDict):
    revision: int
    ids: list[int]


class ListedAddress(GroupAddress):
    uses: list[str]  # Uses and markings beyond group object links.
    # Participants api/points does not have: other programs, functions of the building and
    # devices whose product data is missing.
    unlisted: list[Participant]
    range_id: int | None  # The group it is in, None without one.


class GroupRange(TypedDict):
    """A main or middle group, each after the one it is in."""

    id: int
    address: str  # "1/0", empty with free addresses.
    name: str  # With the groups above it, "Lights / Ground floor".
    label: str  # Its own name, "Ground floor".
    parent_id: int | None
    leaf: bool  # Addresses are created in the lowest level only.


class GroupAddressView(Described):
    range_ids: list[int]
    uses: list[str]
    revision: int
    address: GroupAddress
    participants: list[Participant]


class Hit(TypedDict):
    kind: Literal["space", "device", "point", "parameter", "group_address"]
    id: str
    title: str
    context: str
    exact: bool


class Candidate(TypedDict):
    object_id: int
    fit: Fit
    reason: str  # Why it does not simply fit, ready to show.


class CandidateRequest(TypedDict):
    """What fits all of these sources, all of these targets, or a group address."""

    sources: NotRequired[list[int]]
    targets: NotRequired[list[int]]
    group_address_id: NotRequired[int]


class AddressCandidate(TypedDict):
    """How the objects that are not on the address yet suit it, the worst of them."""

    group_address_id: int
    fit: Fit
    reason: str


class LinkTarget(TypedDict):
    kind: Literal["suggest", "existing", "new"]
    # "suggest": a new address in this group range instead of the automatic choice.
    range_id: NotRequired[int]
    # "suggest": a new address even where one could be shared.
    fresh: NotRequired[bool]
    group_address_id: NotRequired[int]
    address: NotRequired[str]
    name: NotRequired[str]


class LinkRequest(TypedDict):
    revision: int
    # "pairs": sources[i] with targets[i], one address each. "shared": all on one address.
    mode: Literal["pairs", "shared"]
    # Object ids. One side may be empty with "shared": these objects then join the address by
    # themselves, and "suggest" makes a new one.
    sources: list[int]
    targets: list[int]
    # One per pair, or a single one for "shared".
    addresses: list[LinkTarget]


class ObjectLink(TypedDict):
    object_id: int
    group_address_id: int


class RemovalRequest(TypedDict):
    revision: int
    links: list[ObjectLink]


class Note(TypedDict):
    severity: Severity
    text: str
    about: NotRequired[
        list[str]
    ]  # The objects it is about; the text does not name them.


class PreviewRow(TypedDict):
    group_address_id: int | None  # None: made by this change.
    address: str
    reason: str  # Why this address, one sentence ready to show.
    request: int | None  # Index in LinkRequest.addresses; None: only affected.
    range_id: int | None  # The group range a new address is in, None without one.
    name: str
    dpt: str | None
    added: list[Participant]
    removed: list[Participant]
    others: list[Participant]  # Already on the address, and so affected.
    notes: list[Note]


class NewAddress(TypedDict):
    address: str
    name: str
    reason: str


class AddressChoice(TypedDict):
    """Several addresses are possible, so the person decides. Each has a row of its own."""

    request: int  # Index in LinkRequest.addresses.
    reason: str  # Why it has to be decided, ready to show.
    group_address_ids: list[int]
    new: (
        NewAddress | None
    )  # What "suggest" with "fresh" would make; None: no free address.


class LinkPreview(TypedDict):
    revision: int
    token: str | None  # For api/links/apply; None when an error note forbids it.
    rows: list[PreviewRow]
    choices: list[AddressChoice]  # Not empty: no token until they are made.
    unpaired: list[int]  # Object ids left over with lists of different length.
    notes: list[Note]


class Details(TypedDict):
    """Changes the keys present, all in one undo step; refused when nothing changes."""

    revision: int
    kind: DetailsKind
    id: int
    name: NotRequired[str]
    description: NotRequired[str]
    comment: NotRequired[str]  # Plain text; replaces the formatting when it differs.
    space_type: NotRequired["SpaceType"]
    parent_id: NotRequired[int]
    space_id: NotRequired[int | None]  # Only for a device; None: into no space.


class EditResult(TypedDict):
    revision: int
    step: str  # Name of the undo step.
    notes: list[Note]


class Finding(TypedDict):
    pending: NotRequired[bool]
    severity: Severity
    text: str
    device_id: int | None
    group_address_id: int | None


type OpeningStep = Literal["open", "copy", "import", "devices"]


class Event(TypedDict):
    step: NotRequired[OpeningStep]
    done: NotRequired[int]
    total: NotRequired[int]
    kind: Literal["files", "changed", "busy", "message", "closed"]
    revision: int
    text: NotRequired[str]


type SpaceType = Literal[
    "Building",
    "BuildingPart",
    "Floor",
    "Stairway",
    "Room",
    "Corridor",
    "DistributionBoard",
]


class SpaceCreation(TypedDict):
    revision: int
    parent_id: int | None
    type: SpaceType
    name: str  # Empty for the default name.


class SpaceCreated(EditResult):
    space_id: int


class DeviceRemoval(TypedDict):
    revision: int
    confirm_lost_key: bool  # False: 422 "loses_key" if a loaded key would go.


class DeviceCopy(TypedDict):
    revision: int
    count: int  # 1 to 20
    include_links: bool


class AddedResult(EditResult):
    device_ids: list[int]  # In the order they were added.


class ProductRef(TypedDict):
    product_ref_id: str
    hardware2program_ref_id: str  # Both together name one application version.


class CatalogProduct(ProductRef):
    name: str
    main_name: str
    order_number: str
    manufacturer_id: str
    manufacturer: str
    version: str
    has_application: bool


class CatalogPage(TypedDict):
    products: list[CatalogProduct]
    total: int  # All hits before the limit.
    catalog_size: int
    manufacturers: list[Choice]  # The entire local catalog.


class CatalogResult(TypedDict):
    products: list[CatalogProduct]  # Including versions already present.
    new: int
    failed_manufacturers: int
    refreshed: bool


class CatalogJob(TypedDict):
    id: int
    kind: Literal["import", "index", "download"]
    state: Literal["running", "done", "cancelled", "failed"]
    label: str
    phase: str
    done: int
    total: int  # Zero while unknown.
    can_cancel: bool
    error: str
    result: CatalogResult | None


class PlacementRequest(ProductRef):
    space_id: int | None


class LineChoice(TypedDict):
    segment_id: int
    label: str
    prefix: str
    next_number: int | None
    refusal: str


class Placement(TypedDict):
    revision: int
    product: CatalogProduct
    lines: list[LineChoice]
    automatic: int | None
    secure: Literal["no", "yes", "no_password"]


class NewDevice(ProductRef):
    revision: int
    count: int
    space_id: int | None
    segment_id: int | None
    name: str
    number: NotRequired[int]


class OnlineStatus(TypedDict):
    manufacturers: int
    products: int
    fetched_at: str | None
    remaining: int


class OnlineProduct(TypedDict):
    id: str
    name: str
    order_number: str
    manufacturer: str
    version: str
    application: str
    blocked: str
    local: CatalogProduct | None


class OnlinePage(TypedDict):
    products: list[OnlineProduct]
    total: int
    hidden: int


class SameDevice(TypedDict):
    id: int
    name: str
    room: str
    address: str
    problem: str


class SameRow(TypedDict):
    page: str
    field: Parameter
    values: list[str | None]
    shown: list[str | None]
    editable: list[bool]


class SameView(TypedDict):
    other_versions: list[str]
    revision: int
    devices: list[SameDevice]
    rows: list[SameRow]


class SameEdit(ParameterEdit):
    targets: list[int]


class SameCopy(TypedDict):
    revision: int
    targets: list[int]
    refs: list[str]


class SameChange(TypedDict):
    id: int
    changes: list[list[str]]
    lost: list[str]
    refused: list[str]


class SamePreview(TypedDict):
    devices: list[SameChange]
    token: str | None
