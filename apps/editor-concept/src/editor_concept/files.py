"""Project switches and files in the browser's folder."""

import os
import re
import secrets
import sqlite3
import threading
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO

from editor_gui.web.files import FileFolder, safe_name
from sqlalchemy.exc import SQLAlchemyError
from xknxproject.exceptions import InvalidPasswordException

from editor_concept.contract import OpenRequest, ProjectFile
from editor_concept.errors import ApiError
from xknxeditor.app.plugins.backups.store import BackupError, snapshot
from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.app.runtime.projects import OpenFailed, ProjectFiles
from xknxeditor.prod.errors import ImportCancelled
from xknxeditor.proj import InvalidProjectPassword, ProjectPasswordRequired
from xknxeditor.proj.core.addressing import GroupAddressStyle
from xknxeditor.proj.core.service import TRIAL_APPLICATION_ID, give_copy_new_guid

_STAGING = re.compile(r"\.xknx-concept-upload-([1-9][0-9]{0,8})-[a-f0-9]{32}\.part")
_SUFFIXES = {".xknx", ".knxproj"}


def is_trial(path: Path | None) -> bool:
    if path is None or path.suffix.lower() != ".xknx":
        return False
    # The marker is written before publication and never changes. Listing a file
    # must not create it, run migrations or recover an interrupted transaction.
    try:
        uri = path.absolute().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            return (
                db.execute("PRAGMA application_id").fetchone()[0]
                == TRIAL_APPLICATION_ID
            )
    except sqlite3.Error:
        return False


def checked(name: str) -> str:
    if name != safe_name(name) or Path(name).suffix.lower() not in _SUFFIXES:
        raise ApiError(
            422, "refused", "Choose a .xknx or .knxproj file in the project folder."
        )
    return name


@contextmanager
def file_errors() -> Generator[None]:
    try:
        yield
    except ImportCancelled as exc:
        raise ApiError(423, "busy", "Import cancelled.") from exc
    except TimeoutError:
        raise
    except (
        InvalidPasswordException,
        InvalidProjectPassword,
        ProjectPasswordRequired,
    ) as exc:
        raise ApiError(
            422, "refused", "Enter the project password and try again."
        ) from exc
    except (
        BackupError,
        OpenFailed,
        SQLAlchemyError,
        ValueError,
        OSError,
        sqlite3.Error,
    ) as exc:
        raise ApiError(422, "refused", str(exc)) from exc


class Files:
    def __init__(self, root: Path, project: ProjectService) -> None:
        self.folder = FileFolder(root)
        self.cancel = threading.Event()
        self._clean_uploads()
        self.projects = ProjectFiles(project)

    def info(self, path: Path) -> ProjectFile:
        stat = path.stat()
        return ProjectFile(
            name=path.name,
            size=stat.st_size,
            modified=datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
            open=self.projects.project.is_open_at(path),
            trial=is_trial(path),
        )

    def list_files(self) -> list[ProjectFile]:
        return [
            self.info(self.folder.root / f.name)
            for f in self.folder.files()
            if Path(f.name).suffix.lower() in _SUFFIXES
            and f.name == safe_name(f.name)
            and not (self.folder.root / f.name).is_symlink()
        ]

    @contextmanager
    def _reserve(self, name: str) -> Generator[Path]:
        dest = self.folder.root / self.folder.unique_name(checked(name))
        dest.touch(exist_ok=False)
        try:
            yield dest
        except Exception:
            if not self.projects.project.is_open_at(dest):
                dest.unlink(missing_ok=True)
            raise

    def _clean_uploads(self) -> None:
        for path in self.folder.root.glob(".xknx-concept-upload-*.part"):
            match = _STAGING.fullmatch(path.name)
            if match is None or path.is_symlink() or not path.is_file():
                continue
            # Another editor may share this folder. Windows locks open files.
            if os.name == "posix" and int(match[1]) != os.getpid():
                try:
                    os.kill(int(match[1]), 0)
                except ProcessLookupError:
                    pass
                except PermissionError:
                    continue
                else:
                    continue
            try:
                path.unlink(missing_ok=True)
            except PermissionError:
                continue

    @contextmanager
    def staging(self) -> Generator[tuple[Path, BinaryIO]]:
        name = f".xknx-concept-upload-{os.getpid()}-{secrets.token_hex(16)}.part"
        path = self.folder.root / name
        with file_errors():
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                with os.fdopen(fd, "wb") as target:
                    yield path, target
            finally:
                path.unlink(missing_ok=True)

    def publish(self, name: str, staged: Path) -> ProjectFile:
        with file_errors(), self._reserve(name) as dest:
            os.replace(staged, dest)
            return self.info(dest)

    def new(self, name: str) -> None:
        name = name.strip()
        if not name or safe_name(name) != name:
            raise ApiError(422, "refused", "Enter a project name without a path.")
        with file_errors(), self._reserve(f"{name}.xknx") as dest:
            self.projects.new(dest, GroupAddressStyle.THREE_LEVEL, name)

    def open(self, request: OpenRequest, progress: Callable[[int, int], None]) -> None:
        path = self.folder.file(checked(request["name"]))
        if path is None or path.is_symlink():
            raise ApiError(404, "not_found", "Project file not found.")
        self.open_path(path, request.get("password") or None, request["copy"], progress)

    def open_path(
        self,
        path: Path,
        password: str | None,
        copy: bool,
        progress: Callable[[int, int], None],
    ) -> None:
        project = self.projects.project
        with file_errors():
            if path.suffix.lower() == ".knxproj":
                suffix = " (Trial)" if copy else ""
                with self._reserve(f"{path.stem}{suffix}.xknx") as dest:
                    project.product_import_progress = progress
                    try:
                        self.projects.import_knxproj(
                            path,
                            dest,
                            password=password,
                            project_password=password,
                            independent=copy,
                            cancel=self.cancel,
                        )
                    finally:
                        project.product_import_progress = None
            elif copy:
                stem = re.sub(r"(?: \(Trial\)(?: \(\d+\))?)+$", "", path.stem)
                with self._reserve(f"{stem} (Trial).xknx") as dest:
                    with TemporaryDirectory(dir=dest.parent, prefix=".trial-") as work:
                        staged = Path(work) / "copy.xknx"
                        if project.is_open_at(path):
                            project.copy_to(staged)
                        else:
                            snapshot(path, staged, progress)
                        give_copy_new_guid(staged)
                        os.replace(staged, dest)
                    self.projects.open(dest, password)
            else:
                self.projects.open(path, password)
