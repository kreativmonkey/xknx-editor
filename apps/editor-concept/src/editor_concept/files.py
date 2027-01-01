"""Project switches and files in the browser's folder."""

import os
import re
import secrets
import sqlite3
import threading
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

import psutil
from editor_gui.web.files import DATABASE_SIDE_FILES, FileFolder, safe_name
from sqlalchemy.exc import SQLAlchemyError
from xknxproject.exceptions import InvalidPasswordException, XknxProjectException

from editor_concept.contract import DeleteFile, OpeningStep, OpenRequest, ProjectFile
from editor_concept.errors import ApiError
from editor_concept.model.common import tr
from xknxeditor.app.plugins.backups.store import BackupError, snapshot
from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.app.runtime.projects import OpenFailed, ProjectFiles
from xknxeditor.prod.errors import ImportCancelled
from xknxeditor.proj import InvalidProjectPassword, ProjectPasswordRequired
from xknxeditor.proj.core.addressing import GroupAddressStyle
from xknxeditor.proj.core.service import TRIAL_APPLICATION_ID, give_copy_new_guid

_STAGING = re.compile(
    r"\.xknx-concept-(upload|reserve|copy)-([1-9][0-9]{0,8})-[a-f0-9]{32}\.part"
)
_SUFFIXES = {".xknx", ".knxproj"}
_ACTIVE: set[Path] = set()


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
            422,
            "refused",
            tr(
                "Choose a .xknx or .knxproj file in the project folder.",
                "Bitte eine .xknx- oder .knxproj-Datei im Projektordner auswählen.",
            ),
        )
    return name


def unreadable() -> ApiError:
    return ApiError(
        422,
        "refused",
        tr(
            "The file is not a readable project.",
            "Die Datei ist kein lesbares Projekt.",
        ),
    )


@contextmanager
def file_errors(*, password_entered: bool = False) -> Generator[None]:
    try:
        yield
    except ImportCancelled as exc:
        raise ApiError(
            423, "busy", tr("Import cancelled.", "Import abgebrochen.")
        ) from exc
    except TimeoutError:
        raise
    except (
        InvalidPasswordException,
        InvalidProjectPassword,
        ProjectPasswordRequired,
    ) as exc:
        if password_entered and not isinstance(exc, ProjectPasswordRequired):
            raise ApiError(
                422,
                "refused",
                tr("The project password is wrong.", "Das Projektpasswort ist falsch."),
            ) from exc
        raise ApiError(
            422,
            "password_required",
            tr(
                "Enter the project password and try again.",
                "Bitte das Projektpasswort eingeben und erneut versuchen.",
            ),
        ) from exc
    except (XknxProjectException, SQLAlchemyError, sqlite3.Error) as exc:
        raise unreadable() from exc
    except (
        BackupError,
        OpenFailed,
        ValueError,
        OSError,
    ) as exc:
        if isinstance(exc, (OpenFailed, BackupError)) and isinstance(
            exc.__cause__, (sqlite3.Error, SQLAlchemyError, ValueError)
        ):
            raise unreadable() from exc
        raise ApiError(422, "refused", str(exc)) from exc


