"""Run from the repo root with uv run scripts/split_main.py."""

import ast
import subprocess
from pathlib import Path
from textwrap import indent

from split_tools import declarations, first_line, reveal

GUI = Path("apps/editor-gui/src/editor_gui")
APP = GUI / "app"
MAIN = GUI / "main.py"
MANIFEST = {
    "main": (
        "KnxGuiApp",
        [
            "__init__",
            "_save_layout_state",
            "_can_run_bg",
            "_count_idle_frames",
            "_after_bg",
            "_refuse_save_as",
            "_protect_project",
            "start_with_stored_sections",
            "setup",
            "block_bus_writes_this_start",
            "log_frames",
            "_start_session",
            "open_files",
            "_finder_file_can_open",
            "_last_project_to_reopen",
            "_register_editor",
            "_handle_editor_requests",
            "_switch_to",
            "_editor_label",
            "_render_running_editors_modal",
            "_render_editor_rows",
            "_render_project_elsewhere_modal",
            "_set_master",
            "_update_check_enabled",
            "_set_update_check_enabled",
            "_memory_use",
            "_set_memory_use",
            "_apply_memory_use",
            "_open_last_project_enabled",
            "_set_open_last_project_enabled",
            "_skipped_update_version",
            "_skip_update_version",
            "_start_update_check",
            "_on_update_result",
            "shutdown",
            "_recent_files",
            "_add_recent",
            "_remove_recent",
            "_new_project",
            "_open_new_project_save_dialog",
            "_save_as",
            "_open_project",
            "_can_launch_file_dialog",
            "_render_file_dialog_error_modal",
            "_cache_holds_files",
            "_render_clear_cache_modal",
            "_exit",
            "_operations_pending",
            "confirm_exit",
            "render_exit_modal",
            "_do_import_knxproj",
            "_start_import",
            "_run_import",
            "_poll_import",
            "_begin_progress",
            "_prepare_views",
            "set_progress",
            "_offer_cancel",
            "_cancel_no_longer_possible",
            "_run_bg",
            "_poll_bg",
            "_render_progress_modal",
            "_try_import_knxproj",
            "_render_import_password_modal",
            "_maybe_consent_then",
            "_maybe_overwrite_then",
            "_render_overwrite_modal",
            "_render_network_consent_modal",
            "_render_url_prompt_modal",
            "_render_new_project_modal",
            "_start_url_import",
            "_start_folder_import",
            "_start_files_import",
            "_start_product_files_import",
            "_clear_import_prompt",
            "_do_new_project",
            "_do_save_as",
            "_new_untitled_project",
            "_drop_unchanged_untitled",
            "_remove_untitled",
            "_do_open_project",
            "_open_xknx",
            "_render_copy_conflict_modal",
            "_request_open_password",
            "_render_open_password_modal",
            "_ask_vd_password",
            "_render_vd_password_modal",
            "_require_password_if_secure",
            "_request_new_password",
            "_ask_project_password",
            "_render_new_password_modal",
            "_prompt_import_dest",
            "_undo",
            "_redo",
            "_can_undo",
            "_can_redo",
            "_poll_dialogs",
            "_open_palette",
            "_handle_shortcuts",
            "_product_import_rows",
            "_load_product",
            "_conversion_progress",
            "_parsed_share",
            "_sync_device_section",
            "_sync_project_log",
            "_set_project_log_hidden",
            "_keep_selected_tab",
            "_render_status_bar",
            "gui_status_bar",
            "_status_part",
            "_status_fps_width",
            "_render_status_fps",
            "_render_menu_separator",
            "gui_menu",
            "_poll_background",
            "_menus",
            "_render_menus",
            "_render_file_menu",
            "_choose_product_file",
            "_render_edit_menu",
            "_render_help_menu",
            "_open_feedback",
            "_open_folder",
            "_render_knxprod_result_modal",
            "_render_product_table",
            "_product_column_widths",
            "_product_table_width",
            "_render_about_modal",
            "_render_update_check_modal",
            "_render_update_modal",
            "_update_installer",
            "_install_update",
            "_start_update",
            "_import_note_text",
            "_render_import_notes_modal",
            "_can_compact",
            "_compact_progress",
            "_start_compact_analysis",
            "_start_compact",
            "_request_compact_cancel",
            "_render_compact_modal",
            "_render_compact_result_modal",
            "release_unused_parameters",
            "note_input",
            "_ui_busy",
            "watch_db_frame",
            "_toggle_bottom_expanded",
            "_rebuild_layout",
            "_update_web_layout",
            "_show_form",
            "_keep_section_shares",
            "_context_help_setting",
            "_show_compact_layout",
            "_order_tabs",
            "_settle_tab_order",
            "render_overlays",
            "_keep_dialog_open",
            "_palette_items",
            "_palette_commands",
            "_palette_settings",
            "_palette_languages",
            "_palette_panels",
            "_palette_project",
            "_render_command_palette",
            "_render_palette_row",
            "_window_title",
            "_flash_toast",
            "_warn_toast",
            "_render_toasts",
            "protect_drawing",
            "_show_not_saved",
            "_choose_language",
            "_render_settings_dialogs",
            "_render_language_question",
            "_switch_language",
            "_switch_product_language",
            "_rebuild_in_language",
            "_apply_language",
            "_apply_product_language",
            "_render_view_menu",
            "_restore_default_layout",
            "_set_highlight_changes",
            "_set_context_help",
            "_refresh_dock_titles",
            "_save_mcp_settings",
            "_persist_mcp_fields",
            "_start_mcp",
            "_render_mcp_error",
            "_stop_mcp",
            "_render_mcp_menu",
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
            "_render_welcome",
            "get_all_panels",
        ],
        [
            "PROJECT_PASSWORD_ENV",
            "PaletteItem",
            "_BUSY_AFTER_INPUT",
            "_COMPAT_ASSET",
            "_COMPAT_BUILD_URL",
            "_DEFAULT_RATIOS",
            "_DOCK_TAB_ORDER",
            "_DOWNLOAD_CHUNK",
            "_EXIT_QUESTION",
            "_FPS_IDLE",
            "_FPS_PROGRESS",
            "_FPS_PROGRESS_WEB",
            "_GRAPHICS_ERROR_MARKERS",
            "_ICON_MENU",
            "_ICON_SETTINGS",
            "_INSTALLER_URL",
            "_LAYOUT_SETTLE",
            "_LAYOUT_VERSION",
            "_LINUX_FILE_DIALOG_HELPERS",
            "_MCP_DISCOVERY",
            "_MCP_SETTINGS_PAGE",
            "_MCP_TOOLS_SETTINGS",
            "_PALETTE_ROWS",
            "_ProductRow",
            "_REPO_URL",
            "_SECTIONS",
            "_SECTION_ORDER",
            "_STATUS_PADDING",
            "_VD_PASSWORD_HINT_URL",
            "_WIDE_MARGIN",
            "_WIDE_MIN",
            "_WINDOWS_ARCH",
            "_alphabetical",
            "_any_popup_open",
            "_apply_new_layout_once",
            "_bar_item_spacing",
            "_bar_menu",
            "_current_ratios",
            "_detect_locale",
            "_dock_label_getters",
            "_dock_window_name",
            "_download_bytes",
            "_file_digest",
            "_find_linux_file_dialog_helper",
            "_forget_tab_order",
            "_github_release_api_url",
            "_import_summary",
            "_in_topmost_dialog",
            "_is_graphics_init_error",
            "_keep_window_sections",
            "_language_items",
            "_link",
            "_linux_display_env",
            "_log_gl_renderer",
            "_main",
            "_menu_width",
            "_named_keys",
            "_pick_release_asset",
            "_product_columns",
            "_product_language_items",
            "_product_status",
            "_resolve_download_url",
            "_restore_subprocess_library_path",
            "_restore_wide_layout",
            "_section_tab_names",
            "_selected_tab_window",
            "_show_graphics_error",
            "_split",
            "_stored_layout_size",
            "_use_stored_layout",
            "_theme_choices",
            "_theme_items",
            "_view_menu_windows",
            "_window_shown",
            "compact_docking_splits",
            "compact_section",
            "configure_app_window",
            "create_dockable_windows",
            "create_docking_splits",
            "form_factor",
            "log_frames",
            "main",
            "menus_shown",
            "no_bus_writes",
            "no_connect",
            "progress_fps",
            "read_password_file",
            "startup_file",
            "startup_password_file",
            "window_title",
            "writes_note",
            "_DOCK_LABELS",
            "_ELEMENT_TITLES",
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
        if group == "main":
            app_cls = cls

        def transfer(node, key, index, group=group, lines=lines):
            target = (members if index else helpers)[key]
            if target != group:
                start = first_line(node) - 1
                while start and lines[start - 1].lstrip().startswith("#"):
                    start -= 1
                additions[target][index].append("".join(lines[start : node.end_lineno]))
                for i in range(start, node.end_lineno):
                    lines[i] = ""

        for node in cls.body:
            assert node.name not in methods, node.name
            methods[node.name] = node
            transfer(node, node.name, 1)
        for node in tree.body:
            if node is not cls and (key := helper(node)):
                assert key not in found, key
                found.add(key)
                transfer(node, key, 0)
        lines.insert(cls.end_lineno, "$MEMBERS")
        lines[cls.lineno - 1 : first_line(cls.body[0]) - 1] = ["$CLASS"]
        output[group] = "".join(lines)
    assert set(methods) == members.keys(), set(methods) ^ members.keys()
    assert found == helpers.keys(), found ^ helpers.keys()
    available = dict.fromkeys(line for lines in imported.values() for line in lines)
    init = methods["__init__"]
    fields = {
        n.target.attr: ast.unparse(n.annotation)
        for n in ast.walk(init)
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Attribute)
    }
    attrs = {
        n.attr
        for n in ast.walk(init)
        if isinstance(n, ast.Attribute)
        and isinstance(n.ctx, ast.Store)
        and isinstance(n.value, ast.Name)
        and n.value.id == "self"
    }
    inferred = reveal(MAIN, app_cls, attrs - fields.keys())
    inferred.update({"_projectstore_format": "project_store.StoreFormat"})
    stubs = declarations(methods, members, inferred | fields)
    names = {n.id for n in ast.walk(ast.parse(stubs)) if isinstance(n, ast.Name)}
    type_imports = "".join(line for line in available if line.split()[-1] in names)
    APP.mkdir(exist_ok=True)
    (APP / "__init__.py").touch()
    (APP / "_declared.py").write_text(
        "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"
        + indent(type_imports, "    ")
        + "\n"
        + stubs
    )
    mixins = [entry[0] for group, entry in MANIFEST.items() if group != "main"]
    declared = "from editor_gui.app._declared import Declared\n"
    for group, (name, _, _) in MANIFEST.items():
        bases = [*mixins, "Declared"] if group == "main" else ["Declared"]
        source = output.get(group, declared + "\n$CLASS$MEMBERS")
        top, body = additions[group]
        # The overwrite, ProjectStore and signing dialogs share this private helper.
        popup = "from editor_gui.app.export_signing import _keep_popup_open  # pyright: ignore[reportPrivateUsage]\n"
        if group == "knxproj_export" and popup not in source:
            source = popup + source
        if group != "main" and (top or body):
            source = (
                "".join(
                    line for line in available if line not in imported.get(group, ())
                )
                + source
            )
        header = "\n\n".join(top) + f"\n\nclass {name}({', '.join(bases)}):\n"
        source = source.replace("$CLASS", header).replace(
            "$MEMBERS", "\n" + "\n".join(body)
        )
        path = APP / f"{group}.py"
        if group == "main":
            path = MAIN
            extra = (
                popup
                + declared
                + "".join(
                    f"from editor_gui.app.{g} import {entry[0]}\n"
                    for g, entry in MANIFEST.items()
                    if g != "main"
                )
            )
            extra += "".join(
                f"from editor_gui.app.{owner} import {key} as {key}\n"
                for key, owner in helpers.items()
                if owner != "main" and not key.startswith("_")
            )
            existing = {
                alias.name
                for node in ast.parse(source).body
                if isinstance(node, ast.ImportFrom)
                and (node.module or "").startswith("editor_gui.app.")
                for alias in node.names
            }
            for line in extra.splitlines(True):
                if line.split()[3] not in existing:
                    source = source.replace(
                        "if _collecting:", line + "\nif _collecting:"
                    )
            # Re-export the two renamed imports from their new owner.
            for alias in ("resolve_oauth_credentials", "save_myknx_oauth_credentials"):
                for node in ast.parse(source).body:
                    if (
                        isinstance(node, ast.ImportFrom)
                        and node.module == "editor_gui.myknx_oauth"
                        and node.names[0].asname == alias
                    ):
                        source = source.replace(
                            ast.get_source_segment(source, node),
                            f"from editor_gui.app.export_signing import {alias} as {alias}",
                        )
            # Preserve public imports that were used only by the moved code.
            tree = ast.parse(source)
            used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
            lines = source.splitlines(keepends=True)
            for node in tree.body:
                if isinstance(node, ast.ImportFrom):
                    for alias in reversed(node.names):
                        if not alias.asname and alias.name not in used:
                            i = alias.end_lineno - 1
                            j = alias.end_col_offset
                            lines[i] = lines[i][:j] + " as " + alias.name + lines[i][j:]
            source = "".join(lines)
        path.write_text(source)
    subprocess.run(["ruff", "check", "--select", "I,F401", "--fix", APP], check=True)
    subprocess.run(["ruff", "check", "--select", "I", "--fix", MAIN], check=True)
    subprocess.run(["ruff", "format", MAIN, APP], check=True)


if __name__ == "__main__":
    main()
