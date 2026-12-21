"""Mass Linker retains link state for the duration of a bulk action."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, call

from editor_gui.plugins.project.object_linking import MassLinker


def test_bulk_link_reads_each_objects_links_once_and_tracks_successes() -> None:
    existing = SimpleNamespace(group_address_id=10, is_sending=False)
    sender = SimpleNamespace(group_address_id=20, is_sending=True)
    read = Mock(side_effect=[[existing], [sender], [existing]])
    # An initial rejection may be retried. The first successful link becomes the sender.
    link = Mock(side_effect=[None, 1, 2, 3])
    project = Mock(
        one_undo_step=lambda _label, **_kwargs: nullcontext(),
        get_links_for_com_object=read,
        link_com_object_to_ga=link,
    )
    log = Mock()
    linker = MassLinker(project, log)
    first = Mock(db_id=1)
    second = Mock(db_id=2)
    first.name = "First"
    second.name = "Second"
    count, errors = linker.link_existing(
        [
            (first, 10),
            (first, 11),
            (second, 21),
            (first, 11),
            (first, 11),
            (first, 12),
        ]
    )
    log.info.assert_called_once_with(
        "mass link object->GA", plugin="project", linked=3, errors=3
    )
    assert count == 3
    assert errors == [
        "First: already linked",
        "First: link failed",
        "First: already linked",
    ]
    assert read.call_args_list == [call(1), call(2)]
    assert link.call_args_list == [
        call(1, 11, is_sending=True),
        call(2, 21, is_sending=False),
        call(1, 11, is_sending=True),
        call(1, 12, is_sending=False),
    ]
    assert linker.link_existing([(first, 10)]) == (0, ["First: already linked"])
    assert read.call_args_list == [call(1), call(2), call(1)]
