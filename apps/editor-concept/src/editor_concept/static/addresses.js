import { api, button, dispose, el, input, item, mount, title, windowed } from "./ui.js"
import { count, t } from "./words.js"

const rowHeight = 60
// Small projects start unfolded, large ones with their main groups only.
const small = 100

// The groups as they are nested, two, three or any number of levels deep. A
// text to search in holds the names above it, so a group's name finds all of it.
function tree(ranges, list) {
  const nodes = new Map(
    ranges.map((r) => [r.id, { r, folders: [], addresses: [], text: (r.address + " " + r.name).toLowerCase() }]),
  )
  const root = { folders: [], addresses: [] }
  for (const node of nodes.values()) (nodes.get(node.r.parent_id) ?? root).folders.push(node)
  for (const g of list)
    (nodes.get(g.range_id) ?? root).addresses.push({
      g,
      text: [g.address, g.name, g.dpt, ...g.range].join(" ").toLowerCase(),
    })
  return root
}
// The rows in view, and how many addresses each folder holds of those searched.
function flatten(root, words, isOpen) {
  const found = (x) => words.every((w) => x.text.includes(w))
  const walk = (node, depth) => {
    const rows = []
    let total = 0
    for (const folder of node.folders) {
      const inside = walk(folder, depth + 1)
      total += inside.total
      if (words.length && !inside.rows.length && !found(folder)) continue
      const open = isOpen(folder.r.id)
      rows.push({ folder, depth, open, total: inside.total })
      if (open) rows.push(...inside.rows)
    }
    const own = node.addresses.filter(found)
    for (const { g } of own) rows.push({ g, depth })
    return { rows, total: total + own.length }
  }
  return walk(root, 0)
}
export async function addressTree({ r, go }) {
  const [list, ranges] = await Promise.all([api("group-addresses"), api("group-ranges")])
  const root = tree(ranges, list)
  // Kept with the page, so that coming back finds it as it was left.
  r.folds ??= {}
  const query = input("search", t("Adresse, Name, DPT oder Gruppe"), r.query)
  const typing = document.activeElement?.matches(".addressSearch")
  query.classList.add("addressSearch")
  // While searching every match shows, what is folded then counts for this search only.
  let folds = r.query ? {} : r.folds
  const isOpen = (id) => folds[id] ?? (!!query.value.trim() || list.length <= small)
  const result = el("span", "hint")
  result.role = "status"
  const box = el("div", "window folders")

  function entry({ folder, g, depth, open, total }) {
    const level = " level" + Math.min(depth, 5)
    if (g) {
      const b = item(
        g.address + " · " + (g.name || t("Ohne Namen")),
        [g.dpt && "DPT " + g.dpt, count(g.links, "Teilnehmer", "Teilnehmer")].filter(Boolean).join(" · "),
        "layers",
        () => go({ kind: "groups", id: g.id }),
      )
      b.className += level
      return b
    }
    const { id, address, label } = folder.r
    const name = [address, label || t("Ohne Namen")].filter(Boolean).join(" · ")
    const number = count(total, "Adresse", "Adressen")
    const b = button(name + " · " + number, open ? "down" : "right", () => fold({ [id]: !open }, id), "folder" + level, true)
    b.ariaExpanded = String(open)
    b.dataset.folder = id
    b.append(el("b", "grow clip", name), el("small", "", number))
    return b
  }
  function fold(change, id) {
    Object.assign(folds, change)
    fill()
    box.querySelector(`[data-folder="${id}"]`)?.focus({ preventScroll: true })
  }
  function fill() {
    const scroller = box.closest(".work")
    const top = scroller.scrollTop
    const words = query.value.toLowerCase().split(/\s+/).filter(Boolean)
    const { rows, total } = flatten(root, words, isOpen)
    result.textContent = count(total, "Adresse", "Adressen")
    dispose(box)
    box.replaceChildren(windowed(rows, rowHeight, entry))
    mount(box)
    // The page was shorter for a moment, which moved it.
    scroller.scrollTop = top
    scroller.dispatchEvent(new Event("scroll"))
  }
  query.oninput = () => {
    if (!r.query !== !query.value) folds = query.value ? {} : r.folds
    r.query = query.value
    fill()
  }
  box.mount = () => {
    fill()
    if (typing) query.focus({ preventScroll: true })
  }
  const all = (open) => () => {
    for (const { id } of ranges) folds[id] = open
    fill()
  }
  return [
    title(t("Gruppenadressen"), result),
    query,
    ranges.length > 0 &&
      el(
        "div",
        "row",
        button(t("Alle aufklappen"), "down", all(true)),
        button(t("Alle zuklappen"), "right", all(false)),
      ),
    box,
  ].filter(Boolean)
}
