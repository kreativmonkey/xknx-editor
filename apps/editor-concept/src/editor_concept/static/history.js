import { api, button, dispose, el, hint, input, mount, notify, pic, row, title, windowed } from "./ui.js"
import { t } from "./words.js"

export async function historyPage(ctx) {
  const { r } = ctx
  const list = el("div", "historyList")
  const search = input("search", t("Verlauf durchsuchen"), r.query || "")
  search.className = "historySearch"
  const height = (width) => width < 550 ? 60 : 56
  const lang = document.documentElement.lang
  const date = new Intl.DateTimeFormat(lang, { dateStyle: "long" })
  const clock = new Intl.DateTimeFormat(lang, { hour: "2-digit", minute: "2-digit" })
  const today = new Date(), yesterday = new Date()
  yesterday.setDate(today.getDate() - 1)
  const open = new Set(r.open)
  const rows = []
  let previous, total, revision, loading, retry, timer
  let request = 0, loaded = 0
  function dayLabel(day, stamp) {
    if (!day) return t("Ohne Datum")
    if (day === today.toDateString()) return t("Heute")
    if (day === yesterday.toDateString()) return t("Gestern")
    return date.format(stamp)
  }

  async function take(id, index) {
    try {
      const target = await api(`history/${id}/${index}?revision=${revision}`)
      // A same-revision background refresh can replace the DOM during this request.
      if (!ctx.onRoute() || ctx.state.revision !== revision) return
      if (target.removed) return notify(t("Nicht mehr vorhanden"))
      ctx.go(target)
      if (target.hidden) notify(t("Zurzeit ausgeblendet"))
    } catch (error) {
      notify(error.text)
    }
  }

  function render(entry) {
    if (entry.day) return el("h3", "historyDay", entry.day)
    if (entry.more) {
      if (retry) return button(t("Erneut laden"), "undo", retry, "outline")
      if (!loading) queueMicrotask(() => more())
      return hint(t("Wird geladen …"))
    }
    const { step, time, index } = entry
    const child = index != null
    const group = !child && step.targets?.length > 1
    const target = !group && step.targets?.[index ?? 0]
    const change = target?.after && target.before ? target.before + " → " + target.after : ""
    const label = child || (target?.label && change) ? target.label || target.where || step.label : step.label
    const where = child && label === target.where ? "" : target?.where
    const sub = [
      step.undone && t("Rückgängig gemacht"),
      target?.removed && t("Nicht mehr vorhanden"),
      step.user,
      where,
      change,
    ].filter(Boolean).join(" · ")
    const name = [time, label, sub].filter(Boolean).join(" · ")
    const cls = "historyRow" + (step.undone ? " undone" : "") + (child ? " nested" : "")
    const toggle = () => {
      if (open.has(step.id)) open.delete(step.id)
      else open.add(step.id)
      r.open = [...open]
      const at = rows.indexOf(entry)
      if (open.has(step.id)) {
        const children = step.targets.map((_, index) => ({ step, index }))
        const tail = rows.splice(at + 1)
        for (const x of children) rows.push(x)
        for (const x of tail) rows.push(x)
      } else rows.splice(at + 1, step.targets.length)
      draw()
      list.querySelector(`[data-step="${step.id}"]`)?.focus({ preventScroll: true })
    }
    const action = group ? toggle : target ? () => take(step.id, index ?? 0) : null
    const node = action ? button(name, null, action, cls, true) : el("div", cls)
    if (step.user != null) node.classList.add("trace")
    node.title = name
    if (!child) node.dataset.step = step.id
    node.dataset.anchor = step.id + "/" + (index ?? "")
    if (group) node.ariaExpanded = String(open.has(step.id))
    node.append(
      el("time", "", time),
      el("span", "grow", el("b", "", label), sub && el("small", "", sub)),
    )
    if (step.mcp && !child) node.append(el("small", "origin", "MCP"))
    if (group) node.append(el("b", "amount", step.targets.length))
    if (action) node.append(pic(group && open.has(step.id) ? "down" : "right"))
    return node
  }
  // Remember a stable step and its distance from the top. New edits can
  // insert a day heading as well as a row while this pane is in the background.
  list.remember = (work) => {
    const top = work.getBoundingClientRect().top
    const visible = [...list.querySelectorAll("[data-anchor]")].find((x) => x.getBoundingClientRect().bottom > top)
    r.anchor = work.scrollTop && visible && { key: visible.dataset.anchor, offset: visible.getBoundingClientRect().top - top }
  }
  list.restore = (work) => {
    if (!r.anchor) return
    const index = rows.findIndex(({ step, index }) => step && step.id + "/" + (index ?? "") === r.anchor.key)
    if (index < 0) return
    const start = list.getBoundingClientRect().top - work.getBoundingClientRect().top + work.scrollTop
    work.scrollTop = start + index * height(list.clientWidth) - r.anchor.offset
  }

  function draw() {
    const work = list.closest(".work")
    const top = work?.scrollTop
    dispose(list)
    const source = retry || loaded < total ? [...rows, { more: true }] : rows
    list.replaceChildren(windowed(source, height, render, "timeline"))
    if (work) {
      mount(list)
      work.scrollTop = top
      work.dispatchEvent(new Event("scroll"))
    }
  }
  async function load(reset) {
    const current = ++request
    loading = true
    let data
    try {
      data = await api("history?" + new URLSearchParams({
        q: r.query || "", ets: r.ets ? 1 : 0, offset: reset ? 0 : loaded, revision: ctx.state.revision,
      }))
    } catch (error) {
      if (current === request && ctx.current()) throw error
      return
    } finally {
      if (current === request) loading = false
    }
    if (current !== request || !ctx.current()) return
    if (reset) {
      rows.length = loaded = 0
      previous = null
    }
    total = data.total
    revision = data.revision
    for (const step of data.items) {
      const stamp = new Date(step.time)
      const valid = Number.isFinite(stamp.getTime())
      const day = valid ? stamp.toDateString() : ""
      if (day !== previous) {
        rows.push({ day: dayLabel(day, stamp) })
        previous = day
      }
      rows.push({ step, time: valid ? clock.format(stamp) : "" })
      if (!r.ets && open.has(step.id) && step.targets.length > 1)
        step.targets.forEach((_, index) => rows.push({ step, index }))
    }
    loaded += data.items.length
    retry = null
    return data
  }
  async function more(reset = false) {
    if (!list.isConnected || !ctx.current() || (!reset && loading)) return
    try {
      if (await load(reset) && list.isConnected) {
        if (reset) {
          r.anchor = null
          list.closest(".work").scrollTop = 0
        }
        draw()
      }
    } catch (error) {
      if (!list.isConnected) return
      if (error.text) notify(error.text)
      // Keep the failed page explicit, even if scrolling remounts its row.
      if (reset) rows.length = 0
      retry = () => more(reset)
      draw()
    }
  }
  const first = await load(true)
  if (!first) return []
  while (loaded < total && rows.length * height(ctx.width) < (r.scroll || 0) + 1200 && ctx.current()) await load(false)
  draw()
  search.oninput = () => {
    r.query = search.value
    request++
    clearTimeout(timer)
    timer = setTimeout(() => more(true), 140)
  }
  function switchTo(ets) {
    clearTimeout(timer)
    r.ets = ets
    for (const b of tabs.children) b.ariaPressed = String(b === tabs.children[+ets])
    more(true)
  }
  const tabs = row(...[t("Änderungen"), t("ETS-Protokoll")].map((label, i) => {
    const b = button(label, null, () => switchTo(!!i), "outline")
    b.ariaPressed = String(!!r.ets === !!i)
    return b
  }))
  return [title(t("Verlauf")), first.ets && tabs, search, list]
}
