"""Run from the repo root with uv run scripts/split_main.py."""

import ast
import subprocess
from pathlib import Path

from split_tools import first_line

GUI = Path("apps/editor-gui/src/editor_gui")
APP = GUI / "app"
MAIN = GUI / "main.py"
MANIFEST = {
    "main": (
        "KnxGuiApp",
        [],
        [
            "_use_stored_layout",
            "_apply_new_layout_once",
            "_stored_layout_size",
            "_COMPAT_ASSET",
            "_COMPAT_BUILD_URL",
            "_GRAPHICS_ERROR_MARKERS",
            "_INSTALLER_URL",
            "_WINDOWS_ARCH",
            "_detect_locale",
            "_is_graphics_init_error",
            "_main",
            "_restore_subprocess_library_path",
            "_show_graphics_error",
            "log_frames",
            "main",
            "no_bus_writes",
            "no_connect",
            "startup_file",
            "startup_password_file",
        ],
    ),
    "knxproj_export": (
        "KnxprojExportMixin",
        [
            "_export_knxproj",
            "_refuse_export",
            "_do_export_knxproj",
            "_show_export_failure",
            "_show_ets_result",
            "_set_export_schema",
            "_set_export_method",
            "_ets_projectstore_dir",
            "_begin_projectstore_export",
            "_resolve_installer_guid_then_export",
            "_prepare_projectstore_export",
            "_export_to_ets6_projectstore",
            "_render_export_summary_modal",
            "_render_export_failure_modal",
            "_render_ets_result_modal",
            "_remove_incompat_devices_and_export",
            "_render_projectstore_confirm_modal",
            "_do_export_via_ets",
        ],
        ["_file_name", "_bullet_list"],
    ),
    "export_signing": (
        "ExportSigningMixin",
        [
            "_begin_export_sign_prompt",
            "_start_myknx_login",
            "_start_myknx_oauth_login",
            "_run_myknx_login",
            "_run_myknx_oauth_fallback",
            "_on_oauth_verification",
            "_set_myknx_products",
            "_render_myknx_sign_modal",
            "_render_myknx_login_tab",
            "_sign_value_x",
            "_render_myknx_license_section",
            "_render_signing_warning_modal",
            "_render_dongle_tab",
            "_probe_ets",
            "_apply_ets_choice",
            "_render_ets_local_tab",
            "_render_signing_key_modal",
            "_render_myknx_oauth_modal",
            "_poll_myknx_oauth_dialog",
            "_start_myknx_oauth_extract",
        ],
        ["_keep_popup_open", "_myknx_product_name", "_title_in_front", "_wrap_text"],
    ),
    "ga_export": (
        "GaExportMixin",
        [
            "_import_group_addresses",
            "_can_export_ga",
            "_export_ga_export",
            "_render_ga_export_options_modal",
            "_render_ga_export_empty_modal",
            "_open_ga_export_save_dialog",
            "_do_export_ga_export",
            "_prompt_ga_export_dest",
            "_do_import_ga_export",
        ],
        [],
    ),
    "project_files": (
        "ProjectFilesMixin",
        [
            "_last_project_to_reopen",
            "_recent_files",
            "_add_recent",
            "_remove_recent",
            "_new_project",
            "_open_new_project_save_dialog",
            "_save_as",
            "_open_project",
            "_maybe_consent_then",
            "_maybe_overwrite_then",
            "_render_overwrite_modal",
            "_render_network_consent_modal",
            "_render_new_project_modal",
            "_do_new_project",
            "_do_save_as",
            "_refuse_save_as",
            "_new_untitled_project",
            "_drop_unchanged_untitled",
            "_remove_untitled",
            "_do_open_project",
            "_open_xknx",
            "_render_copy_conflict_modal",
            "_request_open_password",
            "_render_open_password_modal",
            "_require_password_if_secure",
            "_protect_project",
            "_request_new_password",
            "_ask_project_password",
            "_render_new_password_modal",
            "_undo",
            "_redo",
            "_can_undo",
            "_can_redo",
            "_show_not_saved",
        ],
        ["_file_digest", "read_password_file"],
    ),
    "project_import": (
        "ProjectImportMixin",
        [
            "_do_import_knxproj",
            "_start_import",
            "_run_import",
            "_poll_import",
            "_try_import_knxproj",
            "_render_import_password_modal",
            "_clear_import_prompt",
            "_prompt_import_dest",
            "_render_import_notes_modal",
            "_end_import_at_exit",
            "_import_cancel",
        ],
        [],
    ),
    "lifecycle": (
        "LifecycleMixin",
        [
            "_start_session",
            "_can_launch_file_dialog",
            "_render_file_dialog_error_modal",
            "_poll_dialogs",
            "_tick_runtime",
            "_start_mcp",
            "_stop_mcp",
        ],
        [
            "PROJECT_PASSWORD_ENV",
            "_LINUX_FILE_DIALOG_HELPERS",
            "_find_linux_file_dialog_helper",
            "_any_popup_open",
            "_linux_display_env",
        ],
    ),
    "background": (
        "BackgroundMixin",
        [
            "_begin_progress",
            "_prepare_views",
            "set_progress",
            "_offer_cancel",
            "_cancel_no_longer_possible",
            "_render_progress_modal",
            "_run_bg",
            "_can_run_bg",
            "_count_idle_frames",
            "_poll_bg",
            "_after_bg",
            "_poll_background",
        ],
        ["_FPS_IDLE", "_FPS_PROGRESS", "_FPS_PROGRESS_WEB", "progress_fps"],
    ),
    "product_import": (
        "ProductImportMixin",
        [
            "_render_url_prompt_modal",
            "_start_url_import",
            "_start_folder_import",
            "_start_files_import",
            "_start_product_files_import",
            "_ask_vd_password",
            "_render_vd_password_modal",
            "_product_import_rows",
            "_load_product",
            "_conversion_progress",
            "_parsed_share",
            "_choose_product_file",
            "_render_knxprod_result_modal",
            "_render_product_table",
            "_product_column_widths",
            "_product_table_width",
        ],
        [
            "_github_release_api_url",
            "_pick_release_asset",
            "_import_summary",
            "_resolve_download_url",
            "_DOWNLOAD_CHUNK",
            "_download_bytes",
            "_VD_PASSWORD_HINT_URL",
            "_ProductRow",
            "_product_status",
            "_product_columns",
            "_reason",
            "_is_unrelated",
            "_DOWNLOAD_INCOMPLETE",
            "_log_url",
            "_without_credentials",
            "_version_key",
            "_left_out_message",
            "_joined",
        ],
    ),
    "compact": (
        "CompactMixin",
        [
            "_cache_holds_files",
            "_render_clear_cache_modal",
            "_can_compact",
            "_compact_progress",
            "_start_compact_analysis",
            "_start_compact",
            "_request_compact_cancel",
            "_render_compact_modal",
            "_render_compact_result_modal",
        ],
        [],
    ),
    "instances": (
        "InstancesMixin",
        [
            "open_files",
            "_register_editor",
            "_handle_editor_requests",
            "_switch_to",
            "_editor_label",
            "_render_running_editors_modal",
            "_render_editor_rows",
            "_render_project_elsewhere_modal",
            "_exit",
            "_operations_pending",
            "confirm_exit",
            "render_exit_modal",
            "_can_open_sent_file",
            "_tell_file_waits",
            "_ask_before_exit",
            "_watch_exit",
            "_exit_now",
            "_end_tasks_and_exit",
            "_go_on_ending",
            "_take_web_exit_request",
            "_render_task_labels",
            "_file_told_waiting",
            "_ending_since",
            "_after_ending",
        ],
        [
            "_EXIT_QUESTION",
            "_in_topmost_dialog",
            "writes_note",
            "_TASK_END_SECONDS",
            "_tasks_to_ask_about",
            "_file_to_open",
        ],
    ),
    "updates": (
        "UpdatesMixin",
        [
            "_update_check_enabled",
            "_set_update_check_enabled",
            "_skipped_update_version",
            "_skip_update_version",
            "_open_feedback",
            "_render_about_modal",
            "_render_update_check_modal",
            "_render_update_modal",
            "_update_installer",
            "_install_update",
            "_start_update",
            "_start_update_check",
            "_on_update_result",
            "_exit_for_update",
            "_take_finish_update",
            "_finish_update",
        ],
        ["_REPO_URL", "_link"],
    ),
    "menus": (
        "MenusMixin",
        [
            "_handle_shortcuts",
            "_render_menu_separator",
            "gui_menu",
            "_menus",
            "_render_menus",
            "_render_file_menu",
            "_render_edit_menu",
            "_render_help_menu",
            "_render_view_menu",
            "_render_mcp_menu",
        ],
        [
            "_ICON_MENU",
            "_ICON_SETTINGS",
            "_view_menu_windows",
            "menus_shown",
            "_menu_width",
            "_bar_item_spacing",
            "_bar_menu",
        ],
    ),
    "frame": (
        "FrameMixin",
        [
            "_render_status_bar",
            "gui_status_bar",
            "_status_part",
            "_status_fps_width",
            "_render_status_fps",
            "release_unused_parameters",
            "note_input",
            "_ui_busy",
            "watch_db_frame",
            "render_overlays",
            "_keep_dialog_open",
            "_window_title",
            "_flash_toast",
            "_warn_toast",
            "_render_toasts",
            "protect_drawing",
            "_render_welcome",
        ],
        [
            "window_title",
            "_STATUS_PADDING",
            "_BUSY_AFTER_INPUT",
            "_named_keys",
            "_log_gl_renderer",
            "_window_shown",
            "_settings_problem_text",
        ],
    ),
    "layout": (
        "LayoutMixin",
        [
            "_save_layout_state",
            "_sync_device_section",
            "_sync_project_log",
            "_set_project_log_hidden",
            "_keep_selected_tab",
            "_toggle_bottom_expanded",
            "_rebuild_layout",
            "_update_web_layout",
            "_show_form",
            "start_with_stored_sections",
            "_keep_section_shares",
            "_show_compact_layout",
            "_order_tabs",
            "_settle_tab_order",
            "_restore_default_layout",
            "_refresh_dock_titles",
            "_restore_hidden_tabs",
            "_stored_layout_damaged",
            "_hidden_tabs_restored",
        ],
        [
            "_LAYOUT_VERSION",
            "_SECTIONS",
            "_SECTION_ORDER",
            "_DEFAULT_RATIOS",
            "_split",
            "create_docking_splits",
            "_WIDE_MIN",
            "_WIDE_MARGIN",
            "_LAYOUT_SETTLE",
            "form_factor",
            "compact_section",
            "compact_docking_splits",
            "_restore_wide_layout",
            "_section_tab_names",
            "_selected_tab_window",
            "_forget_tab_order",
            "_current_ratios",
            "_keep_window_sections",
            "_dock_label_getters",
            "_DOCK_LABELS",
            "_ELEMENT_TITLES",
            "_DOCK_TAB_ORDER",
            "_dock_window_name",
            "_items",
        ],
    ),
    "settings_pages": (
        "SettingsPagesMixin",
        [
            "_memory_use",
            "_set_memory_use",
            "_apply_memory_use",
            "_open_last_project_enabled",
            "_set_open_last_project_enabled",
            "_open_folder",
            "_context_help_setting",
            "_render_settings_dialogs",
            "_set_highlight_changes",
            "_set_context_help",
            "_save_mcp_settings",
            "_persist_mcp_fields",
            "_render_mcp_error",
            "_render_mcp_status_row",
            "_render_mcp_status",
            "_mcp_url",
            "_mcp_managed_text",
            "_connect_like_home_assistant",
            "_settings_pages",
            "_general_settings",
            "_render_signing_setting",
            "_set_theme",
            "_render_theme_setting",
            "_folder_settings",
            "_mcp_settings",
            "_render_mcp_status_setting",
            "_render_mcp_host_setting",
            "_render_mcp_clients",
            "_mcp_client_commands",
            "_mcp_command_token",
            "_copy_row",
        ],
        [
            "_MCP_SETTINGS_PAGE",
            "_MCP_TOOLS_SETTINGS",
            "_MCP_DISCOVERY",
            "_theme_items",
            "_theme_choices",
            "_language_items",
            "_MCP_DEFAULTS",
        ],
    ),
    "palette": (
        "PaletteMixin",
        [
            "_open_palette",
            "_palette_items",
            "_palette_commands",
            "_palette_settings",
            "_palette_languages",
            "_palette_panels",
            "_palette_project",
            "_render_command_palette",
            "_render_palette_row",
        ],
        ["PaletteItem", "_PALETTE_ROWS"],
    ),
    "language": (
        "LanguageMixin",
        [
            "_choose_language",
            "_render_language_question",
            "_switch_language",
            "_switch_product_language",
            "_rebuild_in_language",
            "_apply_language",
            "_apply_product_language",
        ],
        ["_alphabetical", "_product_language_items"],
    ),
    "wiring": (
        "WiringMixin",
        [
            "__init__",
            "setup",
            "block_bus_writes_this_start",
            "log_frames",
            "_set_master",
            "shutdown",
            "get_all_panels",
        ],
        ["configure_app_window", "create_dockable_windows"],
    ),
}


