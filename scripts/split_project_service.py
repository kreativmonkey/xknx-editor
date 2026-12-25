"""Reproduce the move from the original service.py with uv run scripts/split_project_service.py."""

import ast
import re
import subprocess
from collections import Counter
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from textwrap import indent

PROJECT = Path("apps/editor-gui/src/editor_gui/plugins/project")
SERVICE = PROJECT / "service.py"
OUTPUT = PROJECT / "service_mixins"
PACKAGE = "editor_gui.plugins.project.service_mixins"
FIRST = {
    "carel": "CarelMixin",
    "dali": "DaliMixin",
    "mdt": "MdtMixin",
    "smarttouch": "SmartTouchMixin",
}

SECOND = {
    "plugin_config": "PluginConfigMixin",
    "product_data": "ProductDataMixin",
    "app_change": "AppChangeMixin",
    "carry_over": "CarryOverMixin",
    "plugin_copy": "PluginCopyMixin",
    "downloads": "DownloadsMixin",
}

# Move names between groups to change ownership. Properties include both accessors.
MEMBERS: dict[str, Sequence[str]] = {
    "plugin_copy": """
        _binary_entries plugin_data _object_roles own_object_settings _changeable
        own_settings_for keep_own_object_settings copy_plugin_data _data_for copy_plugin_groups
    """.split(),  # noqa: SIM905
    "carry_over": """
        _device_row object_settings apply_object_settings _set_object
        _set_plugin_object _set_object_texts _set_object_fields set_acknowledged
        device_place _not_taken_over _hidden_links take_over_place _take_over_ip
        copied_data _copied_ip_config _used_ip_addresses new_ip_addresses tell_not_copied
    """.split(),  # noqa: SIM905
    "functions": [
        "function_search_stamp",
        "capture_function_search",
        "take_function_candidates",
        "report_function_search_failed",
        "function_candidates",
        "_read_channels",
        "preview_function",
        "accept_function_candidates",
    ],
    "carel": """
        is_carel _carel_device _carel_plan carel
        _carel_change _carel_links _carel_object_state _carel_set_flags
        _carel_set_priority _carel_set_type _carel_set_links _carel_confirm
        carel_import carel_add carel_delete carel_restore_types
        carel_set_knx_type carel_set carel_set_general carel_set_table
        carel_set_entry carel_values carel_object_settings keep_resized_objects
        apply_carel_objects carel_object_roles
    """.split(),  # noqa: SIM905
    "service": """
        __init__ set_programming_guard programming_conflict _edit_blocked
        _step_conflict _devices_conflict _checked_steps _step_blocked _refuse_edit
        commissioning_conflict _address_change_blocked group_address_conflict
        _object_blocked _link_blocked _address_blocked _range_blocked
        _topology_blocked _segment_settings_blocked _routing_conflict
        _certificate_conflict _code_page_conflict _history_blocked set_logger
        subscribe _emit reading loading io_lock is_open pid generation download_generation
        path file_in_place read_only_notice working_path mirroring_active mirror_home
        location_needs_local_copy is_on_network_drive is_open_at copy_to _named_file unwritable_notice why_not_opened can_open _NETWORK_FS _needs_mirror _is_network_fs
        _is_network_fs_windows _is_network_fs_darwin _is_network_fs_linux _mirror_dir
        _mirror_path _copy_atomic _local_copy _working_for _as_opened
        _make_room _notice_kept notices take_notices _write_back
        _store_open_edits _teardown_current _remove_project_file new
        _untitled_dir is_untitled new_untitled save_as open open_model_snapshot
        close_model_snapshot model_catalog_stamp capture_model_snapshot
        model_export_cache store_model_export_cache prepare_views import_knxproj _place_import _undo_import _reopen
        is_ga_export import_ga_export export_ga_export export_ga_csv _log_left_out close state_key
        ensure_guid replace_with _device_identity _select_same_device _reset _read_code_page project_code_page
        set_project_code_page _bump _refresh_device _shown_in_editor calculated_devices calculate_first _keep_rejected_inputs _prepare_calculation
        _calculate_anew _store_calculated take_calculated_values revision
        _resolve_app _products_for_security _load_ahead_anew load_applications_ahead _configuration_apps _requires_download_plugin
        _factory_image_source _second_application_source plugin_baggage_source
        _build_device _application_source _stored_snapshot _store_snapshots
        _restore_device _recheck _recheck_devices _note_senders take_rechecked_devices
        _evaluate_device _device_inputs _without_application
        _build_device_without_application _reuse_device devices unloaded_devices
        application_ready _load_application find_device_by_node_id device_app_version
        device_product find_device_by_address selected_device _forget_replaced request_group_object requested_group_object group_object_shown request_building_element take_requested_building_element focus_buildings take_focus_buildings selected_device
        set_resident_devices _note_dynamic_ui_use release_unused_dynamic_ui
        selected_node_ids set_multi_selection request_group_address
        take_requested_group_address focus_editor take_focus_editor
        focus_group_addresses take_focus_group_addresses show_in_bus_diagram
        take_focus_bus_diagram take_bus_diagram_request add_devices_to
        add_devices_into device_target device_target_space device_target_space take_focus_catalog
        device_target_segment device_target_segment segment_choices _installation
        _default_device_segment_id _ensure_topology_cache group_address_dpt group_address_link_count _edit_group_addresses move_group_addresses _addresses_directly_in remove_group_addresses set_group_addresses_dpt remove_links _link_text set_com_object_flags set_com_object_priorities _clear_priority _stored_objects _change_objects sending_can_be_chosen group_addresses_without_link group_address_uses _uses_with home_assistant_uses get_areas get_lines
        group_addresses _grouped_addresses get_group_address group_address_ids
        has_group_address get_assignments_for_ga device_links
        get_links_for_com_object group_address_names expected_group_addresses
        group_communication_for group_links_for _filter_table_for
        _routed_group_addresses_for _coupler_node_ids is_coupler coupler_filter_table
        couplers_without_filter_table _coupler_sides _coupled_segment _powerline_communication
        com_object_acknowledges set_com_object_acknowledgement _group_security
        _objects_by_id com_object_requires_security _security_tables_overflow _new_place_refused
        noticing_outgrown _outgrown_since _outgrown_now _outgrown_notice set_tool_key_unconfirmed noticing_unsecured data_secure_stamp _noticing_unsecured_once _unsecured_since history_needs_password _unsecured_notice _group_place_full loaded_key_ids _place_full _refused_for _make_secured _interface_would_unsecure secure_tunnelling_impact
        _bus_interface_names _repair_bus_interfaces _complete_ip_secrets
        _device_without_room _tables_full _tables_full_reason _copies_full_reason
        _link_would_unsecure _tunnel_senders _com_object_can_send download_tool_key
        download_disables_security secure_commissioning secure_device_ids
        secure_commissioning_of secure_commissioning_impact set_secure_commissioning
        ip_secure_device secure_tunnels secure_backbone access_key data_secure_tables
        secure_group_sender group_address_security export_keyring
        _project_name_for_keyring ip_secure_settings _read_ip_secure_settings
        set_ip_secure_settings _ip_secure_application _ensure_ip_secrets
        backbone_security set_backbone_security device_certificate_list
        _device_serial remove_device_certificate security_proxy_coupler
        _security_proxy_coupler unicast_broadcast_blocking
        set_unicast_broadcast_blocking device_binary_data _set_native_objects_fields _refuse_lost_links _plugin_read plugin_mapping
        plugin_sections plugin_capabilities setup_plugin edit_plugin_parameter
        export_insta_dgwd import_insta_dgwd import_plugin_config export_plugin_config
        import_plugin_project export_plugin_project edit_plugin_actions edit_rcp
        rcp_panel export_plugin_image refresh_plugin_product_data rcp_link_check
        import_stored_plugin_config _configure_plugin _link_address_ids
        prepared_download preview_plugin triton_device_type triton_default_blob
        setup_triton_display export_triton_prj apply_triton_prj_to_device
        import_triton_prj download_routing_blocking _security_proxy
        record_factory_reset record_master_reset record_secure_download
        set_tool_key_loaded add_device_certificate _coupler_pass_through
        coupler_routing _routed_counts _count_routed _all_device_group_addresses bus_interfaces group_range_address_ids
        change_bus_interface_group_addresses has_link _stored_links _pass_through_of
        get_group_range_tree buildings_view get_space_tree model_source
        model_source_as_exported get_project_metadata compare_projects
        resolve_application _device_differences set_project_name set_project_password
        project_password needs_password_setup reveal project_needs_password
        device_keys device_certificate_state has_project_log get_project_traces
        get_import_notes next_free_group_address manufacturer_help get_device_info
        ip_settings _tool_sets_ip multicast_address_devices latency_devices backbone_key_devices
        _secured_ip_devices _takes_ip_secure_settings _is_ip_device_on_line _routing_key
        routers_without_secured_routing _read_ip_settings set_ip_settings fixed_ip_configs ip_download_config
        pending_downloads _unloaded_parts pending_download_text
        _filter_table_digests _outdated_couplers _writes_filter_table
        _couplers_of_unloaded_devices _note_loaded_filter_tables couplers_needing_download
        download_parts download_ip_config download_ip_secure ip_secure_config
        record_ip_secure_download record_download record_interrupted_download _is_another_device
        set_device_commissioning _serial_to_complete serial_to_find_ip record_found_ip program_refs
        module_arguments product_data_in_use group_object_trees export_inputs _committed_device
        _export_tree_rows _retain_tree_evaluator missing_program_refs
        refresh_catalog_resolution forget_deleted_product
        count_devices_losing_product analyse_compaction _import_product_data _note_unreadable_products
        _parsing_products_ahead _sync_product_data _product_job _product_rows _run_product_sync
        take_product_data _store_product_data _finish_product_data compact
        _device_program _changed_bus_interfaces application_change_targets _application_change_targets
        application_change_loss local_update_target _local_update_target _device_read
        newer_application_version update_application _update_application
        _updated_binary_data change_application _change_application
        find_or_create_segment_for_address _device_media _initial_rows
        _initial_device add_same_devices _segment_for_new_device _line_full add_device set_param set_param_in_channels
        _submit_input edit_param_in_channels _edit_peers_together _shows_parameter _retry_rejected_inputs
        _forget_rejected_inputs _forget_replaced_inputs param_error edit_params
        recalculate_params parameter_driven_com_objects persist_script_changes
        finish_script_changes commit_param_changes _persist_param_changes
        _removed_links collect_removed_links refuse_removed_links _links_as_shown _report_removed_links _log_param_tree _com_object_changes _com_object_target
        set_param_on_matching set_param_on_selected set_device_name
        set_device_description set_device_text remove_device clone_device
        _segment_for_copy _segment_or_main
        copy_device_config paste_device_config _capture_links _apply_links
        replace_com_object_links _apply_params set_device_individual_address _only_renumbers _address_refusal
        next_free_device_number additional_address_count get_device_infos additional_addresses
        additional_addresses_in_use assign_additional_addresses set_additional_address
        set_additional_address_name set_additional_address_description
        _device_history_name set_flag set_com_object_datapoint_type
        set_com_object_priority _set_native_object_fields set_com_object_description
        _find_com_object_row create_area new_line_media remove_area rename_area
        create_line remove_line rename_line device_segments device_rf_domain_address
        route_couplers _rf_capabilities rf_device_modes device_ip_domain_address
        serial_number_known _line_of_segment _device_address find_line find_segment
        add_segment remove_segment rename_segment set_line_medium _device_roles
        _line_couplers bus_loads _hardware bus_load_texts device_bus_current_text
        _line_names set_segment_medium segment_medium _coupler_device _coupler_of
        move_line move_segment check_device_medium _check_line_medium unlink_device
        park_device placement_rules _coupler_medium _can_feed_segment _placed_as_coupler _needs_filter_table _repeats_line
        _starts_at_zero _copy_starts_at_zero takes_coupler_address device_lines parked_address move_device_to_segment
        group_address_style create_group_address create_group_address_value
        rename_group_address set_group_address_address move_group_address
        _place_group_address move_group_range set_group_address_dpt set_element_dpt
        set_group_address_security set_group_range_security set_group_address_central
        set_group_address_written_by_another_program
        set_group_range_written_by_another_program
        set_element_written_by_another_program set_element_security
        remove_group_address create_group_range create_group_address_in
        create_free_group_range rename_group_range import_group_addresses
        remove_group_range _native_group_edit link_com_object_to_ga
        _object_history_target_of _com_object_dpt_token _dpt_to_derive_on_link
        set_com_object_sending _plugin_decides_sending
        unlink_com_object_from_ga create_function remove_function move_function
        rename_function set_function_type add_function_group_address
        remove_function_group_address get_unassigned_devices create_space
        rename_space selected_space_id selected_space_id selected_element
        selected_topology select_element _main_line find_topology _backbone_details
        backbone_bus_connection set_backbone_bus_connection
        set_element_backbone_security set_ip_routing _element_segment
        set_element_domain_address _refused_segment_media element_details
        rename_element set_element_description set_element_medium set_element_address
        set_topology_description set_topology_address comment_target
        select_comment_target comment set_comment completion_status
        set_completion_status find_space find_function set_space_number
        set_space_description set_space_usage current_line line_choices
        set_space_default_line move_space remove_space get_space_devices
        get_trade_tree find_trade create_trade set_trade_field move_trade
        remove_trade add_trade_device remove_trade_device set_device_space undo redo
        _refresh_after_history _devices_kept can_undo can_redo cursor
        require_unchanged keep_used_addresses rollback_on_error whole_copy one_undo_step _paster paste paste_exists _has_product_data extended_copy_preview
        extended_copy _copy_targets _copy_range_levels extended_copy_sources extended_copy_targets extended_copy_level
        move_pasted _move_to _line_of_target _move_device_to paste_names
        paste_target_name _paste_device jump_to history _read_history edits
        edited_since_open test_programming_refusal _concerns
    """.split(),  # noqa: SIM905
    "dali": """
        persist_dali_backup edit_dali_backup _persist_dali_backup edit_e64pro
        import_e64pro apply_e64pro_readback _persist_e64pro export_e64pro
        store_dali_report dali_report persist_device_blob
    """.split(),  # noqa: SIM905
    "mdt": """
        _mdt_firmware_catalog _mdt_names_other_product has_mdt_firmware prepare_mdt_firmware_read apply_mdt_firmware_read
        mdt_firmware_catalog import_mdt_firmware_catalog _mdt_firmware_releases
        mdt_firmware mdt_dca_profile mdt_symbols recover_mdt_dca prepare_mdt_symbol_read
        apply_mdt_symbol_read _mdt_symbols _mdt_symbol_library
        import_mdt_default_library restore_mdt_symbol set_mdt_symbol
        set_mdt_symbol_library mdt_symbol_payload load_mdt_default_symbols
        import_mdt_symbol_library export_mdt_symbol_library _mdt_layout mdt_layout
        set_mdt_layout _mdt_visucontrol_device export_mdt_visucontrol
        import_mdt_visucontrol _mdt_datapoint_sizes
    """.split(),  # noqa: SIM905
    "smarttouch": """
        is_smarttouch _smarttouch smarttouch _apply_smarttouch _add_smarttouch
        smarttouch_add_main_homepage smarttouch_add_page smarttouch_add_floor
        smarttouch_add_room smarttouch_add_control smarttouch_add_function
        smarttouch_add_alarm smarttouch_add_logic_function smarttouch_add_scene_actuator
        smarttouch_rename smarttouch_move smarttouch_move_control
        smarttouch_resize_control smarttouch_delete smarttouch_set_mounting
        smarttouch_set_alarms_enabled smarttouch_set_parameter
        smarttouch_item_parameters smarttouch_channel_parameters _smarttouch_live
        _smarttouch_navigation _read_smarttouch_navigation _smarttouch_favourites
        _store_smarttouch_navigation _smarttouch_unlink _smarttouch_group_objects
        smarttouch_export_project smarttouch_import_project _smarttouch_assign
        smarttouch_pid smarttouch_clear_all smarttouch_repair smarttouch_paste
        _smarttouch_favourite _set_smarttouch_favourites smarttouch_favourite_name
        smarttouch_add_favourite smarttouch_rename_favourite smarttouch_delete_favourite
        smarttouch_place_favourite smarttouch_building_structure
        smarttouch_import_building _smarttouch_blob _synced_binary_data sync_binary_data
    """.split(),  # noqa: SIM905
}
HELPERS = {
    "__init__": ["ParamMode"],
    "smarttouch": ["_STPL_FLAGS", "_check_smarttouch_name", "_navigation_with"],
}
SECOND_HELPERS = {
    "plugin_config": ["MissingGroupAddresses", "_qualified_com_object_ref"],
    "product_data": [
        "BuildCancelled",
        "_COLUMN_KEYS",
        "_row_values",
        "_device_source_key",
        "_ProductJob",
    ],
    "app_change": ["UpdateApplicationResult"],
    "carry_over": [],
    "plugin_copy": [],
    "downloads": [
        "_ALL_LOADED",
        "_COMMISSIONING_BY_SCOPE",
        "_parse_individual_address",
        "IpSettings",
        "tunnelling_users",
        "ip_secure_users",
        "_secured_families",
        "_bus_interfaces",
        "_app_bus_interfaces",
        "_tunnelling_interfaces",
        "_int_or",
        "_float_or",
    ],
}
SECOND_MEMBERS: dict[str, list[str]] = {}
for group, first, last in (
    ("plugin_config", "device_binary_data", "import_triton_prj"),
    ("product_data", "module_arguments", "compact"),
    ("app_change", "_device_program", "_change_application"),
    ("downloads", "ip_settings", "program_refs"),
):
    names = MEMBERS["service"]
    SECOND_MEMBERS[group] = list(names[names.index(first) : names.index(last) + 1])
