"""Mark the words that matched a palette result, using the editor's case folding."""

from imgui_bundle import imgui

from editor_shell.widgets.tokens import color_u32
from xknxeditor.app.word_search import Words


def spans(text: str, words: Words) -> list[tuple[int, int]]:
    folded = text.casefold()
    # A character can expand when folded, for example ß to ss.
    indices = [i for i, char in enumerate(text) for _ in char.casefold()]
    hits: list[tuple[int, int]] = []
    for word in words:
        at = folded.find(word)
        while word and at != -1:
            end = at + len(word)
            hits.append((indices[at], indices[end - 1] + 1))
            at = folded.find(word, end)
    return hits


def mark_matches(text: str, words: Words, start: imgui.ImVec2) -> None:
    y = start.y + imgui.get_text_line_height()
    for first, last in spans(text, words):
        left = start.x + imgui.calc_text_size(text[:first]).x
        right = start.x + imgui.calc_text_size(text[:last]).x
        imgui.get_window_draw_list().add_line(
            imgui.ImVec2(left, y), imgui.ImVec2(right, y), color_u32("accent.link")
        )
