import { button, close, el, field, hint, input, pic, pop, row, tool } from "./ui.js"
import { t } from "./words.js"

export const scope = "Wirkt auf mehrere Kanäle"
export const centralLast = (a, b) => Number(a.kind === "central") - Number(b.kind === "central")
// Without a side: every object that can be linked at all.
export const usable = (point, source) =>
  point.objects.filter((o) => (source == null ? o.can_send || o.can_receive : source ? o.can_send : o.can_receive))
export function main(point, source) {
  if (point.kind === "central") return null
  const id = source ? point.main_source_id : point.main_target_id
  return usable(point, source).find((o) => o.id === id)?.id ?? null
}
// A measured value that can be written only asks for it, as on the server.
export const speaks = (o, link) => link.sending && o.can_send && !(o.role === "value" && o.can_receive)
// What a participant does on an address; some are linked and do neither.
export const flow = ({ sends, receives }) =>
  t(sends ? "Sendet" : receives ? "Empfängt" : "Verbunden, sendet hier nicht")
export function addresses(point, source) {
  return usable(point, source).flatMap((o) => o.links.filter((l) => !source || speaks(o, l)))
}
// What a normal command never means: these start or block something.
export const sideRoles = new Set(["lock", "service"])
const roleOrder = ["command", "value", "status", "other", "unknown", "lock", "service"]
export const what = (o) => o.function || o.name
// The same object of another point, such as Up/Down of the next channel.
export function alike(point, source, o) {
  const found = usable(point, source).filter((x) =>
    ["role", "dpt", "size", "function"].every((key) => x[key] === o[key]),
  )
  return found.length === 1 ? found[0].id : null
}
const roleNames = {
  command: "Befehl",
  status: "Status",
  value: "Wert",
  lock: "Sperre",
  service: "Service",
}
const fitNames = { fits: "Passt", possible: "Möglich", check: "Prüfen", no: "Nicht möglich" }
const rank = { fits: 0, possible: 1, check: 2, no: 3 }
export const unfit = rank.no
export const levels = Object.keys(rank)
// Text to search in: "kuche" finds "Küche".
export const plain = (text) =>
  text.toLowerCase().replaceAll("ß", "ss").normalize("NFD").replace(/\p{M}/gu, "")
// From here on the letters of a word are only found in order, not in one piece.
export const loosely = 100
const starts = (text, word) => text.split(/[^\p{L}\p{N}]+/u).some((x) => x.startsWith(word)) || text.startsWith(word)
// How far a text is from the words searched, null when one isn't in it.
export function distance(text, words) {
  let far = 0
  for (const word of words) {
    const i = text.indexOf(word)
    if (i >= 0) {
      far += starts(text, word) ? 0 : 1
      continue
    }
    const gap = word.length < 3 ? null : spread(text, word)
    if (gap == null) return null
    far += loosely + gap
  }
  return far
}
// The letters left out where a word's letters stand closest together.
function spread(text, word) {
  let best = null
  for (let start = text.indexOf(word[0]); start >= 0; start = text.indexOf(word[0], start + 1)) {
    let end = start
    for (const c of word.slice(1)) if ((end = text.indexOf(c, end + 1)) < 0) return best
    const gap = end - start + 1 - word.length
    if (gap <= word.length + 2 && (best == null || gap < best)) best = gap
  }
  return best
}
export const score = (candidate) => rank[candidate?.fit] ?? rank.check
export function fitLine(c) {
  const text = [t(fitNames[c.fit]), c.reason].filter(Boolean).join(" · ")
  return el("span", "row fit " + c.fit, pic(c.fit === "fits" ? "check" : "info"), text)
}
function technical(o, withDirection = false) {
  return [
    withDirection && direction(o),
    roleNames[o.role] && t(roleNames[o.role]),
    "#" + o.number,
    o.size,
    o.dpt && "DPT " + o.dpt + (o.dpt_from_text ? " (" + t("vermutet") + ")" : ""),
    o.dpt_name,
    o.flags,
  ]
    .filter(Boolean)
    .join(" · ")
}
function dataLine(o, withDirection = false) {
  const line = el("small", "", technical(o, withDirection))
  if (o.dpt_from_text) line.title = t("Datentyp aus der Beschreibung des Herstellers")
  return line
}
export const manufacturer = (o) => [...new Set([o.name, o.function].filter(Boolean))].join(" · ")
function direction(o) {
  return (
    [o.can_send && t("Sendet"), o.can_receive && t("Empfängt")].filter(Boolean).join(" / ") || t("Nur lesbar")
  )
}
// Display hints only. Size-only products still require a manual choice.
const auxiliary = (o) =>
  sideRoles.has(o.role) || /alarm|sperr|zwang|forced|\b(?:block|lock)\b|referenzfahrt|reference run|reset/i.test(manufacturer(o))
