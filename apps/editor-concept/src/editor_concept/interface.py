"""What the editor's launcher finds of this package."""

from xknxeditor.app.interfaces import Interface, Start


def _start(arguments: Start) -> None:
    from editor_concept.app import start

    start(arguments)


INTERFACE = Interface("concept", lambda: "Concept (Preview)", _start)
