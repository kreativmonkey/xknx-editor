"""Word-order independent search over the already loaded parts of a project."""

from __future__ import annotations

import re
from array import array
from collections import defaultdict
from sys import intern
from typing import TYPE_CHECKING, Literal

from editor_concept import contract as c
from xknxeditor.app.word_search import has_words, search_text, search_words

from .pages import TEXTS

if TYPE_CHECKING:
    from .pages import Pages
    from .views import Views


def close(word: str, token: str) -> bool:
    """One substitution or transposition, or up to two omitted letters in long words."""
    if len(word) < 4 or not word.isalpha():
        return False
    if len(word) == len(token):
        diff = [i for i, a in enumerate(word) if a != token[i]]
        return len(diff) <= 1 or (
            len(diff) == 2
            and diff[1] == diff[0] + 1
            and word[diff[0] : diff[1] + 1] == token[diff[0] : diff[1] + 1][::-1]
        )
    if abs(len(word) - len(token)) > (2 if len(word) >= 7 else 1):
        return False
    small, big = sorted((word, token), key=len)
    it = iter(big)
    return all(ch in it for ch in small)


type Row = tuple[str, c.Hit, str | None, tuple[str, ...], str]


class Index:
    def __init__(self, v: Views) -> None:
        self.rows: list[Row] = []
        self.slices: dict[int, slice] = {}
        self.words: dict[str, array[int]] = defaultdict(lambda: array("I"))
        for id, node in v.building.spaces.items():
            self.add(
                "space", str(id), node["name"], " / ".join(v.building.paths[id][:-1])
            )
        for id, node in v.building.devices.items():
            info = v.stored.get(id)
            self.add(
                "device",
                str(id),
                node["name"],
                " · ".join(
                    filter(
                        None,
                        [
                            node["address"],
                            node["description"],
                            *v.building.locations[id],
                            info.product_name if info else "",
                        ],
                    )
                ),
                node["address"],
            )
        for g in v.addresses.by_id.values():
            self.add(
                "group_address",
                str(g["id"]),
                g["name"] or g["address"],
                " · ".join([g["address"], *g["range"]]),
                g["address"],
            )

    def add(
        self,
        kind: Literal["space", "device", "point", "parameter", "group_address"],
        id: str,
        title: str,
        context: str,
        address: str | None = None,
        extra: str = "",
    ) -> None:
        text = search_text([title, context, extra])
        hit = c.Hit(kind=kind, id=id, title=title, context=context, exact=False)
        self.append(
            (
                text,
                hit,
                address,
                tuple(map(intern, set(re.findall(r"\w{3,}", text)))),
                extra,
            )
        )

    def append(self, row: Row) -> None:
        index = len(self.rows)
        for token in row[3]:
            self.words[token].append(index)
        self.rows.append(row)

    def retain(self, v: Views, old: Index, id: int) -> None:
        start = len(self.rows)
        context = self.context(v, id)
        titles = {pt["id"]: pt["label"] for pt in v.points[id] if pt["kind"] == "unit"}
        for row in old.rows[old.slices[id]]:
            _, hit, address, _, extra = row
            title = (
                titles.get(hit["id"], hit["title"])
                if hit["kind"] == "point"
                else hit["title"]
            )
            if hit["context"] == context and title == hit["title"]:
                self.append(row)
            else:
                self.add(hit["kind"], hit["id"], title, context, address, extra)
        self.slices[id] = slice(start, len(self.rows))

    def context(self, v: Views, id: int) -> str:
        node = v.building.devices[id]
        return " · ".join(
            filter(None, [node["address"], node["name"], *v.building.locations[id]])
        )

    def device(self, v: Views, id: int, pages: Pages) -> None:
        context = self.context(v, id)
        start = len(self.rows)
        for pt in v.points[id]:
            self.add(
                "point",
                pt["id"],
                pt["label"],
                context,
                extra=search_text(
                    f"{o['name']} {o['function']} {o['number']} {o['dpt'] or ''}"
                    for o in pt["objects"]
                ),
            )
        for page, rows in pages.rows.items():
            for row in rows:
                if row["kind"] not in (*TEXTS, "ruler"):
                    self.add(
                        "parameter",
                        f"{id}:{page}",
                        row["label"],
                        context,
                        extra=row["shown"],
                    )

        self.slices[id] = slice(start, len(self.rows))

    def search(self, q: str) -> list[c.Hit]:
        words = search_words(q)
        if not words:
            return []
        exact: list[c.Hit] = []
        found: list[c.Hit] = []
        fuzzy: list[c.Hit] = []
        matches: dict[str, set[int]] = {}
        for word in words:
            matches[word] = {
                idx
                for token, ids in self.words.items()
                if close(word, token)
                for idx in ids
            }
        for i, (text, hit, address, _, _) in enumerate(self.rows):
            if address == q.strip():
                exact.append({**hit, "exact": True})
            elif has_words(words, text):
                found.append(hit)
            elif all(w in text or i in matches[w] for w in words):
                fuzzy.append(hit)
        phrase = " ".join(words)

        def rank(hit: c.Hit) -> int:
            title = " ".join(search_words(hit["title"]))
            if title.startswith(phrase):
                return 0
            if phrase in title:
                return 1
            tokens = set(re.findall(r"\w+", title))
            return 2 if all(word in tokens for word in words) else 3

        found.sort(key=rank)
        return exact + found + fuzzy