function primary(o) {
  if (auxiliary(o) || /status|feedback|rückmeldung|stopp?|lamelle|slat/i.test(manufacturer(o))) return false
  return o.role === "command" || o.role === "value" ||
    /fahren|auf[ /-]+ab|up[ /-]+down|schalten|switch|dimm|wert|value/i.test(manufacturer(o))
}
export function preference(point, source) {
  const options = usable(point, source)
  const opposite = source ? "load" : "control"
  const oneWay = options.some((o) => primary(o) && !(source ? o.can_receive : o.can_send))
  if (point.side === opposite) return 4
  if (oneWay) return 0
  if (options.some(primary)) return 1
  return options.every(auxiliary) ? 3 : 2
}
export function picker(point, source, accept, candidates = new Map()) {
  const mains = source == null ? [point.main_source_id, point.main_target_id] : [main(point, source)]
  const order = (o) => [
    auxiliary(o),
    score(candidates.get(o.id)),
    !mains.includes(o.id),
    !primary(o),
    roleOrder.indexOf(o.role),
  ]
  const options = usable(point, source).sort((a, b) => {
    const other = order(b)
    return order(a).reduce((found, x, i) => found || x - other[i], 0)
  })
  const best = Math.min(...options.map((o) => score(candidates.get(o.id))))
  const entry = (o) => {
    const c = candidates.get(o.id)
    const recommended = mains.includes(o.id) && c?.fit !== "no" && score(c) === best
    const b = button(
      manufacturer(o) || point.label,
      null,
      c?.fit === "no"
        ? null
        : () => {
            close()
            accept(o.id)
          },
      "choice " + (c?.fit || ""),
      true,
    )
    const fit = c && fitLine(c)
    const data = dataLine(o)
    b.ariaLabel = [b.title, recommended && t("Empfohlen"), data.textContent, data.title, fit?.textContent]
      .filter(Boolean)
      .join(" · ")
    b.append(
      el("b", "", b.title, recommended && el("span", "badge", t("Empfohlen"))),
      data,
    )
    if (fit) b.append(fit)
    return b
  }
  const usual = options.filter((o) => !auxiliary(o))
  const side = options.filter(auxiliary)
  pop(
    t("Objekt auswählen"),
    hint(
      [point.device_name, point.label, source != null && t(source ? "Quelle" : "Ziel")]
        .filter(Boolean)
        .join(" · "),
    ),
    point.kind === "central" && el("p", "notice", t(scope)),
    ...usual.map(entry),
    ...(side.length
      ? [
          el("h4", "", t("Nebenfunktionen")),
          hint(t("Sperren, Referenzfahrt und Ähnliches. Kein normaler Schalt- oder Fahrbefehl.")),
          ...side.map(entry),
        ]
      : []),
  )
}
export function functionSummary(point) {
  if (!usable(point, true).length && !usable(point, false).length) return t("Nur lesbar")
  const labels = point.functions.slice(0, 3).map((f) => f.label)
  const outgoing = addresses(point, true)
  if (labels.length === 1 && outgoing.length === 1)
    return labels[0] + " → " + (outgoing[0].name || outgoing[0].address)
  if (point.functions.length > 3) labels.push("+ " + (point.functions.length - 3) + " " + t("weitere"))
  return labels.join(" · ")
}
function nameChannel(ctx, point, revision) {
  const { ref_id, maximum } = point.name_parameter
  const name = input("text", t("Name"))
  name.required = true
  if (maximum != null) name.maxLength = maximum
  const save = el("button", "primary", t("Übernehmen"))
  const warning = hint("")
  const form = el("form", "", field(t("Name"), name), warning, save)
  // Keep the draft visible for copying, even after another client has edited this channel.
  form.refresh = (next) => {
    if (revision !== next) {
      save.disabled = true
      warning.textContent = t("Das Projekt wurde geändert. Bitte prüfe deine Auswahl erneut.")
    }
  }
  form.onsubmit = async (e) => {
    e.preventDefault()
    if (save.disabled || !name.value.trim()) return
    form.inert = true
    try {
      await ctx.edit("devices/" + point.device_id + "/parameters", {
        revision, ref_id, value: name.value, confirm_lost_links: false,
      })
    } finally {
      form.inert = false
      if (form.isConnected) name.focus()
    }
  }
  pop(t("Kanal benennen"), hint(point.device_name + " · " + point.label), form)
  form.refresh(ctx.state.revision)
}