def owners(index):
    pairs = [
        (name, group) for group, entry in MANIFEST.items() for name in entry[index]
    ]
    assert len(dict(pairs)) == len(pairs)
    return dict(pairs)


def helper(node):
    if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
        return node.name
    if (
        isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id != "_collecting"
    ):
        return node.targets[0].id
    if isinstance(node, ast.AnnAssign):
        return node.target.id


def paths():
    return {
        "main": MAIN,
        **{
            p.stem: p
            for p in APP.glob("*.py")
            if p.stem not in ("__init__", "_declared")
        },
    }


def imports(tree):
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)) and not (
            getattr(node, "module", "") or ""
        ).startswith("editor_gui.app."):
            for alias in node.names:
                if alias.name in (
                    "gc",
                    "imgui_bundle._patch_runners_add_save_screenshot_param",
                ):
                    continue
                if alias.name == alias.asname:
                    alias.asname = None
                prefix = (
                    f"from {node.module} " if isinstance(node, ast.ImportFrom) else ""
                )
                yield prefix + "import " + ast.unparse(alias) + "\n"


def main():
    members, helpers = owners(1), owners(2)
    methods = {}
    found = set()
    additions = {g: [[], []] for g in MANIFEST}
    output = {}
    imported = {}
    # Use only module-level imports, even when a nested import has the same name.

    for group, path in paths().items():
        lines = path.read_text().splitlines(keepends=True)
        tree = ast.parse("".join(lines))
        (cls,) = [
            n
            for n in tree.body
            if isinstance(n, ast.ClassDef)
            and (n.name == "KnxGuiApp" or n.name.endswith("Mixin"))
        ]
        imported[group] = list(imports(tree))

        def transfer(node, key, index, group=group, lines=lines):
            target = (members if index else helpers)[key]
            if target != group:
                start = first_line(node) - 1
                if (
                    start >= 2
                    and not lines[start - 1].strip()
                    and lines[start - 2].lstrip().startswith("# ---")
                ):
                    start -= 1
                while start and lines[start - 1].lstrip().startswith("#"):
                    start -= 1
                additions[target][index].append("".join(lines[start : node.end_lineno]))
                for i in range(start, node.end_lineno):
                    lines[i] = ""

        for node in cls.body:
            key = helper(node)
            assert key and key not in methods, key
            methods[key] = node
            transfer(node, key, 1)
        for node in tree.body:
            if node is not cls and (key := helper(node)):
                assert key not in found, key
                found.add(key)
                transfer(node, key, 0)
        lines.insert(cls.end_lineno, "$MEMBERS")
        header_end = next(
            i
            for i in range(cls.lineno - 1, len(lines))
            if lines[i].rstrip().endswith(":")
        )
        lines[cls.lineno - 1 : header_end + 1] = ["$CLASS"]
        output[group] = "".join(lines)
    assert set(methods) == members.keys(), set(methods) ^ members.keys()
    assert found == helpers.keys(), found ^ helpers.keys()
    # The same seven methods still share the same fields with the other mixins.
    # No changes to Declared or any existing mixin are needed.
    top, body = additions["wiring"]
    fragment = "\n\n".join(top) + "\n\nclass WiringMixin(Declared):\n" + "\n".join(body)
    refs = {n.id for n in ast.walk(ast.parse(fragment)) if isinstance(n, ast.Name)}
    extra = "from typing import TYPE_CHECKING\nfrom editor_gui.app._declared import Declared\n"
    for key in sorted(refs & helpers.keys()):
        owner = helpers[key]
        if owner != "wiring":
            assert owner != "main", key
            note = (
                "  # pyright: ignore[reportPrivateUsage]" if key.startswith("_") else ""
            )
            extra += f"from editor_gui.app.{owner} import {key}{note}\n"
    extra += "\nif TYPE_CHECKING:\n    from editor_gui.main import KnxGuiApp\n"
    fragment = fragment.replace("app: KnxGuiApp)", 'app: "KnxGuiApp")')
    wiring = APP / "wiring.py"
    wiring.write_text("".join(imported["main"]) + extra + "\n" + fragment)
    bases = [entry[0] for group, entry in MANIFEST.items() if group != "main"]
    header = f"class KnxGuiApp({', '.join(bases)}, Declared):\n    pass\n"
    source = output["main"].replace("$CLASS", header).replace("$MEMBERS", "")
    extra = "from editor_gui.app.wiring import WiringMixin\n"
    for key in [
        *MANIFEST["wiring"][2],
        "signing_key_store",
        "trace_key_store",
        "load_myknx_oauth_credentials",
        "PROJECT_S",
    ]:
        note = "  # pyright: ignore[reportPrivateUsage]" if key.startswith("_") else ""
        extra += f"from editor_gui.app.wiring import {key} as {key}{note}\n"
    for key in ("signing_key", "trace_key"):
        source = source.replace(f"from editor_gui import {key} as {key}_store\n", "")
    source = source.replace("if _collecting:", extra + "\nif _collecting:")
    # Preserve public imports that were used only by the moved code.
    tree = ast.parse(source)
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    # The remaining request name is a local variable, not the instance helper.
    lines = source.splitlines(keepends=True)
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in reversed(node.names):
                if (
                    not alias.asname
                    and (
                        alias.name not in used
                        or alias.name in ("request", "contextlib")
                    )
                    and "." not in alias.name
                ):
                    i = alias.end_lineno - 1
                    j = alias.end_col_offset
                    lines[i] = lines[i][:j] + " as " + alias.name + lines[i][j:]
    source = "".join(lines)
    MAIN.write_text(source)
    subprocess.run(
        ["ruff", "check", "--select", "I,F401", "--fix", wiring, MAIN], check=True
    )
    subprocess.run(["ruff", "format", MAIN, wiring], check=True)


if __name__ == "__main__":
    main()
