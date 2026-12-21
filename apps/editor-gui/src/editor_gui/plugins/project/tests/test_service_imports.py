"""Headless consumers can read project history and comparisons without loading panels."""

import subprocess
import sys
from pathlib import Path
from textwrap import dedent


def test_service_imports_without_panels() -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            dedent(
                """
                import sys
                from editor_gui.plugins.project import ProjectService
                from editor_gui.plugins.project.device_diff import diff_devices
                from editor_gui.plugins.project.project_snapshot import read_project_snapshot
                from editor_gui.device import priority_text
                from editor_gui.strings import set_locale

                set_locale("de")
                assert priority_text("High") == "Hoch"
                assert priority_text("vendor-specific") == "vendor-specific"
                assert "editor_gui.plugins.project.ui" not in sys.modules
                assert "editor_gui.widgets.group_objects_widgets" not in sys.modules
                """
            ),
        ],
        check=True,
    )


def test_project_lifecycle_without_imgui(tmp_path: Path) -> None:
    code = """
        import sys
        from pathlib import Path
        sys.modules["imgui_bundle"] = None

        from editor_gui.plugins.base import Logger
        from editor_gui.plugins.catalog import CatalogService
        from editor_gui.plugins.logger import LogService
        from editor_gui.plugins.project import ProjectService

        path = Path("house.xknx")
        project = ProjectService(CatalogService(Path("catalog.xknxcatalog")))
        project.set_logger(Logger(LogService(), "project"))
        project.new(path, name="House")
        project.set_project_name("Home")
        assert project.get_project_metadata().name == "Home"
        assert project.undo()
        assert project.get_project_metadata().name == "House"
        assert project.redo()
        assert project.get_project_metadata().name == "Home"
        project.close()
        project.open(path)
        assert project.get_project_metadata().name == "Home"
        project.close()
    """
    subprocess.run(
        [sys.executable, "-c", dedent(code)], cwd=tmp_path, check=True, timeout=300
    )