for kept in ("_committed_device", "_export_tree_rows", "_retain_tree_evaluator"):
    SECOND_MEMBERS["product_data"].remove(kept)


def exports(group: str) -> list[str]:
    local = {"_COLUMN_KEYS", "_row_values", "_float_or", "_COMMISSIONING_BY_SCOPE"}
    return [key for key in SECOND_HELPERS[group] if key not in local]


def manifest(
    second: bool,
) -> tuple[dict[str, str], dict[str, Sequence[str]], dict[str, list[str]]]:
    if not second:
        return FIRST, MEMBERS, HELPERS
    moved = {key for names in SECOND_MEMBERS.values() for key in names}
    remaining = [key for key in MEMBERS["service"] if key not in moved]
    return (
        FIRST | SECOND,
        MEMBERS | SECOND_MEMBERS | {"service": remaining},
        SECOND_HELPERS,
    )


INFERRED = {
    "_model_snapshot": "bool",
    "_generation": "int",
    "_download_generation": "int",
    "_read_only": "bool",
    "_recheck_lock": "threading.Lock",
    "_recheck_generation": "int",
    "_calculated_stored": "int",
    "_co_reconcile_enabled": "bool",
    "_tables_checked_later": "bool",
    "_noticing_unsecured": "bool",
    "_noticing_outgrown": "bool",
    "_device_loader": "DeviceLoader",
    "_ahead_generation": "int",
    "_sender_changes": "int",
    "_applications_ahead": "ApplicationsAhead",
    "_told_unwritable": "bool",
    "_secured_before_step": "set[int] | None",
    "_opened_history": "_History",
    "_refuse_removed_links": "bool",
    "dali_lamps": "LampNumbers",
    "_calculated_lock": "threading.Lock",
    "_loading_lock": "threading.Lock",
    "_load_generation": "int",
    "_catalog": "CatalogService",
    "_product_lock": "threading.Lock",
    "_product_running": "bool",
    "_product_again": "bool",
    "_unavailable_generation": "int",
    "_io_lock": "threading.RLock",
    "_svc": "_ProjectService",
    "_navigation": "_NavigationState",
    "_dynui_keep": "int",
}


