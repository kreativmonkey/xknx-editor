import {
  actionMenu, api, button, close, dialog, dispose, el, hint, input, item, mount, pop,
  row, title, windowed,
} from "./ui.js"
import { count, t } from "./words.js"

const addressName = (g) => g.address + " · " + (g.name || t("Ohne Namen"))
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
function flatten(root, words, isOpen, unlinked) {
  const found = (x) => words.every((w) => x.text.includes(w))
  const hits = []
  let free = 0
  const walk = (node, depth) => {
    const rows = []
    let total = 0
    for (const folder of node.folders) {
      const inside = walk(folder, depth + 1)
      total += inside.total
      if (unlinked ? !inside.total : words.length && !inside.rows.length && !found(folder)) continue
      const open = isOpen(folder.r.id)
      rows.push({ folder, depth, open, total: inside.total })
      if (open) rows.push(...inside.rows)
    }
    const own = node.addresses.filter((x) => {
      if (!found(x)) return false
      if (!x.g.links) free++
      else if (unlinked) return false
      hits.push(x.g.id)
      return true
    })
    for (const { g } of own) rows.push({ g, depth })
    return { rows, total: total + own.length }
  }
  return { ...walk(root, 0), hits, free }
}
export async function addressTree(ctx) {
  const { r, go } = ctx
  const [list, ranges] = await Promise.all([api("group-addresses"), api("group-ranges")])
  const root = tree(ranges, list)
  r.folds ??= {}
  if (r.revealRange) {
    const parents = new Map(ranges.map((x) => [x.id, x.parent_id]))
    for (let id = r.range; id != null; id = parents.get(id)) r.folds[id] = true
  }
  const query = input("search", t("Adresse, Name, DPT oder Gruppe"), r.query)
  const typing = document.activeElement?.matches(".addressSearch")
  query.classList.add("addressSearch")
  const searching = () => r.unlinked || !!query.value.trim()
  let folds = searching() ? {} : r.folds
  const isOpen = (id) => folds[id] ?? (searching() || list.length <= small)
  const result = el("span", "hint")
  result.role = "status"
  const box = el("div", "window folders")
  let rows, hits
  const chosen = new Set(r.chosen)
  const filter = button(t("Nicht verbunden"), null, () => {
    r.unlinked = !r.unlinked
    r.selecting = false
    chosen.clear()
    folds = searching() ? {} : r.folds
    fill()
  }, "outline addressFilter")
  const select = button(t(r.selecting ? "Abbrechen" : "Auswählen"), null, () => {
    r.selecting = !r.selecting
    chosen.clear()
    fill()
  }, "outline")
  const allHits = button(t("Alle Treffer"), null, () => {
    for (const id of hits) chosen.add(id)
    fill()
  })
  const remove = button(t("Löschen …"), null, () => {
    r.nextIndex = rows.findIndex(({ g }) => g && chosen.has(g.id))
    removeAddresses(ctx, [...chosen])
  }, "outline removeSelected")
  function selection() {
    r.chosen = [...chosen]
    remove.disabled = !chosen.size
    remove.textContent = remove.ariaLabel = t("Löschen …") + " (" + chosen.size + ")"
  }
  function entry({ folder, g, depth, open, total }, index) {
    const level = " level" + Math.min(depth, 5)
    let b, check, reason
    if (g) {
      const used = !g.links && g.uses?.length
      b = item(addressName(g), [
        used && t("Verwendet"), g.dpt && "DPT " + g.dpt, count(g.links, "Teilnehmer", "Teilnehmer"),
      ].filter(Boolean).join(" · "), "layers", () => go({ kind: "groups", id: g.id }))
      b.className += level
      if (used) {
        b.classList.add("otherUse")
        b.title += " · " + g.uses.join(" · ")
      }
      if (r.selecting) {
        check = input("checkbox", addressName(g))
        check.checked = chosen.has(g.id)
        check.onchange = () => {
          if (check.checked) chosen.add(g.id)
          else chosen.delete(g.id)
          selection()
        }
      }
    } else {
      const { id, address, label } = folder.r
      const name = [address, label || t("Ohne Namen")].filter(Boolean).join(" · ")
      const number = count(total, "Adresse", "Adressen")
      b = button(name + " · " + number, open ? "down" : "right", () => fold({ [id]: !open }, id), "folder" + level, true)
      b.ariaExpanded = String(open)
      b.dataset.folder = id
      if (r.range === id) b.ariaCurrent = "true"
      b.append(el("b", "grow clip", name), el("small", "", number))
      if (folder.folders.length || folder.addresses.length) reason = t("Nur leere Gruppen können gelöscht werden.")
    }
    function ask() {
      r.nextIndex = index
      removeAddresses(ctx, g ? [g.id] : [], null, folder?.r.id)
    }
    const menu = actionMenu(t("Weitere Aktionen") + " · " + b.ariaLabel, [
      [t("Löschen …"), "trash", ask, reason],
    ], {
      subject: () => g ? "address-" + g.id : "range-" + folder.r.id,
      current: () => ctx.onRoute() && ctx.tree.revision === ctx.state.revision,
    })
    const line = row(check && el("label", "addressTick", check), b, menu)
    line.oncontextmenu = (e) => {
      if (e.target.closest("input,textarea")) return
      e.preventDefault()
      menu.openAt(e)
    }
    line.onkeydown = (e) => {
      if (e.target === check) return
      if (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) {
        e.preventDefault()
        if (!e.repeat) menu.click()
      } else if (e.key === "Delete") {
        e.preventDefault()
        if (!e.repeat && !reason) ask()
      }
    }
    return line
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
    const flat = flatten(root, words, isOpen, r.unlinked)
    rows = flat.rows
    hits = flat.hits
    result.textContent = count(hits.length, "Adresse", "Adressen")
    filter.ariaPressed = String(!!r.unlinked)
    filter.textContent = filter.ariaLabel = t("Nicht verbunden") + " (" + flat.free + ")"
    select.hidden = !r.unlinked
    select.textContent = select.ariaLabel = t(r.selecting ? "Abbrechen" : "Auswählen")
    allHits.hidden = remove.hidden = !r.selecting
    allHits.disabled = !hits.length
    if (chosen.size) {
      const available = new Set(hits)
      for (const id of chosen) if (!available.has(id)) chosen.delete(id)
    }
    selection()
    dispose(box)
    box.replaceChildren(rows.length ? windowed(rows, rowHeight, entry) : hint(t("Keine Treffer")))
    mount(box)
    scroller.scrollTop = top
    scroller.dispatchEvent(new Event("scroll"))
  }
  query.oninput = () => {
    r.query = query.value
    folds = searching() ? {} : r.folds
    fill()
  }
  box.mount = () => {
    fill()
    if (typing) query.focus({ preventScroll: true })
  }
  box.reveal = () => {
    if (!r.revealRange && !r.afterRemoval) return
    const index = r.revealRange ? rows.findIndex((x) => x.folder?.r.id === r.range)
      : Math.min(r.nextIndex ?? 0, rows.length - 1)
    delete r.revealRange
    delete r.afterRemoval
    const work = box.closest(".work")
    const target = () => box.querySelector(`[data-index="${index}"] :is(.folder,.option)`)
    if (index >= 0 && !target()) {
      work.scrollTop += box.getBoundingClientRect().top - work.getBoundingClientRect().top + index * rowHeight
      work.dispatchEvent(new Event("scroll"))
    }
    const focus = target() || query
    focus.focus({ preventScroll: true })
    focus.scrollIntoView({ block: "nearest" })
  }
  const all = (open) => () => {
    for (const { id } of ranges) folds[id] = open
    fill()
  }
  return [
    title(t("Gruppenadressen"), result),
    query,
    el("div", "row addressTools", filter, select, allHits, remove,
      ranges.length > 0 && button(t("Alle aufklappen"), "down", all(true)),
      ranges.length > 0 && button(t("Alle zuklappen"), "right", all(false))),
    box,
  ]
}

