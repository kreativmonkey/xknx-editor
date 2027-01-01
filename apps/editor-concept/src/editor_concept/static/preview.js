import {
  api,
  button,
  close,
  dialog,
  dispose,
  el,
  field,
  hint,
  input,
  item,
  mount,
  notify,
  pic,
  pop,
  row,
  select,
  tool,
  windowed,
} from "./ui.js"
import { central, dptOf, network, objectName } from "./network.js"
import { fitLine, flow, main, manufacturer, picker, scope, score, sideRoles, usable, what } from "./objects.js"
import { count, t } from "./words.js"

// A job is one change on its way from the choice to the preview: mode, sources,
// targets and addresses as in the request. The board passes its own route.
// "back" returns to where a single object or its address was chosen.
const single = (sources, targets, address, back) => ({
  mode: "shared",
  sources,
  targets,
  addresses: [address],
  back,
})
// An object that sends elsewhere keeps doing so unless the person decides.
const defaultSender = (o) => o.can_send && !(o.can_receive && sendsAlready(o))
const joins = (o, address, back, sends = defaultSender(o)) =>
  single(sends ? [o.id] : [], sends ? [] : [o.id], address, back)
const sendsAlready = (o) => o.links.some((l) => l.sending)

// What the person typed for a new address: no way on or back may lose it.
const isEntered = (a) => !!a && a.kind !== "existing" && !!(a.address || a.name)
const holds = (job) => !!job?.addresses.some(isEntered)
// What was entered for a kind of address that isn't chosen at the moment.
const drafts = new WeakMap()

// A note on one object names it, one on several counts them and lists them on demand.
const noteText = ({ text, about = [] }) =>
  (about.length === 1 ? [about[0], text] : [text, about.length && count(about.length, "Kanal", "Kanäle")])
    .filter(Boolean)
    .join(" · ")