def name(node: ast.stmt) -> str:
    if isinstance(node, ast.TypeAlias):
        return ast.unparse(node.name)
    if isinstance(node, ast.AnnAssign):
        return ast.unparse(node.target)
    if isinstance(node, ast.Assign):
        return ast.unparse(node.targets[0])
    assert isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    return node.name


def declarations(cls: ast.ClassDef, owners: dict[str, str]) -> str:
    shared = {
        ref.attr
        for method in cls.body
        for ref in ast.walk(method)
        if isinstance(ref, ast.Attribute)
        and isinstance(ref.value, ast.Name)
        and ref.value.id == "self"
        and owners.get(ref.attr, "service") != owners[name(method)]
    }
    # _ProductSecurity uses Declared once the device methods move.
    if "devices" in owners.values():
        shared.add("_ip_secure_application")
    fields = dict(INFERRED)
    for node in ast.walk(cls.body[0]):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Attribute):
            fields[node.target.attr] = ast.unparse(node.annotation)
    items: list[str] = []
    for key in sorted(shared - owners.keys()):
        if key == "_tables_checked_later":
            items.append(
                "# Whether the edits made now are checked together (see ``ProjectService.whole_copy``)."
            )
        items.append(f"{key}: {fields[key]}")
    for method in cls.body:
        if name(method) in shared:
            assert isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
            method.body = [ast.Expr(ast.Constant(...))]
            items.append(ast.unparse(method))
    return "class Declared:\n    if TYPE_CHECKING:\n" + indent(
        "\n".join(items), "        "
    )


