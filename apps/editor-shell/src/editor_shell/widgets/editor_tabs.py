"""The editor tab bar of the shell, with preview tabs.

A single click in a list opens an object in *the* preview tab (italic title); the next single
click replaces it. A double-click on the tab, its "Pin" button, Enter in the list or the first
edit makes it a normal tab. An object is open at most once; opening it again activates its tab.

:class:`EditorTabs` is a plain dataclass: the state logic (``open``, ``close``, ``pin``,
``activate``) needs no imgui, :meth:`EditorTabs.render` draws the bar and reports what the user
did as :class:`TabEvents`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from editor_gui.widgets.dpi import px
from editor_gui.widgets.fonts import styled_font
from imgui_bundle import imgui

from editor_shell.strings import S
from editor_shell.widgets.text import fit_text
from editor_shell.widgets.tokens import (
    TypeStyle,
    color,
    color_u32,
    push_type,
    space,
    touch_height,
)

Rect = tuple[float, float, float, float]  # left, top, right, bottom in screen pixels

_TAB_WIDTH = 200.0
_CLOSE = ""
_OPEN_TABS = ""
_OVERFLOW_POPUP = "##open_editor_tabs"
TAB_PAYLOAD = "XKNX_EDITOR_TAB"
# The Python payload carries an integer id. Keep the corresponding tab key for drop targets.
_dragged: tuple[int, str] | None = None


def pin_interval() -> float:
    """Allow two clicks through slow browser frames, including a preview redraw."""
    return max(0.5, imgui.get_io().mouse_double_click_time)


class PreviewClicks:
    """Pair consecutive completed clicks by target across redraws and slow frames."""

    def __init__(self) -> None:
        self._pressed: tuple[object, float, bool] | None = None
        self._last: tuple[object, float, float] | None = None

    def reset(self) -> None:
        self._pressed = self._last = None

    def press(self, target: object) -> None:
        io = imgui.get_io()
        now = float(io.mouse_clicked_time[0])
        last = self._last
        # On press ImGui still has the preceding release, even if it happened
        # outside this widget. By the time the button fires it is overwritten.
        double = (
            last is not None
            and last[0] == target
            and last[2] == io.mouse_released_time[0]
            and max(io.mouse_clicked_time[1:]) < last[1]
            and 0 < now - last[1] <= pin_interval()
        )
        self._pressed = target, now, double
        self._last = None

    def release(self, target: object) -> bool | None:
        """Return whether to pin, or None for a drag or an unmatched release."""
        io = imgui.get_io()
        pressed = self._pressed
        self._pressed = None
        if (
            pressed is None
            or pressed[0] != target
            or pressed[1] != io.mouse_clicked_time[0]
            or imgui.internal.is_mouse_drag_past_threshold(0)
        ):
            return None
        if not pressed[2]:
            self._last = target, pressed[1], float(io.mouse_released_time[0])
        return pressed[2]


def dragged_tab_key() -> str | None:
    """The key carried by the current editor tab drag payload, if any."""
    payload = imgui.get_drag_drop_payload_py_id()
    if (
        payload is not None
        and _dragged is not None
        and (payload.type, payload.data_id) == (TAB_PAYLOAD, _dragged[0])
    ):
        return _dragged[1]
    return None


@dataclass
class Tab:
    key: str
    title: str
    pinned: bool = False


@dataclass
class TabEvents:
    activated: str | None = None
    closed: str | None = None
    pinned: str | None = None
    moved: tuple[str, int] | None = None


@dataclass
class TabGeometry:
    """Where a tab's parts were drawn in the last frame (screen coordinates)."""

    body: Rect
    close: Rect
    pin: Rect | None


def reveal_scroll(scroll: float, left: float, right: float, view: float) -> float:
    """The horizontal scroll that brings the span ``left``..``right`` (content coordinates)
    into a view ``view`` wide, moving as little as possible."""
    if left < scroll:
        return left
    if right > scroll + view:
        return right - view
    return scroll