function notes(list) {
  return list.map((x) => {
    const warning = x.severity === "warning"
    const line = [
      warning && pic("warning"),
      el(warning ? "strong" : "span", "", t(x.severity) + " · "),
      noteText(x),
    ]
    const cls = warning ? "notice warning" : x.severity === "error" ? "error" : "notice"
    return x.about?.length > 1
      ? el("details", cls + " about", el("summary", "", ...line), el("ul", "", ...x.about.map((name) => el("li", "", name))))
      : el("p", cls, ...line)
  })
}
// Range, address and name of a new address. Every edit asks for a new preview
// before it can be applied, so that the dialog always shows what will happen.
function editor(job, change, ranges, edited, again) {
  const address = input("text", t("Gruppenadresse"), change.address)
  const name = input("text", t("Name"), change.name)
  const spec = job.addresses[change.request]
  const group = el("div", "newAddress")
  group.changed = () => address.value !== change.address || name.value !== change.name
  group.spec = () => {
    const named = name.value === change.name ? spec.name : name.value
    if (address.value !== change.address || spec.kind === "new")
      return { kind: "new", address: address.value, name: name.value }
    return named == null ? spec : { ...spec, name: named }
  }
  for (const control of [address, name]) {
    control.oninput = edited
    // In braces: a handler that returns false cancels the key.
    control.onkeydown = (e) => {
      if (e.key === "Enter") again()
    }
  }
  if (ranges.length) {
    const options = ranges.map((r) => [r.id, r.address + " " + r.name])
    // An address may be in a main group without being in one of its middle groups.
    const inside = ranges.some((r) => r.id === change.range_id)
    if (!inside) options.unshift(["", t("Ohne Bereich")])
    const range = select(t("Bereich", true), options, inside ? change.range_id : "", (id) => {
      if (!id) return
      const { name } = group.spec()
      group.spec = () => ({ kind: "suggest", range_id: +id, ...(name == null ? {} : { name }) })
      again()
    })
    group.append(field(t("Bereich", true), range))
  }
  group.append(field(t("Gruppenadresse"), address), field(t("Name"), name))
  return group
}
// What is linked, sources beside their targets, by function: "Up/Down" of three
// channels is one entry. "people" are those of the address already in the preview.
function parties(net, job, people = new Map(), linked = new Set()) {
  const only = people.size ? (id) => people.has(id) : () => true
  const side = (source) => {
    const functions = new Map()
    for (const id of (source ? job.sources : job.targets).filter(only)) {
      const { point, object } = net.objects.get(id) ?? {}
      if (!point) continue
      const x = people.get(id)
      const state = [
        linked.has(id) && t("Bereits verbunden"),
        // Said only where it isn't what the side of the preview promises.
        x && (source ? !x.sends : x.sends || !x.receives) && flow(x),
      ]
        .filter(Boolean)
        .join(" · ")
      const key = object.role + what(object) + state
      if (!functions.has(key)) functions.set(key, { object, state, devices: new Map() })
      const { devices } = functions.get(key)
      if (!devices.has(point.device_id)) devices.set(point.device_id, { point, labels: [] })
      devices.get(point.device_id).labels.push([...new Set([point.label, object.name].filter(Boolean))].join(" · "))
    }
    if (!functions.size) return null
    return el(
      "div",
      "party",
      el("h4", "", pic(source ? "box" : "chip"), t(source ? "Quelle" : "Ziel")),
      ...[...functions.values()].map(({ object, state, devices }) =>
        el(
          "div",
          "",
          el("b", "", what(object)),
          sideRoles.has(object.role) && el("span", "badge aux", t("Nebenfunktion")),
          state && el("span", "badge", state),
          ...[...devices.values()].map(({ point, labels }) =>
            el(
              "small",
              "",
              labels.join(", "),
              el("span", "", [point.device_name, point.device_address, point.space].filter(Boolean).join(" · ")),
            ),
          ),
        ),
      ),
    )
  }
  const sides = [side(true), side(false)].filter(Boolean)
  return sides.length ? el("section", "parties", sides[0], sides[1] && pic("right"), sides[1]) : null
}
// Bus interfaces are entered on every secured address: named once for all of them.
function interfaces(rows) {
  const names = [
    ...new Set(rows.flatMap((r) => r.others.filter((x) => x.interface).map((x) => x.label))),
  ]
  return (
    names.length &&
    el(
      "details",
      "interfaces",
      el(
        "summary",
        "",
        count(names.length, "Busschnittstelle", "Busschnittstellen") +
          " · " +
          t("nur für KNX Data Secure eingetragen"),
      ),
      hint(names.join(", ")),
    )
  )
}
const noteKey = (note) => note.severity + noteText(note) + (note.about ?? [])
// The same note on several addresses is shown once for all of them.
function repeated(rows) {
  const seen = new Map()
  for (const r of rows)
    for (const note of new Map(r.notes.map((n) => [noteKey(n), n])).values())
      seen.set(noteKey(note), { note, times: (seen.get(noteKey(note))?.times ?? 0) + 1 })
  return new Map([...seen].filter(([, x]) => x.times > 1).map(([k, x]) => [k, x.note]))
}
// Several addresses are possible: a short list, each entry leads to its full preview.
function decision(choice, result, job, common, pick) {
  const body = []
  if (job.mode === "pairs") body.push(hint(choice.pair))
  if (result.choices.length > 1) body.push(el("p", "why", choice.reason))
  const list = choice.group_address_ids.map((id) => {
    const r = result.rows.find((x) => x.group_address_id === id)
    const people = r.others.filter((x) => !x.interface)
    const devices = [...new Set(people.map((x) => x.device))]
    const sub = [
      count(people.length, "Teilnehmer", "Teilnehmer"),
      devices.slice(0, 3).join(", ") + (devices.length > 3 ? " …" : ""),
      ...r.notes.filter((n) => !common.has(noteKey(n))).map(noteText),
    ]
    return item(r.address + " · " + (r.name || t("Ohne Namen")), sub.filter(Boolean).join(" · "), "layers", () =>
      pick(choice, { kind: "existing", group_address_id: id }),
    )
  })
  if (choice.new) {
    const { address, name, reason } = choice.new
    const several = job.mode !== "pairs" && job.targets.length > 1
    const fresh = item(
      t(several ? "Neue gemeinsame Adresse" : "Neue Adresse") + " · " + address + " " + name,
      t("Bisherige Adressen der Ziele bleiben, sie hören zusätzlich auf die neue.") + " " + reason,
      "plus",
      () => pick(choice, { kind: "suggest", fresh: true }),
    )
    several ? list.unshift(fresh) : list.push(fresh)
  }
  return [...body, el("div", "choices", ...list)]
}
function summary(ctx, result, net, { job = null, ranges = [], again, cancel }) {
  const body = []
  const editors = new Map()
  const chosen = new Set(job && [...job.sources, ...job.targets])
  const keep = () => {
    for (const [i, group] of editors) job.addresses[i] = group.spec()
  }
  const reopen = () => {
    keep()
    return again(job.addresses)
  }
  async function refresh() {
    keep()
    const controls = [...dialog.querySelectorAll("input,select,.actions button")].filter((x) => !x.disabled)
    controls.forEach((x) => (x.disabled = true))
    try {
      await preview(ctx, job)
    } finally {
      controls.forEach((x) => (x.disabled = false))
    }
  }
  const pick = (choice, spec) => {
    keep()
    job.addresses = job.addresses.map((x, i) => (i === choice.request ? spec : x))
    return preview(ctx, job)
  }
  const pair = (choice) =>
    job.mode === "pairs"
      ? [job.sources[choice.request], job.targets[choice.request]]
      : [...job.sources, ...job.targets]
  const [open] = result.choices ?? []
  // The main button always is the next step: a dead one would not say what is missing.
  const next = open
    ? button(
        t("Adresse wählen …"),
        "right",
        () => {
          keep()
          return chooseAddress(ctx, net, pair(open), t("Adresse wählen"), (spec) => pick(open, spec), {
            back: () => preview(ctx, job),
            held: holds(job),
            sources: job.sources,
          })
        },
        "primary",
      )
    : result.token
      ? button(
          t("Übernehmen"),
          "check",
          () =>
            ctx.edit("links/apply", { token: result.token }, () => {
              if (job) Object.assign(job, { sources: [], targets: [], addresses: null })
            }),
          "primary",
        )
      : again && button(t("Ändern"), "edit", reopen, "primary")
  const renew = button(t("Vorschau aktualisieren"), "right", refresh, "primary")
  renew.hidden = true
  const edited = () => {
    renew.hidden = ![...editors.values()].some((x) => x.changed())
    if (next) next.hidden = !renew.hidden
  }
  // Every address shows who it links; before one is chosen, nothing else would.
  if (job && open) body.push(parties(net, job))
  body.push(...notes(result.notes.filter((n) => n.severity !== "error")))
  const undecided = new Set((result.choices ?? []).flatMap((c) => c.group_address_ids))
  const common = repeated(result.rows)
  if (open) body.push(el("h3", "", t("Welche Gruppenadresse?")))
  for (const choice of result.choices ?? [])
    body.push(
      ...decision(
        { ...choice, pair: pair(choice).map((id) => objectName(net, id)).join(" · ") },
        result,
        job,
        common,
        pick,
      ),
    )
  for (const change of result.rows) {
    if (undecided.has(change.group_address_id) && !change.added.length) continue
    const isNew = change.group_address_id == null
    const editable = job && isNew && change.request != null
    const selected = change.others.filter((x) => chosen.has(x.object_id))
    const mine = [...change.added, ...selected].filter((x) => chosen.has(x.object_id) && net.objects.has(x.object_id))
    if (mine.length)
      body.push(
        parties(net, job, new Map(mine.map((x) => [x.object_id, x])), new Set(selected.map((x) => x.object_id))),
      )
    // The fields below name a new address already.
    body.push(
      editable
        ? el("h3", "", t("Neue Gruppenadresse"))
        : el(
            "h3",
            "",
            [change.address, change.name || t("Ohne Namen")].filter(Boolean).join(" · "),
            isNew && el("span", "badge", t("Neu")),
          ),
    )
    if (editable) {
      const group = editor(job, change, ranges, edited, refresh)
      editors.set(change.request, group)
      body.push(group)
    }
    if (change.reason || change.dpt)
      body.push(
        el(
          "div",
          "reason",
          change.reason && el("p", "why", change.reason),
          change.dpt && el("span", "hint", "DPT " + change.dpt),
        ),
      )
    for (const participant of [...change.added, ...change.removed, ...change.others]) {
      const label = central(net, participant.object_id)
      if (label) body.push(el("p", "notice", pic("info"), " " + label + " · " + t(scope)))
    }
    const affected = change.others.filter((x) => !chosen.has(x.object_id) && !x.interface)
    for (const [people, label] of [
      [change.added.filter((x) => !mine.includes(x)), "Hinzufügen"],
      [change.removed, "Trennen"],
      [selected.filter((x) => !mine.includes(x)), "Bereits verbunden"],
      [affected, "Auch betroffen"],
    ]) {
      if (!people.length) continue
      const extra = people === affected
      const group = el(
        "section",
        extra ? "affected" : "participants",
        el("h4", "row", extra && pic("info"), t(label)),
      )
      for (const x of people)
        group.append(
          row(
            pic(x.sends ? "box" : "chip"),
            el(
              "span",
              "grow",
              el("b", "", x.device),
              " · " + x.label,
              el("small", "", [x.space, flow(x)].filter(Boolean).join(" · ")),
            ),
          ),
        )
      body.push(group)
    }
    body.push(...notes(change.notes.filter((n) => !common.has(noteKey(n)))), el("div", "divider"))
  }
  const alone = job && job.sources.length + job.targets.length === 1
  const object = alone && net.objects.get([...chosen][0])?.object
  if (object && object.can_send && object.can_receive && sendsAlready(object)) {
    const sends = input("checkbox", t("Hier senden statt auf der bisherigen Adresse"))
    sends.checked = sends.defaultChecked = !!job.sources.length
    sends.onchange = () => {
      ;[job.sources, job.targets] = [job.targets, job.sources]
      return refresh()
    }
    body.push(el("label", "row", sends, sends.ariaLabel))
  }
  if (result.unpaired.length)
    body.push(hint(t("Ohne Paar") + " · " + result.unpaired.map((id) => objectName(net, id)).join(", ")))
  const problems = [
    ...new Set(
      [...result.notes, ...result.rows.flatMap((r) => r.notes)]
        .filter((n) => n.severity === "error")
        .map(noteText),
    ),
  ]
  if (problems.length > 1 && !open) body.push(...notes(result.notes.filter((n) => n.severity === "error")))
  body.push(...notes([...common.values()]), interfaces(result.rows))
  const foot = el(
    "div",
    "foot",
    !result.token &&
      el(
        "p",
        open ? "why" : "error",
        problems.length > 1 && !open ? t("Mehrere Hinderungsgründe, siehe oben.") : problems[0] || t("Keine Änderung möglich."),
      ),
    el(
      "div",
      "actions",
      button(t("Abbrechen"), null, cancel ?? close, "outline"),
      result.token && again && button(t("Ändern"), "edit", reopen),
      next,
      editors.size > 0 && renew,
    ),
  )
  pop(t("Vorschau"), ...body, foot)
  dialog.back = cancel
  dialog.revisionBound = true
  dialog.entered = holds(job)
  // The fields are there to be changed, not to be filled in.
  if (next) next.focus({ preventScroll: true })
}
async function requestPreview(path, body) {
  const label = t("Vorschau wird erstellt …")
  const timer = setTimeout(() => notify(label, true), 300)
  try {
    return await api(path, body)
  } finally {
    clearTimeout(timer)
    if (document.querySelector(".message")?.textContent === label) notify("")
  }
}
export async function removal(ctx, object_id, group_address_id, back) {
  const [result, net] = await Promise.all([
    requestPreview("links/preview-removal", {
      revision: ctx.state.revision,
      links: [{ object_id, group_address_id }],
    }),
    network(ctx),
  ])
  summary(ctx, result, net, { cancel: back })
}
export async function preview(ctx, job) {
  const { state } = ctx
  const alone = job.back && job.sources.length + job.targets.length
  if (!alone && (!job.sources.length || !job.targets.length)) return notify(t("Wähle Quelle und Ziel."))
  const mode = job.mode === "pairs" ? "pairs" : "shared"
  const size = mode === "pairs" ? Math.min(job.sources.length, job.targets.length) : 1
  job.addresses = Array.from({ length: size }, (_, i) =>
    job.addresses?.[i]?.kind ? job.addresses[i] : { kind: "suggest" },
  )
  if (job.addresses.some((a) => a.kind === "existing" && !a.group_address_id)) return addresses(ctx, job)
  const request = {
    revision: state.revision,
    mode,
    sources: job.sources,
    targets: job.targets,
    addresses: job.addresses,
  }
  let result
  try {
    result = await requestPreview("links/preview", request)
  } catch (error) {
    if (error.reason === "expired")
      pop(t("Vorschau"), el("p", "error", t("Anmeldung abgelaufen. Änderung nicht gespeichert.")))
    if (!error.code) throw error
    if (error.code === "stale" || error.code === "no_project") {
      pop(t("Vorschau"), el("p", "error", error.text))
      throw error
    }
    return addresses(ctx, job, [{ severity: "error", text: error.text }])
  }
  if (!result.token && !result.rows.length && result.notes.some((n) => n.severity === "error"))
    return addresses(ctx, job, result.notes)
  const isNew = result.rows.some((x) => x.group_address_id == null && x.request != null)
  const [net, ranges] = await Promise.all([network(ctx), isNew ? api("group-ranges").then((list) => list.filter((x) => x.leaf)) : []])
  summary(ctx, result, net, {
    job,
    ranges,
    again: job.back || (() => addresses(ctx, job)),
    cancel: job.cancel,
  })
}
async function addresses(ctx, job, issues = []) {
  const [list, net] = await Promise.all([api("group-addresses"), network(ctx)])
  const body = notes(issues)
  const choices = structuredClone(job.addresses)
  const optionsById = list.map((g) => [g.id, [g.address, g.name].filter(Boolean).join(" ")])
  const review = button(
    t("Vorschau"),
    "right",
    () => {
      job.addresses = choices
      return preview(ctx, job)
    },
    "primary",
  )
  const missingAddress = (a) => a.kind === "new" && !a.address?.trim()
  const validate = () => {
    review.disabled = choices.some(
      (a) => !a.kind || (a.kind === "existing" && !a.group_address_id) || missingAddress(a),
    )
  }
  choices.forEach((a, i) => {
    const ids = job.mode === "pairs" ? [job.sources[i], job.targets[i]] : [...job.sources, ...job.targets]
    body.push(hint(ids.map((id) => objectName(net, id)).join(" · ")))
    const fields = el("div", "")
    // Another kind of address and back again finds what was entered before.
    const kept = drafts.get(job.addresses[i]) ?? {}
    drafts.set(a, kept)
    const parts = { suggest: ["name", "fresh"], new: ["address", "name"], existing: ["group_address_id"] }
    function change(kind) {
      if (a.kind !== kind) {
        Object.assign(kept, a)
        a = choices[i] = { kind }
        for (const key of parts[kind] ?? []) if (kept[key]) a[key] = kept[key]
        drafts.set(a, kept)
      }
      validate()
      fields.replaceChildren()
      if (kind === "existing") {
        a.group_address_id ??= ""
        fields.append(
          field(
            t("Gruppenadresse"),
            select(
              t("Gruppenadresse"),
              [["", t("Adresse auswählen")], ...optionsById],
              a.group_address_id,
              (id) => {
                a.group_address_id = +id
                validate()
              },
            ),
          ),
          button(
            t("Adresse suchen …"),
            "find",
            () => {
              job.addresses = choices
              const accept = (spec) => {
                drafts.set(spec, kept)
                job.addresses = choices.map((x, j) => (j === i ? spec : x))
                return job.addresses.every((x) => x.kind) ? preview(ctx, job) : addresses(ctx, job)
              }
              const entered = kept.address ? { kind: "new", address: kept.address, name: kept.name } : null
              return chooseAddress(ctx, net, ids, t("Adresse auswählen"), accept, {
                back: () => addresses(ctx, job, issues),
                entered,
                held: holds(job),
                sources: job.sources,
              })
            },
            "outline",
          ),
        )
      }
      if (kind === "new" || a.name) {
        for (const key of kind === "new" ? ["address", "name"] : ["name"]) {
          const label = t(key === "address" ? "Gruppenadresse" : "Name")
          const control = input("text", label, a[key])
          const entry = field(label, control)
          fields.append(entry)
          if (key === "address") {
            const prompt = hint(t("Bitte gib eine Gruppenadresse ein."))
            prompt.hidden = !missingAddress(a)
            control.required = true
            entry.append(prompt)
            control.oninput = () => {
              a.address = control.value
              prompt.hidden = !missingAddress(a)
              validate()
            }
          } else control.oninput = () => (a.name = control.value)
        }
      }
    }
    const options = [
      ["suggest", t("Assistiert")],
      ["new", t("Neu")],
    ]
    if (!a.kind || (issues.length && a.kind === "suggest")) {
      options.unshift(["", t("Bitte auswählen")])
      change("")
    }
    if (list.length) options.push(["existing", t("Vorhanden")])
    body.push(field(t("Adressvergabe"), select(t("Adressvergabe"), options, a.kind, change)), fields)
    change(a.kind)
  })
  pop(t("Gruppenadressen"), ...body, review)
  dialog.revisionBound = true
  dialog.entered = holds(job)
}