THIRD = {"security": "SecurityMixin", "project_info": "ProjectInfoMixin"}
RULES = SECOND_HELPERS["downloads"][4:]
THIRD_HELPERS = {
    "security_rules": [
        *RULES,
        "_security_role_masks",
        "IpSecureInterface",
        "IpSecureSettings",
        "_ProductSecurity",
        "_secure_sender_score",
    ],
    "security": ["FACTORY_RESET", "_LOST_BY_RESET", "SecurityTablesFull"],
    "project_info": ["_INSTALLATION", "BuildingsView", "ProjectInfo", "ProjectTrace"],
}
THIRD_MEMBERS: dict[str, list[str]] = {}
for group, first, last in (
    ("security", "com_object_acknowledges", "set_unicast_broadcast_blocking"),
    ("security", "download_routing_blocking", "add_device_certificate"),
    ("security", "set_project_password", "device_certificate_state"),
    ("project_info", "get_group_range_tree", "set_project_name"),
    ("project_info", "has_project_log", "get_device_info"),
):
    names = MEMBERS["service"]
    THIRD_MEMBERS.setdefault(group, []).extend(
        names[names.index(first) : names.index(last) + 1]
    )


# Keep the call to _compute_device beside the shared device builder.
THIRD_MEMBERS["project_info"].remove("_device_differences")


def third_manifest() -> tuple[
    dict[str, str], dict[str, Sequence[str]], dict[str, list[str]]
]:
    mixins, members, _ = manifest(True)
    moved = {key for names in THIRD_MEMBERS.values() for key in names}
    return (
        mixins | THIRD,
        members
        | THIRD_MEMBERS
        | {"service": [k for k in members["service"] if k not in moved]},
        THIRD_HELPERS,
    )