@dataclass
class EditorTabs:
    tabs: list[Tab] = field(default_factory=lambda: [])
    active: str | None = None
    dirty: bool = field(default=False, init=False, repr=False, compare=False)
    geometry: dict[str, TabGeometry] = field(
        default_factory=lambda: {}, init=False, repr=False
    )
    view: tuple[float, float] = field(default=(0.0, 0.0), init=False, repr=False)
    _clicks: PreviewClicks = field(
        default_factory=PreviewClicks, init=False, repr=False, compare=False
    )
    _tip_until: tuple[str, float] = field(default=("", 0.0), init=False, repr=False)
    _flash: tuple[str, float] = field(default=("", 0.0), init=False, repr=False)
    # Frames left to bring the active tab into view (the scroll limit only grows a frame after
    # a tab was added).
    _reveal: int = field(default=0, init=False, repr=False)

    # --- state ---

    def _find(self, key: str) -> int:
        return next((i for i, tab in enumerate(self.tabs) if tab.key == key), -1)

    def open(self, key: str, title: str, *, pin: bool) -> None:
        """Open ``key``: activate its tab, or add one (a preview tab takes the place of the old
        preview tab). ``pin`` makes the tab a normal one."""
        index = self._find(key)
        if index >= 0:
            self.rename(key, title)
            if pin:
                self.pin(key)
        else:
            self.dirty = True
            tab = Tab(key, title, pinned=pin)
            preview = next((i for i, t in enumerate(self.tabs) if not t.pinned), -1)
            if not pin and preview >= 0:
                self.tabs[preview] = tab
            else:
                self.tabs.append(tab)
        self.activate(key)

    def activate(self, key: str) -> None:
        if self._find(key) >= 0:
            if self.active != key:
                self.active = key
                self.dirty = True
            self._reveal = 4

    def clear_active(self) -> None:
        if self.active is not None:
            self.active = None
            self.dirty = True

    def rename(self, key: str, title: str) -> None:
        index = self._find(key)
        if index >= 0 and self.tabs[index].title != title:
            self.tabs[index].title = title
            self.dirty = True

    def flash(self, key: str) -> None:
        if imgui.get_current_context() is not None:  # pyright: ignore[reportUnnecessaryComparison]
            self._flash = (key, imgui.get_time() + 0.35)

    def pin(self, key: str) -> None:
        index = self._find(key)
        if index >= 0 and not self.tabs[index].pinned:
            self.tabs[index].pinned = True
            self.dirty = True

    def move(self, key: str, index: int) -> None:
        """Move an open tab to the zero-based final index, clamped to the strip."""
        source = self._find(key)
        if source < 0:
            raise ValueError(f"no tab {key!r}")
        target = max(0, min(index, len(self.tabs) - 1))
        if source != target:
            self.tabs.insert(target, self.tabs.pop(source))
            self.dirty = True
            self._reveal = 4

    def cycle(self, step: int) -> str | None:
        """The next tab in strip order, wrapping at either end."""
        if not self.tabs:
            return None
        current = self._find(self.active) if self.active is not None else -1
        if current < 0:
            return self.tabs[0 if step > 0 else -1].key
        index = (current + step) % len(self.tabs)
        return self.tabs[index].key

    def close(self, key: str) -> None:
        """Close ``key``; if it was active, its right neighbour (else its left one) is."""
        index = self._find(key)
        if index < 0:
            return
        if self.active is not None and index <= self._find(self.active):
            self._reveal = 4
        del self.tabs[index]
        self.dirty = True
        if self.active == key:
            neighbour = self.tabs[index] if index < len(self.tabs) else None
            if neighbour is None and self.tabs:
                neighbour = self.tabs[-1]
            self.active = neighbour.key if neighbour else None

    def _title_tip(self, tab: Tab, shown: str, hovered: bool) -> None:
        """The full title of a truncated tab on hover and after a long press."""
        if shown == tab.title:
            return
        now = imgui.get_time()
        if hovered and imgui.is_mouse_clicked(imgui.MouseButton_.right):
            self._tip_until = (tab.key, now + 1.5)
        held = self._tip_until[0] == tab.key and now < self._tip_until[1]
        if hovered or held:
            imgui.set_tooltip(tab.title)

    # --- rendering ---

    def preferred_width(self) -> float:
        """Leave two tabs visible before spending room on quick actions."""
        return (
            2 * px(_TAB_WIDTH) + space(0.5) if len(self.tabs) > 1 else px(_TAB_WIDTH)
        ) + 2 * space(1)

    def render(
        self,
        *,
        reserve: float = 0,
        context_menu: Callable[[str], None] | None = None,
        group: bool = False,
        focused: bool = True,
        apply_navigation: bool = True,
    ) -> TabEvents:
        """Draw the tab bar. The shell can apply activation and closing after the current edit."""
        events = TabEvents()
        if not self.tabs and not group:
            self.geometry.clear()
            return events
        height = touch_height(34.0)
        tab_h = height if height > px(34.0) else height - px(4.0)
        gap = space(0.5)
        width = px(_TAB_WIDTH)
        padding = space(1)
        room = max(1.0, imgui.get_content_region_avail().x - reserve)
        if 1 <= len(self.tabs) <= 2:
            # Give translated pin labels room without hiding the second tab in a split.
            available = (room - 2 * padding - gap * (len(self.tabs) - 1)) / len(
                self.tabs
            )
            width = min(px(240), max(px(128), available))
        overflow = len(self.tabs) * (width + gap) - gap + 2 * padding > room
        scrollbar = px(12.0 if height > px(34.0) else 6.0)
        imgui.push_style_color(imgui.Col_.child_bg, color("bg.canvas"))
        imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(padding, 0))
        imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(gap, 0))
        imgui.push_style_var(imgui.StyleVar_.scrollbar_size, scrollbar)
        shown = imgui.begin_child(
            "##editor_tabs",
            imgui.ImVec2(
                max(1.0, room - height) if overflow else room,
                height + scrollbar if overflow else height,
            ),
            imgui.ChildFlags_.always_use_window_padding,
            (
                imgui.WindowFlags_.horizontal_scrollbar
                | imgui.WindowFlags_.always_horizontal_scrollbar
            )
            if overflow
            else imgui.WindowFlags_.no_scrollbar,
        )
        if shown:
            self._draw(events, width, tab_h, height, gap, context_menu, group, focused)
        imgui.end_child()
        imgui.pop_style_var(3)
        imgui.pop_style_color()
        if overflow:
            imgui.same_line(0, 0)
            self._overflow(events, height, focused=focused)
        elif imgui.begin_popup(_OVERFLOW_POPUP):
            imgui.close_current_popup()
            imgui.end_popup()
        if apply_navigation:
            if events.activated is not None:
                self.activate(events.activated)
            if events.closed is not None:
                self.close(events.closed)
        return events

    def _draw(
        self,
        events: TabEvents,
        width: float,
        tab_h: float,
        bar_h: float,
        gap: float,
        context_menu: Callable[[str], None] | None,
        group: bool,
        focused: bool,
    ) -> None:
        window = imgui.get_window_pos()
        view_w = imgui.get_window_width()
        scroll = imgui.get_scroll_x()
        pad = imgui.get_style().window_padding.x
        if view_w != self.view[1] - self.view[0]:
            self._reveal = 4
        self.view = (window.x, window.x + view_w)
        # ImGui handles the horizontal axis and Shift+wheel. Map plain wheel to sideways too.
        io = imgui.get_io()
        if (io.mouse_wheel or io.mouse_wheel_h) and imgui.is_window_hovered():
            self._reveal = 0
            if not io.key_shift and io.mouse_wheel:
                imgui.set_scroll_x(max(scroll - io.mouse_wheel * px(60.0), 0.0))
        if self._reveal:
            self._reveal -= 1
            index = self._find(self.active) if self.active else -1
            if index >= 0 and view_w > 0:
                left = index * (width + gap)
                target = reveal_scroll(scroll, left, left + width + 2 * pad, view_w)
                if target == scroll:
                    self._reveal = 0
                else:
                    imgui.set_scroll_x(target)
        self.geometry = {}
        draw = imgui.get_window_draw_list()
        left = window.x + pad - scroll
        for index, tab in enumerate(list(self.tabs)):
            imgui.set_cursor_pos(
                imgui.ImVec2(pad + index * (width + gap), bar_h - tab_h)
            )
            at = imgui.get_cursor_screen_pos()
            self._tab(
                tab, events, draw, at.x, at.y, width, tab_h, context_menu, focused
            )
        self._drop(events, draw, left, width, gap, window.y + bar_h, group)
        draw.add_line(
            imgui.ImVec2(window.x, window.y + bar_h - 1),
            imgui.ImVec2(window.x + view_w, window.y + bar_h - 1),
            color_u32("border.subtle"),
        )

    def _drop(
        self,
        events: TabEvents,
        draw: imgui.ImDrawList,
        left: float,
        width: float,
        gap: float,
        bottom: float,
        group: bool,
    ) -> None:
        key = dragged_tab_key()
        source = self._find(key) if key is not None else -1
        if key is None or (source < 0 and not group):
            return
        low, high = draw.get_clip_rect_min(), draw.get_clip_rect_max()
        high.y = min(high.y, bottom)
        if not imgui.internal.begin_drag_drop_target_custom(
            imgui.internal.ImRect(low, high), imgui.get_id("##tab_insertion")
        ):
            return
        mouse_x = imgui.get_mouse_pos().x
        stride = width + gap
        boundary = min(
            len(self.tabs), max(0, int((mouse_x - left + width / 2) / stride))
        )
        marker_x = min(high.x - 1, max(low.x + 1, left + boundary * stride - gap / 2))
        draw.add_line(
            imgui.ImVec2(marker_x, low.y),
            imgui.ImVec2(marker_x, high.y),
            color_u32("accent"),
            px(2.0),
        )
        if (
            imgui.accept_drag_drop_payload_py_id(
                TAB_PAYLOAD, imgui.DragDropFlags_.accept_no_draw_default_rect
            )
            is not None
        ):  # pyright: ignore[reportUnnecessaryComparison]
            index = boundary - (0 <= source < boundary)
            if group:
                events.moved = (key, index)
            else:
                self.move(key, index)
        imgui.end_drag_drop_target()

    def _overflow(self, events: TabEvents, height: float, *, focused: bool) -> None:
        """Show all tabs in strip order with an independent close button on each row."""
        if imgui.button(f"{_OPEN_TABS}##open_tabs", imgui.ImVec2(height, height)):
            imgui.open_popup(_OVERFLOW_POPUP)
        imgui.set_item_tooltip(S.SHELL_OPEN_TABS)
        high = imgui.get_item_rect_max()
        imgui.set_next_window_pos(high, imgui.Cond_.always, imgui.ImVec2(1, 0))
        imgui.set_next_window_size_constraints(
            imgui.ImVec2(px(220), 0), imgui.ImVec2(px(320), px(420))
        )
        if not imgui.begin_popup(_OVERFLOW_POPUP):
            return
        imgui.text_unformatted(S.SHELL_OPEN_TABS)
        imgui.separator()
        row_h = touch_height(24.0)
        for tab in list(self.tabs):
            imgui.push_id(tab.key)
            if not tab.pinned:
                italic = styled_font(False, True) or imgui.get_font()
                imgui.push_font(italic, 0.0)
            room = (
                imgui.get_content_region_avail().x
                - row_h
                - imgui.get_style().item_spacing.x
            )
            label = fit_text(tab.title, max(0.0, room))
            pressed, _selected = imgui.selectable(
                f"{label}##open",
                tab.key == self.active,
                0,
                imgui.ImVec2(max(room, 1.0), row_h),
            )
            if not tab.pinned:
                imgui.pop_font()
            if pressed and (tab.key != self.active or not focused):
                events.activated = tab.key
            imgui.same_line()
            if imgui.button(f"{_CLOSE}##close", imgui.ImVec2(row_h, row_h)):
                events.closed = tab.key
            imgui.set_item_tooltip(S.SHELL_CLOSE_TAB)
            imgui.pop_id()
        imgui.end_popup()

    def _tab(
        self,
        tab: Tab,
        events: TabEvents,
        draw: imgui.ImDrawList,
        x: float,
        top: float,
        width: float,
        height: float,
        context_menu: Callable[[str], None] | None,
        focused: bool,
    ) -> None:
        is_active = tab.key == self.active
        small = height <= px(34.0)
        close_w = px(20.0) if small else px(44.0)
        close_h = height - px(10.0) if small else height
        with push_type(TypeStyle.caption):
            pin_w = (
                0.0
                if tab.pinned
                else max(
                    imgui.calc_text_size(S.SHELL_PIN).x + 2 * space(2 if small else 3),
                    px(44.0) if not small else 0.0,
                )
            )
            pin_w = min(pin_w, width - close_w - px(36))
            body_w = width - close_w - pin_w
            imgui.set_cursor_screen_pos(imgui.ImVec2(x, top))
            pressed = imgui.invisible_button(
                f"##tab_{tab.key}", imgui.ImVec2(body_w, height)
            )
            body_hot = imgui.is_item_hovered()
            if imgui.is_item_clicked():
                self._clicks.press(tab.key)
            double = (
                pressed and imgui.is_mouse_released(0) and self._clicks.release(tab.key)
            )
            if pressed and (not is_active or not focused):
                events.activated = tab.key
            if imgui.begin_drag_drop_source(
                imgui.DragDropFlags_.source_no_preview_tooltip
            ):
                global _dragged
                _dragged = (id(tab), tab.key)
                imgui.set_drag_drop_payload_py_id(TAB_PAYLOAD, _dragged[0])
                imgui.end_drag_drop_source()
            if context_menu is not None and imgui.begin_popup_context_item():
                context_menu(tab.key)
                imgui.end_popup()
            if double and not tab.pinned:
                self.pin(tab.key)
                events.pinned = tab.key
            body = (x, top, x + body_w, top + height)
            pin_rect: Rect | None = None
            pin_pressed = False
            pin_hot = False
            if not tab.pinned:
                imgui.set_cursor_screen_pos(imgui.ImVec2(x + body_w, top))
                pin_pressed = imgui.invisible_button(
                    f"##pin_{tab.key}", imgui.ImVec2(pin_w, height)
                )
                imgui.set_item_tooltip(S.SHELL_PIN_HINT)
                pin_hot = imgui.is_item_hovered()
                pin_rect = (x + body_w, top, x + body_w + pin_w, top + height)
            imgui.set_cursor_screen_pos(imgui.ImVec2(x + body_w + pin_w, top))
            closed = imgui.invisible_button(
                f"##close_{tab.key}", imgui.ImVec2(close_w, height)
            )
            close_hot = imgui.is_item_hovered()
            close_rect = (x + body_w + pin_w, top, x + width, top + height)
            self.geometry[tab.key] = TabGeometry(body, close_rect, pin_rect)

            right = x + width
            flashed = self._flash[0] == tab.key and imgui.get_time() < self._flash[1]
            if is_active or flashed:
                draw.add_rect_filled(
                    imgui.ImVec2(x, top),
                    imgui.ImVec2(right, top + height + 1),
                    color_u32("bg.selected" if flashed else "bg.surface"),
                    px(6.0),
                    imgui.ImDrawFlags_.round_top,
                )
                if focused:
                    draw.add_rect_filled(
                        imgui.ImVec2(x, top),
                        imgui.ImVec2(right, top + px(2.0)),
                        color_u32("accent"),
                    )
            elif body_hot:
                draw.add_rect_filled(
                    imgui.ImVec2(x, top),
                    imgui.ImVec2(right, top + height),
                    color_u32("bg.hover"),
                    px(6.0),
                    imgui.ImDrawFlags_.round_top,
                )
            role = "text.primary" if is_active else "text.secondary"
            line = imgui.get_text_line_height()
            text_y = top + (height - line) / 2
            title_x = x + space(3)
            if tab.pinned:
                title = fit_text(tab.title, body_w - 2 * space(3))
                draw.add_text(imgui.ImVec2(title_x, text_y), color_u32(role), title)
            else:
                # A preview tab: the title in italic.
                italic = styled_font(False, True) or imgui.get_font()
                imgui.push_font(italic, 0.0)
                title = fit_text(tab.title, body_w - 2 * space(3))
                draw.add_text(imgui.ImVec2(title_x, text_y), color_u32(role), title)
                imgui.pop_font()
                pin_label = fit_text(S.SHELL_PIN, pin_w - space(1))
                pin_x = x + body_w + (pin_w - imgui.calc_text_size(pin_label).x) / 2
                if pin_hot:
                    draw.add_rect_filled(
                        imgui.ImVec2(x + body_w, top + px(3.0)),
                        imgui.ImVec2(x + body_w + pin_w, top + height - px(3.0)),
                        color_u32("bg.raised"),
                        px(4.0),
                    )
                draw.add_text(
                    imgui.ImVec2(pin_x, text_y), color_u32("accent.link"), pin_label
                )
            self._title_tip(tab, title, body_hot)
            if close_hot:
                half = min(close_w, close_h) / 2 - px(2.0)
                cx = x + body_w + pin_w + close_w / 2
                cy = top + height / 2
                draw.add_rect_filled(
                    imgui.ImVec2(cx - half, cy - half),
                    imgui.ImVec2(cx + half, cy + half),
                    color_u32("bg.raised"),
                    px(4.0),
                )
            glyph = imgui.calc_text_size(_CLOSE)
            draw.add_text(
                imgui.ImVec2(
                    x + body_w + pin_w + (close_w - glyph.x) / 2,
                    top + (height - glyph.y) / 2,
                ),
                color_u32("text.primary" if close_hot else "text.secondary"),
                _CLOSE,
            )
        if pin_pressed:
            self.pin(tab.key)
            events.pinned = tab.key
        if closed:
            events.closed = tab.key
