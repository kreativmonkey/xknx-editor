import { addDevice } from "./adding.js"
import { api, button, dispose, el, hint, input, mount, row, select, title, windowed } from "./ui.js"
import { count, t } from "./words.js"

// One job for the whole editor, even with two catalog panes.
const listeners = new Set()
let timer,
  request = 0,
  current,
  transferring = false

function publish(job) {
  ++request
  clearTimeout(timer)
  const finished = current?.state === "running" && job?.state !== "running"
  current = job
  for (const show of listeners) show(job, finished)
  if (listeners.size && job?.state === "running") timer = setTimeout(poll, 500)
}
async function poll() {
  const id = ++request
  let job
  try {
    job = await api("catalog/job")
  } catch (error) {
    if (id === request && listeners.size) timer = setTimeout(poll, 500)
    throw error // The page handles connection loss.
  }
  if (id === request) publish(job)
}
async function start(path, body) {
  if (transferring || current?.state === "running") return
  transferring = true
  for (const show of listeners) show(current)
  try {
    publish(await api("catalog/" + path, body))
  } finally {
    transferring = false
    for (const show of listeners) show(current)
  }
}
function jobBar(bar, job) {
  // A press on Cancel can span two polls. Keep its element and the live
  // announcement in place until the job changes state.
  if (job && bar.job?.id === job.id && bar.job.state === job.state) {
    bar.advance?.(job)
    return
  }
  bar.job = job
  bar.advance = null
  bar.replaceChildren()
  if (!job) return
  const label = el("b", "clip grow", job.label)
  label.title = job.label
  const phase = el("span", "", job.phase)
  const line = row(label, phase)
  bar.append(line)
  if (job.state === "running") {
    const progress = el("progress", "")
    const number = el("span", "")
    number.ariaHidden = "true"
    const cancel = button(
      t("Abbrechen"),
      null,
      async () => publish(await api("catalog/job/cancel", { id: job.id })),
      "outline",
    )
    line.append(number, cancel)
    bar.append(progress)
    bar.advance = (next) => {
      const stopping = next.kind === "index" && !next.can_cancel
      const text = stopping ? t("Wird abgebrochen …") : next.phase
      if (phase.textContent !== text) phase.textContent = text
      progress.ariaLabel = text
      cancel.hidden = !next.can_cancel
      number.hidden = !next.total
      if (next.total) {
        progress.max = next.total
        progress.value = next.done
        number.textContent = next.kind === "index"
          ? next.done + " / " + next.total
          : Math.round(100 * next.done / next.total) + " %"
      } else progress.removeAttribute("value")
    }
    bar.advance(job)
  }
  if (job.error) bar.append(hint(job.error))
  if (job.result) {
    const result = job.result
    if (job.kind === "index") {
      const n = result.failed_manufacturers
      if (n) bar.append(hint(count(n, "Hersteller konnte nicht geladen werden", "Hersteller konnten nicht geladen werden")))
      return
    }
    bar.append(
      hint(
        count(result.new, "neues Produkt", "neue Produkte") + ", " +
          count(result.products.length - result.new, "schon vorhanden", "schon vorhanden"),
      ),
    )
    if (!result.refreshed) bar.append(hint(t("Bitte öffne das Projekt erneut, um die Produkte zu verwenden.")))
  }
}

function actions(ctx, product) {
  return [button(t("Hinzufügen …"), null, () => addDevice(ctx, product), "outline")]
}