export function pointDetails(ctx, point, remove, connect, choose) {
  const revision = ctx.tree.revision
  const body = [hint(point.device_name), point.kind === "central" && el("p", "notice", t(scope))]
  if (point.additional_text) body.unshift(hint(point.additional_text))
  const actions = row()
  for (const source of [true, false]) {
    if (!usable(point, source).length) continue
    const action = button(
      t("Anderes Objekt wählen") + " · " + t(source ? "Quelle" : "Ziel"),
      "wire",
      () => {
        if (choose) return choose(source)
        picker(point, source, (id) => ctx.go({ kind: "links", id: point.device_id, chosen: { source, id } }))
      },
      "outline",
    )
    actions.append(action)
  }
  if (point.name_parameter)
    actions.prepend(button(t("Kanal benennen"), "edit", () => nameChannel(ctx, point, revision), "outline"))
  body.push(actions)
  const objects = new Map(point.objects.map((o) => [o.id, o]))
  function entry(o) {
    const full = manufacturer(o) || point.label
    const suffix = full.startsWith(point.label) ? full.slice(point.label.length) : ""
    const name = suffix.match(/^(?:\s*[·:–—-]\s*|\s+)(.+)$/s)?.[1] || full
    const label = full + " · #" + o.number
    const group = el("div", "object")
    group.role = "group"
    group.ariaLabel = group.title = full
    const data = dataLine(o, true)
    if (data.title) group.ariaDescription = data.title
    const header = row(el("div", "grow", el("b", "", name), data))
    group.append(header)
    function action(text, symbol, open) {
      function back() {
        pop(point.label, ...body)
        control.focus()
      }
      const control = tool(text + " · " + label, symbol, () => open(back))
      return control
    }
    if (o.can_send || o.can_receive)
      header.append(action(t("Mit Gruppenadresse verbinden …"), "link", (back) => connect(o.id, back)))
    for (const l of o.links) {
      const address = [l.address, l.name].filter(Boolean).join(" · ")
      const link = button(address, "layers", () => ctx.go({ kind: "groups", id: l.group_address_id }), "grow")
      link.ariaLabel = address + " · " + label
      group.append(row(
        link,
        action(t("Trennen") + " · " + address, "off", (back) => remove(o.id, l.group_address_id, back)),
      ))
    }
    return group
  }
  const other = (o) => o.role === "unknown" || o.role === "other"
  for (const f of point.functions) {
    const members = f.objects.map((id) => objects.get(id)).filter((o) => !other(o))
    if (members.length) body.push(el("section", "function", el("h3", "", f.label), ...members.map(entry)))
  }
  const rest = point.objects.filter(other)
  if (rest.length) {
    const heading = rest.length < point.objects.length && el("h3", "", t("Sonstiges"))
    body.push(el("section", "function", heading, ...rest.map(entry)))
  }
  body.push(hint(point.reason))
  pop(point.label, ...body)
}