FOURTH = {
    "group_links": "GroupLinksMixin",
    "functions": "FunctionsMixin",
    "topology": "TopologyMixin",
    "navigation": "NavigationMixin",
}
FOURTH_HELPERS = {
    "functions": [],
    "group_links": [
        "_three_level_address",
        "_parse_group_address",
        "_effective_flags",
        "GroupAddressInfo",
        "FilterTableEntry",
        "BusInterfaceInfo",
        "CouplerRouting",
        "SuggestedGroupAddresses",
        "CouplerFilterTable",
        "Assignment",
    ],
    "topology": [
        "additional_address_error_text",
        "line_display_name",
        "_Area",
        "_line_of",
        "_Segment",
        "_Line",
        "RouteCoupler",
        "_program_options",
    ],
    "navigation": ["_stored_kind", "_NavigationState"],
}
FOURTH_MEMBERS: dict[str, list[str]] = {}
for group, first, last in (
    ("group_links", "_ensure_topology_cache", "_powerline_communication"),
    ("group_links", "_coupler_pass_through", "_pass_through_of"),
    ("topology", "create_area", "move_device_to_segment"),
    ("navigation", "selected_device", "_default_device_segment_id"),
    ("navigation", "selected_space_id", "select_element"),
    ("navigation", "comment_target", "set_completion_status"),
):
    names = MEMBERS["service"]
    FOURTH_MEMBERS.setdefault(group, []).extend(
        names[names.index(first) : names.index(last) + 1]
    )


# Building _ProductSecurity requires the complete ProjectService.
FOURTH_MEMBERS["group_links"].remove("_grouped_addresses")


FOURTH_B = {
    "group_addresses": "GroupAddressesMixin",
    "com_objects": "ComObjectsMixin",
    "buildings": "BuildingsMixin",
}
FOURTH_B_HELPERS = {
    "group_addresses": ["_addresses_in", "_find_range"],
    "com_objects": [
        "_FLAG_COLUMNS",
        "_co_instance_ref_from_row",
        "object_history_target",
    ],
    "buildings": ["ElementDetails", "format_bus_access", "interface_bus_access"],
}
FOURTH_B_MEMBERS: dict[str, list[str]] = {}
for group, first, last in (
    ("group_addresses", "group_address_style", "_native_group_edit"),
    ("com_objects", "set_flag", "_find_com_object_row"),
    ("com_objects", "link_com_object_to_ga", "unlink_com_object_from_ga"),
    ("buildings", "create_function", "rename_space"),
    ("buildings", "_main_line", "set_topology_address"),
    ("buildings", "find_space", "set_device_space"),
):
    names = MEMBERS["service"]
    FOURTH_B_MEMBERS.setdefault(group, []).extend(
        names[names.index(first) : names.index(last) + 1]
    )


def fourth_manifest(
    part_b: bool = False,
) -> tuple[dict[str, str], dict[str, Sequence[str]], dict[str, list[str]]]:
    mixins, members, _ = third_manifest()
    mixins.update(FOURTH)
    groups = FOURTH_MEMBERS
    if part_b:
        mixins.update(FOURTH_B)
        groups = groups | FOURTH_B_MEMBERS
    moved = {key for names in groups.values() for key in names}
    return (
        mixins,
        members
        | groups
        | {"service": [k for k in members["service"] if k not in moved]},
        FOURTH_B_HELPERS if part_b else FOURTH_HELPERS,
    )


FIFTH = {
    "devices": "DevicesMixin",
    "parameters": "ParametersMixin",
    "device_views": "DeviceViewsMixin",
}
FIFTH_HELPERS = {
    "devices": ["_preferred_medium"],
    "parameters": ["rejection_text", "_parameter_as_shown"],
    "device_views": ["_RECHECK_IDLE_POLL", "_RECHECK_REST"],
    "device_compute": [
        "_parameter_instance_refs",
        "_instance_refs",
        "_module_instance_changes",
        "_without_objects_of",
        "_ComObjectOverrides",
        "_DeviceInputs",
        "_compute_device",
        "_Recheck",
    ],
    "views": [
        "RemovesLinks",
        "RemovedLink",
        "ChannelEdit",
        "AddedDevices",
        "DeviceConfigClipboard",
        "DeviceProduct",
    ],
}
FIFTH_B = {"project_file": "ProjectFileMixin", "undo_paste": "UndoPasteMixin"}
FIFTH_B_HELPERS = {
    "project_file": [
        "_UNTITLED_NAME",
        "_same_file",
        "_keep_source",
        "_keep_file",
        "_with_save_as",
        "_write_error_text",
    ],
    "undo_paste": [],
    "history_labels": [
        "_StepKey",
        "_History",
        "_uses_project_code_page",
        "_STRUCTURAL_EVENTS",
        "_DEVICES_KEPT_EVENTS",
        "_NOT_IN_DEVICES_EVENTS",
        "_single_events",
        "_parameter_devices",
        "_changed_devices",
        "_changes_application",
        "_quoted",
        "_named",
        "_renamed",
        "_dpt_text",
        "_flag_label",
        "_dpt_label",
        "_priority_label",
        "_move_device_label",
        "_HISTORY_LABELS",
        "_history_label",
    ],
}

VIEW_SOURCES = {
    "buildings": ["ElementDetails"],
    "project_info": ["BuildingsView", "ProjectInfo", "ProjectTrace"],
    "topology": ["RouteCoupler"],
    "group_links": [
        "GroupAddressInfo",
        "FilterTableEntry",
        "CouplerWithoutFilterTable",
        "BusInterfaceInfo",
        "CouplerRouting",
        "SuggestedGroupAddresses",
        "CouplerFilterTable",
        "Assignment",
    ],
}