// A list that narrows down while typing, every word anywhere in the entry.
function searchable(label, items, render) {
  const query = input("search", label)
  const list = el("div", "scroll results")
  query.oninput = () => {
    const words = query.value.toLowerCase().split(/\s+/)
    dispose(list)
    list.replaceChildren(
      windowed(
        items.filter((x) => words.every((w) => x.text.includes(w))),
        88,
        render,
      ),
    )
    list.scrollTop = 0
    if (list.isConnected) mount(list)
  }
  query.oninput()
  return [query, list]
}
function candidate(text, sub, c, fn) {
  const b = button([text, sub].join(" · "), null, c.fit === "no" ? null : fn, "option candidate", true)
  const fit = fitLine(c)
  b.ariaLabel = b.title = [text, sub, fit.textContent].filter(Boolean).join(" · ")
  b.append(el("span", "grow", el("b", "", text), el("small", "", sub), fit), pic("right"))
  return b
}
// Fitting ones first, within them the same data type.
const byFit = (a, b) => score(a.candidate) - score(b.candidate) || Number(b.same) - Number(a.same)
async function chooseAddress(ctx, net, ids, heading, accept, { above = [], back, entered, held, sources } = {}) {
  const wanted = ctx.waiting()
  const candidates = await api("links/addresses", { objects: ids, sources })
  if (!wanted()) return
  const items = candidates
    .filter((c) => net.groups.has(c.group_address_id))
    .map((c) => {
      const g = net.groups.get(c.group_address_id)
      const people = net.members.get(g.id).map((x) => x.device + " " + x.label)
      const devices = [...new Set(net.members.get(g.id).map((x) => x.device))]
      const dpt = dptOf(net, g.id)
      const same = !!dpt && ids.some((id) => net.objects.get(id)?.object.dpt === dpt)
      const sub = [dpt && "DPT " + dpt, devices.join(", ") || t("Noch keine Teilnehmer")]
        .filter(Boolean)
        .join(" · ")
      const name = g.address + " · " + (g.name || t("Ohne Namen"))
      return { g, name, sub, same, candidate: c, text: [name, sub, ...people, ...g.range].join(" ").toLowerCase() }
    })
    .sort(byFit)
  pop(
    heading,
    ...above,
    item(
      t("Neue Gruppenadresse anlegen"),
      entered
        ? [entered.address, entered.name].filter(Boolean).join(" · ")
        : t("Adresse wird vorgeschlagen und ist änderbar"),
      "plus",
      () => accept(entered ?? { kind: "suggest", fresh: true }),
    ),
    ...(items.length
      ? searchable(t("Adresse, Name, DPT oder Gerät"), items, (x) =>
          candidate(x.name, x.sub, x.candidate, () =>
            accept({ kind: "existing", group_address_id: x.g.id }),
          ),
        )
      : []),
  )
  dialog.revisionBound = true
  dialog.back = back
  dialog.entered = !!(entered || held)
}
// "source" is the side of the tile it was started from, null from anywhere else.
// "entered" is a new address the person has typed already.
export async function connect(ctx, point, source = null, id = null, entered = null, back = null) {
  const options = usable(point, source)
  id ??= source == null ? (options.length === 1 ? options[0].id : null) : main(point, source)
  const other = (chosen) => connect(ctx, point, source, chosen, entered, back)
  if (id == null) return picker(point, source, other)
  const wanted = ctx.waiting()
  const net = await network(ctx)
  if (!wanted()) return
  const { object } = net.objects.get(id)
  const again = ([address]) => connect(ctx, point, source, id, isEntered(address) ? address : null, back)
  await chooseAddress(
    ctx,
    net,
    [id],
    t("Mit Gruppenadresse verbinden"),
    (address) => preview(ctx, { ...joins(object, address, again, source ?? undefined), cancel: back }),
    {
      entered,
      back,
      sources: (source ?? defaultSender(object)) ? [id] : [],
      above: [
        row(
          hint([point.device_name, point.label, manufacturer(object)].join(" · ")),
          options.length > 1 &&
            tool(t("Anderes Objekt wählen"), "sl", () => picker(point, source, other)),
        ),
      ],
    },
  )
}
export async function addObject(ctx, address) {
  const [net, candidates] = await Promise.all([
    network(ctx),
    api("links/candidates", { group_address_id: address.id }),
  ])
  const dpt = dptOf(net, address.id)
  const items = candidates
    .filter((c) => net.objects.has(c.object_id))
    .map((c) => {
      const { point, object } = net.objects.get(c.object_id)
      const name = point.device_name + " · " + point.label
      const linked = object.links.map((l) => l.address).join(", ")
      const sub = [
        manufacturer(object),
        point.space,
        object.dpt && "DPT " + object.dpt,
        linked || t("Frei"),
        point.kind === "central" && t(scope),
      ]
        .filter(Boolean)
        .join(" · ")
      const text = [name, sub, point.device_address].join(" ").toLowerCase()
      return { object, name, sub, same: !!dpt && object.dpt === dpt, candidate: c, text }
    })
    .sort(byFit)
  pop(
    t("Objekt hinzufügen"),
    hint(address.address + " · " + (address.name || t("Ohne Namen"))),
    ...searchable(t("Gerät, Funktion oder Standort"), items, (x) =>
      candidate(x.name, x.sub, x.candidate, () =>
        preview(
          ctx,
          joins(x.object, { kind: "existing", group_address_id: address.id }, () => addObject(ctx, address)),
        ),
      ),
    ),
  )
  dialog.revisionBound = true
}
export const join = (ctx, object, group_address_id) =>
  preview(
    ctx,
    joins(object, { kind: "existing", group_address_id }, () => connectObject(ctx, object), true),
  )
async function connectObject(ctx, object) {
  const net = await network(ctx)
  return connect(ctx, net.objects.get(object.id).point, true, object.id)
}