class Files:
    def __init__(self, root: Path, project: ProjectService) -> None:
        self.folder = FileFolder(root)
        self.cancel = threading.Event()
        self.projects = ProjectFiles(project)
        self._clean_leftovers()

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
            if f.size
            and Path(f.name).suffix.lower() in _SUFFIXES
            and f.name == safe_name(f.name)
            and not (self.folder.root / f.name).is_symlink()
        ]

    def delete(self, request: DeleteFile) -> None:
        name = checked(request["name"])
        if not any(f["name"] == name for f in self.list_files()):
            raise ApiError(
                404,
                "not_found",
                tr("Project file not found.", "Projektdatei nicht gefunden."),
            )

        def guard(path: Path) -> bool:
            if self.projects.project.is_open_at(path):
                raise ApiError(
                    409,
                    "refused",
                    tr("The project is open.", "Das Projekt ist geöffnet."),
                )
            # A second editor or an interrupted transaction may still need the
            # database. Never remove its journal or leave one for a new file.
            if any(
                os.path.lexists(f"{path}{suffix}") for suffix in DATABASE_SIDE_FILES
            ):
                raise ApiError(
                    409,
                    "refused",
                    tr(
                        "The database still has transaction files. Close other editors. "
                        "After a crash, open this file directly to recover it, "
                        "then open another project and delete this file.",
                        "Es gibt noch Transaktionsdateien. Bitte andere Editoren schließen. "
                        "Nach einem Absturz diese Datei zur Wiederherstellung direkt öffnen, "
                        "dann ein anderes Projekt öffnen und diese Datei löschen.",
                    ),
                )
            stat = path.lstat()
            if (
                path.is_symlink()
                or stat.st_size != request["size"]
                or datetime.fromtimestamp(stat.st_mtime, UTC).isoformat()
                != request["modified"]
            ):
                raise ApiError(
                    409,
                    "refused",
                    tr(
                        "The file changed. Check it again.",
                        "Die Datei wurde geändert. Bitte erneut prüfen.",
                    ),
                )
            return False

        self.folder.delete(name, guard)

    @contextmanager
    def _reserve(self, name: str, *, exact: bool = False) -> Generator[Path]:
        dest = self.folder.root / self.folder.unique_name(checked(name))
        if exact and dest.name != name:
            raise ApiError(
                409,
                "refused",
                tr(
                    "“{}” already exists. Open that file to continue editing, or import as a copy.",
                    "„{}“ existiert bereits. Öffne diese Datei zum Weiterarbeiten oder importiere als Kopie.",
                ).format(name),
            )
        with self._temporary("reserve") as work:
            work.mkdir(mode=0o700)
            marker = work / dest.name
            try:
                # The second name proves ownership even if the file is replaced.
                # On drives without hard links, leave an unprovable empty file hidden.
                marker.touch(exist_ok=False)
                try:
                    os.link(marker, dest)
                except OSError:
                    dest.touch(exist_ok=False)
                try:
                    yield dest
                except Exception:
                    if not self.projects.project.is_open_at(dest):
                        dest.unlink(missing_ok=True)
                    raise
            finally:
                marker.unlink(missing_ok=True)
                work.rmdir()

    @contextmanager
    def _temporary(self, kind: str) -> Generator[Path]:
        name = f".xknx-concept-{kind}-{os.getpid()}-{secrets.token_hex(16)}.part"
        path = self.folder.root / name
        _ACTIVE.add(path)
        try:
            yield path
        finally:
            _ACTIVE.discard(path)
            if kind == "copy":
                Path(f"{path}-journal").unlink(missing_ok=True)
                path.unlink(missing_ok=True)

    def _clean_leftovers(self) -> None:
        for path in self.folder.root.glob(".xknx-concept-*.part"):
            match = _STAGING.fullmatch(path.name)
            if match is None or path.is_symlink() or path in _ACTIVE:
                continue
            pid = int(match[2])
            if pid != os.getpid() and psutil.pid_exists(pid):
                continue
            with suppress(OSError):
                if match[1] == "reserve" and path.is_dir():
                    self._clean_reservation(path, pid)
                elif match[1] != "reserve" and path.is_file():
                    journal = Path(f"{path}-journal")
                    if match[1] == "copy" and not journal.is_symlink():
                        journal.unlink(missing_ok=True)
                    path.unlink()

    def _clean_reservation(self, work: Path, pid: int) -> None:
        for marker in work.iterdir():
            if (
                marker.is_symlink()
                or not marker.is_file()
                or marker.stat().st_size
                or marker.name != safe_name(marker.name)
                or marker.suffix.lower() not in _SUFFIXES
            ):
                continue
            dest = self.folder.root / marker.name
            for candidate in (
                dest,
                Path(f"{dest}.import-{pid}.old"),
                Path(f"{dest}.new-{pid}.old"),
            ):
                if (
                    not candidate.is_symlink()
                    and candidate.is_file()
                    and candidate.samefile(marker)
                ):
                    if candidate == dest:
                        # Keep temporary databases opened for recovery in another editor.
                        self.projects.project.remove_leftovers(dest, only_pid=pid)
                    candidate.unlink()
            marker.unlink()
        work.rmdir()

    @contextmanager
    def staging(self) -> Generator[tuple[Path, BinaryIO]]:
        with file_errors(), self._temporary("upload") as path:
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
            raise ApiError(
                422,
                "refused",
                tr(
                    "Enter a project name without a path.",
                    "Bitte einen Projektnamen ohne Pfad eingeben.",
                ),
            )
        with file_errors(), self._reserve(f"{name}.xknx") as dest:
            self.projects.new(dest, GroupAddressStyle.THREE_LEVEL, name)

    def open(
        self, request: OpenRequest, progress: Callable[[int, int, OpeningStep], None]
    ) -> None:
        path = self.folder.file(checked(request["name"]))
        if path is None or path.is_symlink():
            raise ApiError(
                404,
                "not_found",
                tr("Project file not found.", "Projektdatei nicht gefunden."),
            )
        self.open_path(path, request.get("password") or None, request["copy"], progress)

    def open_path(
        self,
        path: Path,
        password: str | None,
        copy: bool,
        progress: Callable[[int, int, OpeningStep], None],
    ) -> None:
        project = self.projects.project
        with file_errors(password_entered=bool(password)):
            if path.suffix.lower() == ".knxproj":
                suffix = " (Trial)" if copy else ""
                with self._reserve(f"{path.stem}{suffix}.xknx", exact=not copy) as dest:
                    progress(0, 0, "import")
                    previous = project.product_import_progress
                    project.product_import_progress = lambda done, total: progress(
                        done, total, "import"
                    )
                    try:
                        self.projects.import_knxproj(
                            path,
                            dest,
                            password=password,
                            project_password=None,
                            independent=copy,
                            cancel=self.cancel,
                        )
                    finally:
                        project.product_import_progress = previous
            elif path.stat().st_size < 100:
                # Shorter than the SQLite header. Opening it can initialize a
                # database in place before the project service rejects it.
                raise unreadable()
            elif copy:
                stem = re.sub(r"(?: \(Trial\)(?: \(\d+\))?)+$", "", path.stem)
                with self._reserve(f"{stem} (Trial).xknx") as dest:
                    progress(0, 0, "copy")
                    with self._temporary("copy") as staged:
                        if project.is_open_at(path):
                            project.copy_to(staged)
                        else:
                            snapshot(
                                path,
                                staged,
                                lambda done, total: progress(done, total, "copy"),
                            )
                        give_copy_new_guid(staged)
                        os.replace(staged, dest)
                    progress(0, 0, "open")
                    self.projects.open(dest, password)
            else:
                self.projects.open(path, password)