def collect_views() -> None:
    views = OUTPUT / "views.py"
    source = views.read_text()
    keys = list(FIFTH_HELPERS["views"])
    service = SERVICE.read_text()
    for group, names in VIEW_SOURCES.items():
        path = OUTPUT / f"{group}.py"
        lines = path.read_text().splitlines(keepends=True)
        for previous, node in pairwise(ast.parse("".join(lines)).body):
            if isinstance(node, ast.ClassDef) and node.name in names:
                assert previous.end_lineno and node.end_lineno
                keys.append(node.name)
                source += "".join(lines[previous.end_lineno : node.end_lineno])
                lines[previous.end_lineno : node.end_lineno] = [""] * (
                    node.end_lineno - previous.end_lineno
                )
                service = service.replace(
                    f"from {PACKAGE}.{group} import (\n    {node.name} as {node.name},",
                    f"from {PACKAGE}.views import (\n    {node.name} as {node.name},",
                )
        path.write_text(
            f"from {PACKAGE}.views import {', '.join(names)}\n" + "".join(lines)
        )
    assert len(keys) == sum(map(len, VIEW_SOURCES.values())) + len(
        FIFTH_HELPERS["views"]
    )
    source = source.replace(
        "if TYPE_CHECKING:\n",
        "if TYPE_CHECKING:\n    from xknxeditor.proj.core.import_notes import ImportLoss\n    from xknxeditor.proj.core.service import ForcedSecurity, WrittenByAnotherProgramFrom, SpaceInfo, SpaceDeviceInfo, TradeInfo\n",
    )
    views.write_text(
        "from collections.abc import Mapping\nfrom dataclasses import field\nfrom typing import NamedTuple\n"
        + re.sub(r"__all__ = \[[^\]]*\]", f"__all__ = {keys!r}", source)
    )
    SERVICE.write_text(service)


def fifth_manifest(
    part_b: bool = False,
) -> tuple[dict[str, str], dict[str, Sequence[str]], dict[str, list[str]]]:
    mixins, members, _ = fourth_manifest(True)
    mixins.update(FIFTH)
    if part_b:
        mixins.update(FIFTH_B)
    names = list(members["service"])
    groups: dict[str, list[str]] = {}
    for group, first, last in (
        ("device_views", "_refresh_device", "take_calculated_values"),
        ("device_views", "_resolve_app", "_retain_tree_evaluator"),
        ("devices", "find_or_create_segment_for_address", "add_device"),
        ("parameters", "set_param", "set_param_on_selected"),
        ("devices", "set_device_name", "set_additional_address_description"),
        ("project_file", "location_needs_local_copy", "close"),
        ("project_file", "replace_with", "_select_same_device"),
        ("undo_paste", "_device_history_name", "_concerns"),
    ):
        if group in mixins:
            groups.setdefault(group, []).extend(
                names[names.index(first) : names.index(last) + 1]
            )
    moved = {k for keys in groups.values() for k in keys}
    return (
        mixins,
        members | groups | {"service": [k for k in names if k not in moved]},
        FIFTH_B_HELPERS if part_b else FIFTH_HELPERS,
    )