export async function catalog(ctx) {
  const settings = (ctx.r.catalog ??= { query: "", manufacturer: "", limit: 200 })
  const online = settings.online ?? false
  const state = online ? (settings.search ??= { query: "", hidden: false, limit: 200 }) : settings
  function path() {
    const params = new URLSearchParams({ q: state.query, limit: state.limit })
    if (online) {
      params.set("hidden", +state.hidden)
      return "catalog/online/products?" + params
    }
    params.set("manufacturer", state.manufacturer)
    return "catalog/products?" + params
  }
  const initial = path()
  const status = online ? await api("catalog/online") : null
  const fetchPage = () => online && !state.query.trim() ? { products: [], total: 0 } : api(path())
  const page = await fetchPage()
  function tab(label, value) {
    const active = online === value
    const b = button(label, null, () => {
      if (active) return
      settings.online = value
      ctx.redraw()
    }, active ? "primary" : "outline")
    b.ariaPressed = String(active)
    return b
  }
  const tabs = el("div", "row catalogFilters catalogTabs", tab(t("Mein Katalog"), false), tab(t("Online"), true))
  const box = el("div", "window catalog")
  const bar = el("div", "catalogJob")
  bar.role = "status"
  bar.ariaAtomic = "false"
  const file = el("input", "")
  file.type = "file"
  file.accept = ".knxprod"
  file.hidden = true
  file.onchange = () => {
    const chosen = file.files[0]
    file.value = ""
    if (!chosen) return
    const body = new FormData()
    body.append("file", chosen)
    start("import", body)
  }
  const choose = button(t("Produktdatei hochladen …"), "plus", () => file.click(), "primary")
  const note = hint(t("Die Produkte kommen in den normalen Katalog und werden durch Rückgängig nicht entfernt."))
  const summary = el("span", "catalogCount muted")
  summary.role = "status"
  const query = input("search", t("Produkt oder Bestellnummer"), state.query)
  query.classList.add("catalogSearch")
  const maker = select(t("Hersteller"), [], "", (value) => {
    state.manufacturer = value
    state.limit = 200
    load()
  })
  const filters = el("div", "row catalogFilters", query)
  if (!online) filters.append(maker)
  const refresh = button("", null, () => start("online/refresh", {}))
  const source = hint("")
  const hiddenCount = el("span", "muted")
  const showAll = button(t("Alle anzeigen"), null, () => {
    state.hidden = true
    state.limit = 200
    load()
  }, "outline")
  const hidden = el("div", "row catalogFilters", hiddenCount, showAll)
  function showStatus(info) {
    const loaded = info.products > 0
    const label = info.remaining ? t("Fortsetzen") : loaded ? t("Aktualisieren") : t("Produktliste laden")
    refresh.className = loaded && !info.remaining ? "outline" : "primary"
    refresh.textContent = refresh.ariaLabel = refresh.title = label
    const date = info.fetched_at && new Date(info.fetched_at).toLocaleDateString(document.documentElement.lang)
    source.textContent = loaded
      ? [count(info.products, "Produkt", "Produkte"), date].filter(Boolean).join(" · ")
      : t("Die Produktliste wird aus dem Internet geladen (etwa 62 MB).") + " onlinecatalog.knx.org · update.knx.org"
    filters.hidden = !loaded
  }
  const results = el("div", "")
  const empty = hint(t("Der Katalog ist leer."))
  const more = button(
    t("Weitere anzeigen"),
    null,
    () => {
      state.limit += 200
      load()
    },
    "outline",
  )
  box.append(title(t("Produktkatalog"), summary), tabs)
  if (online) {
    showStatus(status)
    box.append(el("div", "row catalogUpload", refresh, source), bar, filters, hidden)
  } else box.append(empty, el("div", "row catalogUpload", choose, note, file), bar, filters)
  box.append(results, more)

  let busy = false
  function entry(product) {
    const name = el("b", "clip", product.name)
    name.title = product.name
    const details = [product.manufacturer, product.order_number, product.version, product.application]
      .filter(Boolean)
      .join(" · ")
    const sub = el("small", "clip", details)
    sub.title = details
    const info = el("div", "grow", name, sub)
    if (!online) return el("div", "row catalogProduct", info, ...actions(ctx, product))
    const entry = el("div", "row catalogProduct onlineProduct", info)
    if (product.local) {
      info.append(el("small", "", t("Im Katalog")))
      entry.append(...actions(ctx, product.local))
    } else if (product.blocked) info.append(el("small", "", product.blocked))
    else {
      const download = button(
        t("Herunterladen"),
        null,
        () => start("online/download", { id: product.id }),
        "outline download",
      )
      download.disabled = busy
      entry.append(download)
    }
    return entry
  }
  function show(data) {
    const work = box.closest(".work")
    const top = work.scrollTop
    if (online) {
      hidden.hidden = !data.hidden
      if (data.hidden) hiddenCount.textContent = count(data.hidden, "weiterer ausgeblendet", "weitere ausgeblendet")
    } else {
      empty.hidden = !!data.catalog_size
      filters.hidden = !data.catalog_size
      maker.replaceChildren(new Option(t("Alle Hersteller"), ""))
      for (const m of data.manufacturers) maker.add(new Option(m.label, m.value))
      maker.value = state.manufacturer
    }
    const searching = online ? !!state.query.trim() : !!data.catalog_size
    summary.textContent = searching ? count(data.total, "Produkt", "Produkte") : ""
    more.hidden = data.products.length >= data.total
    dispose(results)
    results.replaceChildren()
    if (searching) {
      const height = online ? (width) => (width < 500 ? 132 : 100) : 76
      results.append(windowed(data.products, height, entry))
    }
    mount(results)
    work.scrollTop = top
    work.dispatchEvent(new Event("scroll"))
  }

  let sequence = 0,
    delay
  function load(wait = 0) {
    clearTimeout(delay)
    const id = ++sequence
    delay = setTimeout(async () => {
      const data = await fetchPage()
      if (id === sequence && box.isConnected) show(data)
    }, wait)
  }
  query.oninput = () => {
    state.query = query.value
    state.limit = 200
    load(online ? 300 : 140)
  }
  function update(job, finished) {
    busy = transferring || job?.state === "running"
    choose.disabled = refresh.disabled = busy
    for (const b of results.querySelectorAll(".download")) b.disabled = busy
    jobBar(bar, job)
    if (finished && job) {
      if (online && job.kind === "index") api("catalog/online").then(showStatus)
      load()
    }
  }
  box.mount = () => {
    query.value = state.query
    show(page)
    if (path() !== initial) load()
    if (ctx.r.catalogFocus) {
      const focus = ctx.r.catalogFocus
      delete ctx.r.catalogFocus
      queueMicrotask(() => {
        if (!box.isConnected || box.closest("[inert], [hidden]")) return
        if (focus === "manufacturer") maker.focus({ preventScroll: true })
        else {
          query.focus({ preventScroll: true })
          query.setSelectionRange(...focus)
        }
      })
    }
    listeners.add(update)
    update(current)
    if (listeners.size === 1) poll()
  }
  box.dispose = () => {
    if (document.activeElement === query) ctx.r.catalogFocus = [query.selectionStart, query.selectionEnd]
    if (document.activeElement === maker) ctx.r.catalogFocus = "manufacturer"
    clearTimeout(delay)
    listeners.delete(update)
    if (!listeners.size) {
      ++request
      clearTimeout(timer)
    }
  }
  return [box]
}