// A confirmation owns its selection and revision. Never add new search hits
// while it is open, or carry approval across a change to the project.
export function removeAddresses(ctx, ids, back, rangeId) {
  const group = rangeId != null
  const many = ids.length > 1
  const path = group ? "group-ranges/" + rangeId + "/remove" : "group-addresses/remove"
  const cancel = button(t("Abbrechen"), null, back || close, "outline cancel")
  const confirm = button(t("Löschen"), "trash", save, "outline removeConfirm")
  const affected = el("div", "affected")
  const warning = hint("")
  warning.role = "alert"
  const form = el("form", "", affected, warning, row(cancel, confirm))
  form.onsubmit = (e) => e.preventDefault()
  let revision, request = 0
  confirm.onkeydown = (event) => {
    if (event.repeat) event.preventDefault()
  }
  async function save(event) {
    if (event.detail > 1 || confirm.disabled) return
    confirm.disabled = true
    try {
      const result = await ctx.edit(path, group ? { revision } : { revision, ids }, () => {
        if (ctx.onRoute()) ctx.r.afterRemoval = true
      })
      if (!result) confirm.disabled = false
    } catch (e) {
      if (e.code !== "refused") throw e
      warning.textContent = e.text
      confirm.disabled = false
    }
  }
  form.refresh = async (next) => {
    if (next === revision) return
    const serial = ++request
    confirm.disabled = true
    cancel.focus()
    const current = () => serial === request && form.isConnected && dialog.open
    try {
      const rows = []
      if (group) {
        const [ranges, addresses] = await Promise.all([api("group-ranges"), api("group-addresses")])
        if (!current()) return
        const folder = ranges.find((x) => x.id === rangeId)
        if (!folder) return close()
        rows.push(el("strong", "", folder.address + " " + folder.name))
        if (!folder.leaf || addresses.some((x) => x.range_id === rangeId)) {
          affected.replaceChildren(...rows)
          warning.textContent = t("Nur leere Gruppen können gelöscht werden.")
          return
        }
      } else {
        const wanted = new Set(ids)
        const detail = many ? null : await api("group-addresses/" + ids[0])
        const list = detail
          ? [{ ...detail.address, uses: detail.uses }]
          : (await api("group-addresses")).filter((g) => wanted.has(g.id))
        if (!current()) return
        if (list.length !== ids.length) return close()
        rows.push(el("strong", "", many
          ? count(ids.length, "Gruppenadresse", "Gruppenadressen")
          : addressName(list[0])))
        const links = list.reduce((n, g) => n + g.links, 0)
        if (links) {
          rows.push(el("b", "", t("Verbindungen entfallen") + " · " + count(links, "Verbindung", "Verbindungen")))
          let shown = 0
          for (const g of list) {
            if (shown >= 5) break
            if (!g.links) continue
            const view = detail || await api("group-addresses/" + g.id)
            if (!current()) return
            for (const x of view.participants) {
              if (x.object_id == null || shown >= 5) continue
              rows.push(el("div", "", x.device + " · " + x.label))
              shown++
            }
          }
          if (links > shown) rows.push(hint("+" + (links - shown) + " " + t("weitere")))
        }
        for (const g of list) {
          if (many) rows.push(el("div", "", addressName(g)))
          for (const use of g.uses || []) rows.push(el("div", "notice warning", use))
        }
      }
      affected.replaceChildren(...rows)
      affected.scrollTop = 0
      warning.textContent = revision == null ? "" : t("Das Projekt wurde geändert. Bitte prüfe deine Auswahl erneut.")
      revision = next
      confirm.disabled = false
      confirm.classList.add("fresh")
      setTimeout(() => current() && confirm.classList.remove("fresh"), 450)
    } catch (error) {
      if (!current()) return
      if (error.code === "not_found") return close()
      warning.textContent = error.text || t("Verbindung unterbrochen")
    }
  }
  pop(t(group ? "Gruppe löschen?" : many ? "Gruppenadressen löschen?" : "Gruppenadresse löschen?"), form)
  dialog.back = back
  form.refresh(ctx.state.revision)
}