def later_slice(
    lines: list[str], tree: ast.Module, cls: ast.ClassDef, fourth: bool
) -> None:
    part_b = len(cls.bases) == len(FIRST | SECOND | THIRD | FOURTH) + 1
    mixins, members, helpers = fourth_manifest(part_b) if fourth else third_manifest()
    prior = FIRST | SECOND | (THIRD if fourth else {}) | (FOURTH if part_b else {})
    fifth = len(cls.bases) >= len(FIRST | SECOND | THIRD | FOURTH | FOURTH_B) + 1
    final = (
        len(cls.bases) == len(FIRST | SECOND | THIRD | FOURTH | FOURTH_B | FIFTH) + 1
    )
    if fifth:
        if not final:
            rules = OUTPUT / "security_rules.py"
            rules.write_text(
                rules.read_text().replace(
                    "from editor_gui.plugins.project.service import ProjectService",
                    f"from {PACKAGE}._declared import Declared as ProjectService",
                )
            )
        part_b = True
        prior.update(FOURTH | FOURTH_B)
        if final:
            prior.update(FIFTH)
        mixins, members, helpers = fifth_manifest(final)
    owners = {key: group for group, names in members.items() for key in names}
    existing: list[ast.stmt] = []
    for group, base in prior.items():
        previous = ast.parse((OUTPUT / f"{group}.py").read_text())
        existing.extend(
            next(
                n
                for n in previous.body
                if isinstance(n, ast.ClassDef) and n.name == base
            ).body
        )
    actual = Counter(map(name, cls.body + existing))
    expected = Counter(k for names in members.values() for k in names)
    assert actual == expected, (actual - expected, expected - actual)
    downloads = OUTPUT / "downloads.py"
    dl = downloads.read_text().splitlines(keepends=True)
    dtree = ast.parse("".join(dl))
    blocks = dict.fromkeys(helpers, "")

    def extract(
        nodes: list[ast.stmt], source: list[str], targets: dict[str, str]
    ) -> None:
        for prev, node in pairwise(nodes):
            if isinstance(
                node,
                (
                    ast.TypeAlias,
                    ast.Assign,
                    ast.AnnAssign,
                    ast.ClassDef,
                    ast.FunctionDef,
                ),
            ):
                group = targets.get(name(node))
                if group is not None and group in blocks:
                    assert prev.end_lineno and node.end_lineno
                    blocks[group] += "".join(source[prev.end_lineno : node.end_lineno])
                    source[prev.end_lineno : node.end_lineno] = [""] * (
                        node.end_lineno - prev.end_lineno
                    )

    targets = {k: g for g, keys in helpers.items() for k in keys}
    extract(tree.body, lines, targets)
    if not fourth:
        extract(dtree.body, dl, targets)

    def imports_from(group: str, keys: list[str], reexport: bool = False) -> str:
        return "".join(
            f"from {PACKAGE}.{group} import {k}"
            + (f" as {k}" if reexport and not k.startswith("_") else "")
            + "\n"
            for k in keys
        )

    if not fourth:
        for node in tree.body:
            if (
                isinstance(node, ast.ImportFrom)
                and node.module == PACKAGE + ".downloads"
            ):
                assert node.end_lineno
                node.names = [n for n in node.names if n.name not in RULES]
                lines[node.lineno - 1 : node.end_lineno] = [
                    (ast.unparse(node) + "\n" if node.names else "")
                ] + [""] * (node.end_lineno - node.lineno)

    def imports(source: list[str], nodes: list[ast.stmt]) -> str:
        return "".join(
            source[: next(n for n in nodes if isinstance(n, ast.If)).end_lineno]
        )

    common = imports(lines, tree.body).split("\n", 1)[1]

    common = re.sub(r"(\w+) as \1\b", r"\1", common)
    extra = ""
    if not fourth:
        extra = imports(dl, dtree.body).split("if TYPE_CHECKING:")[1]

        for node in dtree.body:
            if isinstance(node, ast.Assign) and name(node) == "__all__":
                dl[node.lineno - 1 : node.end_lineno] = [
                    f"__all__ = {[k for k in ast.literal_eval(node.value) if k not in RULES]!r}\n"
                ]
        downloads.write_text(imports_from("security_rules", RULES) + "".join(dl))
    lines[cls.lineno - 1 : cls.body[0].lineno - 1] = [
        f"class ProjectService({', '.join([*mixins.values(), 'Declared'])}):\n"
    ] + [""] * (cls.body[0].lineno - cls.lineno - 1)
    for group, keys in helpers.items():
        public = [k for k in keys if k not in {"_LOST_BY_RESET", "_application_flags"}]
        lines[1] += imports_from(group, public, True)
        source = common
        if fifth:
            source = (
                "".join(
                    imports_from(other, names)
                    for other, names in helpers.items()
                    if other != group
                    and other in {"views", "device_compute", "history_labels"}
                )
                + source
            )
            if group in {"device_compute", "history_labels"}:
                source = source.split("if TYPE_CHECKING:")[0]
        if group == "security_rules":
            source = (
                "from collections.abc import Sequence\n"
                + common
                + "    from editor_gui.plugins.project.service import ProjectService\n"
                + extra
            )
        elif group in mixins:
            base = mixins[group]
            if group == "buildings":
                source = imports_from("group_addresses", ["_find_range"]) + source
            if group == "topology":
                source = source.split("if TYPE_CHECKING:")[0]
            if group in {"group_links", "navigation"}:
                source = imports_from("topology", helpers["topology"]) + source
            lines[1] += imports_from(group, [base])
            if group == "security":
                source = (
                    imports_from("security_rules", helpers["security_rules"]) + source
                )
            public.append(base)
            blocks[group] += f"\nclass {base}(Declared):\n"
            extract(cls.body, lines, {k: group for k in members[group]})
        (OUTPUT / f"{group}.py").write_text(
            source + f"\n__all__ = {public!r}\n" + blocks[group]
        )
    if part_b and not fifth:
        index = lines.index("    format_domain_address,\n")
        lines[index] = "    format_domain_address as format_domain_address,\n"
    cls.body.extend(existing)
    if not fourth:
        checked_imports = "    from editor_gui.plugins.project.service import Assignment, GroupAddressInfo, BuildingsView, ProjectInfo, ProjectTrace, IpSecureSettings\n"
    else:
        checked_imports = (
            "    from collections.abc import Sequence\n"
            f"    from {PACKAGE}.group_links import PassThrough\n"
            f"    from {PACKAGE}.security import OutgrownTables\n"
            "    from contextlib import contextmanager\n"
            "    from xknxeditor.prod.loader import ParsedMembers\n"
            "    from editor_gui.dali_lamps import LampNumbers\n"
            f"    from {PACKAGE}.plugin_copy import OwnSettings\n"
            "    from xknxeditor.proj.models import ComObject as ObjectRow\n"
            "    from xknxeditor.download.secure_config import GroupSecurity\n"
            "    from xknxeditor.proj.core.export_inputs import ExportInputs\n"
            "    from xknxeditor.proj.core.service import DeviceInfo, DeviceKeys, GroupAddressSecurityError\n"
        )
        if part_b:
            checked_imports += (
                "    from editor_gui.concurrency import revision_cached_by_args\n"
                "    from xknxeditor.download.image import GroupCommunication\n"
                "    from xknxeditor.download.project_data import GroupObjectLink\n"
                "    from xknxeditor.proj.core.coupler_rules import CouplerDevice, PlacementRules\n"
                "    from xknxeditor.proj.core.service import DeviceLinkInfo\n"
            )
        else:
            checked_imports += (
                "    from editor_gui.plugins.project.service import Assignment, GroupAddressInfo\n"
                f"    from {PACKAGE}.topology import _Area, _Line, _Segment\n"
                f"    from {PACKAGE}.navigation import _NavigationState\n"
            )
    if fifth:
        common = (
            "".join(imports_from(group, keys) for group, keys in helpers.items())
            + common
        )
        if final:
            checked_imports += f"    from {PACKAGE}.carry_over import ObjectSettings, CopiedData\n    from {PACKAGE}.plugin_copy import OnLost, PluginData\n    from xknxeditor.prod.parser_v2.ui import UiNode\n"
            checked_imports += "    from editor_gui.plugins.project.project_diff import DetailRow, DeviceSnap\n    from editor_gui.plugins.project.project_snapshot import ProjectRead\n    from xknxeditor.proj.core.export_inputs import TreeRow\n"
        checked_imports += f"    from {PACKAGE}.topology import _Segment\n"
        checked_imports += (
            "    from xknxeditor.proj.models import ComObject as ComObjectRow\n"
        )
        checked_imports += "    from collections.abc import Iterable, Mapping\n    from xknxeditor.proj.core.service import LinkAddress, SpaceInfo, SpaceDeviceInfo, TradeInfo\n"
    source = (
        common.replace(f"from {PACKAGE}._declared import Declared\n", "")
        + "    from editor_gui.plugin_providers import PluginProvider, NativeConfiguration, NativeObject\n"
        + checked_imports
        + declarations(cls, owners)
    )
    (OUTPUT / "_declared.py").write_text(source)
    SERVICE.write_text("".join(lines))
    if final:
        collect_views()
    finish()


