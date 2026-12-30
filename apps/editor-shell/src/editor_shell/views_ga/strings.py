from editor_gui.plugins.project.strings import ProjectStrings
from editor_shell.strings import _

from xknxeditor.app.plugins.project.messages import ProjectMessages


class AddressStrings(ProjectStrings, ProjectMessages):
    @property
    def RENAME_EMPTY(self) -> str:
        return _("The name cannot be empty")

    @property
    def GA_CHECK_OK(self) -> str:
        return _("The group address is valid.")

    @property
    def GA_CHECK_STYLE_FORBIDS(self) -> str:
        return _("The address format does not match the project's group address style.")

    @property
    def GA_TREE_CLEAR(self) -> str:
        return _("Clear Filter")

    @property
    def GA_TREE_FILTER(self) -> str:
        return _("Filter addresses…")

    @property
    def GA_TREE_EXPANSION(self) -> str:
        return _("Group Address Tree Expansion")

    @property
    def GA_TREE_EXPANSION_COLLAPSED(self) -> str:
        return _("Collapsed")

    @property
    def GA_TREE_EXPANSION_MAIN(self) -> str:
        return _("Main groups expanded")

    @property
    def GA_TREE_EXPANSION_ALL(self) -> str:
        return _("All expanded")

    @property
    def GA_TREE_EXPAND_ALL(self) -> str:
        return _("Expand All")

    @property
    def GA_TREE_COLLAPSE_ALL(self) -> str:
        return _("Collapse All")

    @property
    def GA_TREE_RENAME(self) -> str:
        return _("Rename")

    @property
    def GA_TREE_COPY_TO(self) -> str:
        return _("Copy To…")

    @property
    def GA_TREE_UNLINKED(self) -> str:
        return _("Unlinked group address")

    @property
    def GA_TREE_EMPTY(self) -> str:
        return _("This project has no group addresses.")

    @property
    def GA_TREE_CHANGE_ADDRESS(self) -> str:
        return _("Change Address…")

    @property
    def GA_TREE_DELETE(self) -> str:
        return _("Delete…")

    @property
    def GA_TREE_LAST(self) -> str:
        return _("End Address")

    @property
    def GA_TREE_CREATE(self) -> str:
        return _("Create {address}")

    @property
    def GA_TREE_CREATE_MIDDLE(self) -> str:
        return _("Create Middle Group and Move")

    @property
    def GA_TREE_DELETE_CONFIRM(self) -> str:
        return _("Delete this group address? This can be undone.")

    @property
    def GA_DETAIL_CHANGE(self) -> str:
        return _("Change")

    @property
    def GA_DETAIL_APPLY(self) -> str:
        return _("Change Address")

    @property
    def GA_DETAIL_CREATE_MIDDLE(self) -> str:
        return _("Create Middle Group {address} and Move")

    @property
    def GA_DETAIL_NEW_ADDRESS(self) -> str:
        return _("New Address")

    @property
    def GA_DETAIL_CURRENT_ADDRESS(self) -> str:
        return _("This is the current address.")

    @property
    def GA_DETAIL_LINKS(self) -> str:
        return _("Linked Group Objects")

    @property
    def GA_DETAIL_FLAGS(self) -> str:
        return _("Flags")

    @property
    def GA_DETAIL_NO_LINKS(self) -> str:
        return _("No group objects are linked to this address.")

    @property
    def GA_LINK_PICKER(self) -> str:
        return _("Link Object…")

    @property
    def GA_LINK_CONFIRM(self) -> str:
        return _("Link Object")

    @property
    def GA_LINK_SEARCH(self) -> str:
        return _("Filter group objects…")

    @property
    def GA_LINK_NO_MATCH(self) -> str:
        return _("No available group objects match the filter.")

    @property
    def GA_LINK_OPEN_DEVICE(self) -> str:
        return _("Open Device")

    @property
    def GA_LINK_ALREADY(self) -> str:
        return _("Already linked")

    @property
    def GA_LINK_ADOPTS(self) -> str:
        return _("The address will take the object's type {dpt}")

    @property
    def GA_LINK_MISMATCH(self) -> str:
        return _("Object is {object_dpt}, address is {address_dpt}")

    @property
    def GA_LINK_SIZE(self) -> str:
        return _("The payload sizes differ.")

    @property
    def GA_LINK_MIDDLE(self) -> str:
        return _("Most typed addresses in this middle group use {dpt}")

    @property
    def GA_LINK_PARTICIPANTS(self) -> str:
        return _("Also linked:")

    def GA_LINK_MORE(self, count: int) -> str:
        return _.plural("and {count} more object", "and {count} more objects", count)

    @property
    def GA_LINK_SUCCESS(self) -> str:
        return _("{address} linked to {device}: {object}")

    @property
    def GA_DETAIL_RANGE(self) -> str:
        return _("Address Range")

    @property
    def GA_DETAIL_CONTAINS(self) -> str:
        return _("Contains")

    @property
    def GA_DETAIL_MIDDLE_GROUPS(self) -> str:
        return _("Middle Groups")

    @property
    def GA_DETAIL_GROUP_RANGES(self) -> str:
        return _("Group Ranges")

    @property
    def GA_DETAIL_LINKED(self) -> str:
        return _("Linked")

    @property
    def GA_DETAIL_ADD_ADDRESS(self) -> str:
        return _("New Group Address")

    @property
    def GA_DETAIL_ADD_MIDDLE(self) -> str:
        return _("New Middle Group")

    @property
    def GA_DETAIL_FULL_ADDRESS(self) -> str:
        return _("All group addresses in this range are in use.")

    @property
    def GA_DETAIL_FULL_MIDDLE(self) -> str:
        return _("All middle group numbers are in use.")

    @property
    def GA_DETAIL_EMPTY_ADDRESS(self) -> str:
        return _("No group addresses yet.")

    @property
    def GA_DETAIL_EMPTY_MIDDLE(self) -> str:
        return _("No middle groups yet.")

    @property
    def GA_DETAIL_CREATE_FAILED(self) -> str:
        return _(
            "The number is no longer available. Start again to use the next free number."
        )

    @property
    def GA_DETAIL_UNDO_DELETE(self) -> str:
        return _("You can undo the deletion in History.")

    @property
    def GA_DETAIL_DELETE_CASCADE(self) -> str:
        return _(
            "This deletes the group, all groups and addresses it contains, and their links."
        )

    def GA_DETAIL_ADDRESS_COUNT(self, count: int) -> str:
        return _.plural("{count} group address", "{count} group addresses", count)

    def GA_DETAIL_MIDDLE_COUNT(self, count: int) -> str:
        return _.plural("{count} middle group", "{count} middle groups", count)

    def GA_DETAIL_RANGE_COUNT(self, count: int) -> str:
        return _.plural("{count} group range", "{count} group ranges", count)

    def GA_DETAIL_LINK_COUNT(self, count: int) -> str:
        return _.plural(
            "{count} group object link", "{count} group object links", count
        )

    @property
    def GA_CHECK_FORMAT(self) -> str:
        return _("The group address format is invalid.")

    @property
    def GA_CHECK_OUT_OF_RANGE(self) -> str:
        return _("The group address is out of range.")

    @property
    def GA_CHECK_IN_USE(self) -> str:
        return _("The group address is already in use.")

    @property
    def GA_CHECK_NO_MAIN_GROUP(self) -> str:
        return _("The main group does not exist.")

    @property
    def LINK_DROP_PROJECT_CHANGED(self) -> str:
        return _("The project changed during the drag")


S = AddressStrings()