def main() -> None:
    lines = SERVICE.read_text().splitlines(keepends=True)
    tree = ast.parse("".join(lines))
    cls = next(
        n
        for n in tree.body
        if isinstance(n, ast.ClassDef) and n.name == "ProjectService"
    )
    if len(cls.bases) >= len(FIRST) + len(SECOND) + 1:
        return later_slice(
            lines, tree, cls, len(cls.bases) >= len(FIRST | SECOND | THIRD) + 1
        )
    second = bool(cls.bases)
    mixins, members, helper_names = manifest(second)
    existing: list[ast.stmt] = []
    if second:
        for group, base in FIRST.items():
            previous_tree = ast.parse((OUTPUT / f"{group}.py").read_text())
            previous_class = next(
                n
                for n in previous_tree.body
                if isinstance(n, ast.ClassDef) and n.name == base
            )
            existing.extend(previous_class.body)
    actual = Counter(map(name, cls.body + existing))
    expected = Counter(key for names in members.values() for key in names)
    if actual != expected:
        raise SystemExit(
            f"Unmapped members: {list((actual - expected).elements())}; missing: {list((expected - actual).elements())}"
        )
    owners = {key: group for group, names in members.items() for key in names}
    imports = "".join(
        lines[1 : next(n for n in tree.body if isinstance(n, ast.If)).end_lineno]
    )

    if second:
        imports = "".join(
            line
            for line in imports.splitlines(keepends=True)
            if not line.startswith(f"from {PACKAGE}")
        )

    def take(first: int, last: int | None) -> str:
        # Keep the original line numbers valid for subsequent moves.
        text = "".join(lines[first:last])
        lines[first:last] = [""] * len(lines[first:last])
        return text

    helpers = dict.fromkeys(helper_names, "")
    for i, node in enumerate(tree.body):
        if not isinstance(
            node,
            (ast.TypeAlias, ast.Assign, ast.AnnAssign, ast.ClassDef, ast.FunctionDef),
        ):
            continue
        for group, names in helper_names.items():
            if name(node) in names:
                # Include leading comments and an alias's following docstring.
                last = (
                    tree.body[i + 1] if isinstance(tree.body[i + 1], ast.Expr) else node
                )
                helpers[group] += take(
                    tree.body[i - 1].end_lineno or 0, last.end_lineno
                )

    bases = [*mixins.values(), "Declared"]
    lines[cls.lineno - 1] = f"class ProjectService({', '.join(bases)}):\n"
    if not second:
        lines[1] += (
            f"from {PACKAGE} import ParamMode as ParamMode\nfrom {PACKAGE}._declared import Declared\n"
        )
    OUTPUT.mkdir(exist_ok=True)
    if not second:
        (OUTPUT / "__init__.py").write_text(
            "from typing import Literal\n" + helpers["__init__"]
        )
    for group, base in (SECOND if second else FIRST).items():
        if second:
            for key in exports(group):
                alias = (
                    f" as {key}"
                    if not key.startswith("_") or key == "_secured_families"
                    else ""
                )
                lines[1] += f"from {PACKAGE}.{group} import {key}{alias}\n"
        lines[1] += f"from {PACKAGE}.{group} import {base}\n"
        source = (
            f"from {PACKAGE} import ParamMode\nfrom {PACKAGE}._declared import Declared\n"
            + imports
        )
        if second and group != "app_change":
            source += f"\n__all__ = {sorted([base, *exports(group)])!r}\n"
        source += helpers.get(group, "") + f"\nclass {base}(Declared):\n"
        for previous, method in pairwise(cls.body):
            if owners[name(method)] == group:
                source += take(previous.end_lineno or 0, method.end_lineno)
        (OUTPUT / f"{group}.py").write_text(source)

    cls.body.extend(existing)
    source = (
        imports
        + (
            "    from " + PACKAGE + ".product_data import _ProductJob\n"
            if second
            else ""
        )
        + f"    from {PACKAGE} import ParamMode\n"
        + "    from editor_gui.plugins.project.service import Assignment, GroupAddressInfo\n"
        + "\n\n"
        + declarations(cls, owners)
    )
    (OUTPUT / "_declared.py").write_text(source)
    SERVICE.write_text("".join(lines))
    finish()


def finish():
    subprocess.run(
        ["ruff", "check", "--fix", "--select", "F401,I,RUF022", SERVICE, OUTPUT],
        check=True,
    )
    # Prune imports before nesting them to stay within Ruff's fix iteration limit.
    declared = OUTPUT / "_declared.py"
    runtime, checked = declared.read_text().split("if TYPE_CHECKING:\n", 1)
    runtime = runtime.replace("from typing import TYPE_CHECKING\n", "")
    runtime = runtime.replace(
        "from typing import TYPE_CHECKING, ", "from typing import "
    )
    declared.write_text(
        "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"
        + indent(runtime.strip(), "    ")
        + "\n"
        + checked
    )
    subprocess.run(["ruff", "check", "--fix", "--select", "I", declared], check=True)
    subprocess.run(["ruff", "format", SERVICE, OUTPUT], check=True)


if __name__ == "__main__":
    main()
