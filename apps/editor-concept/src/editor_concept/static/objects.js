import { button, close, el, hint, item, pic, pop, row, tool } from "./ui.js"
import { t } from "./words.js"

export const scope = "Wirkt auf mehrere Kanäle"
export const centralLast = (a, b) => Number(a.kind === "central") - Number(b.kind === "central")
export const usable = (point, source) => point.objects.filter((o) => (source ? o.can_send : o.can_receive))
export function main(point, source) {
  if (point.kind === "central") return null
  const id = source ? point.main_source_id : point.main_target_id
  return usable(point, source).find((o) => o.id === id)?.id ?? null
}
export function addresses(point, source) {
  return usable(point, source).flatMap((o) => o.links.filter((l) => !source || l.sending))
}
const roleNames = {
  command: "Befehl",
  status: "Status",
  value: "Wert",
  lock: "Sperre",
  service: "Service",
  other: "Weitere Funktion",
  unknown: "Herstellertext",
}
const fitNames = { fits: "Passt", possible: "Möglich", check: "Prüfen", no: "Nicht möglich" }
const rank = { fits: 0, possible: 1, check: 2, no: 3 }
export const score = (candidate) => rank[candidate?.fit] ?? rank.check
function technical(o) {
  return [
    "#" + o.number,
    o.size,
    o.dpt && "DPT " + o.dpt + (o.dpt_from_text ? " (" + t("aus Herstellertext") + ")" : ""),
    o.dpt_name,
    o.flags,
  ]
    .filter(Boolean)
    .join(" · ")
}
const manufacturer = (o) => [...new Set([o.name, o.function].filter(Boolean))].join(" · ")
function direction(o) {
  return (
    [o.can_send && t("Sendet"), o.can_receive && t("Empfängt")].filter(Boolean).join(" / ") || t("Nur lesbar")
  )
}
export function picker(point, source, accept, candidates = new Map()) {
  const options = usable(point, source).sort(
    (a, b) => score(candidates.get(a.id)) - score(candidates.get(b.id)),
  )
  const buttons = options.map((o) => {
    const c = candidates.get(o.id)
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
    const fit = c && [t(fitNames[c.fit]), c.reason].filter(Boolean).join(" · ")
    b.ariaLabel = [b.title, technical(o), fit].filter(Boolean).join(" · ")
    b.append(el("b", "", b.title), el("small", "", technical(o)))
    if (fit) b.append(el("span", "row", pic(c.fit === "fits" ? "check" : "info"), fit))
    return b
  })
  pop(
    t("Objekt auswählen"),
    hint([point.device_name, point.label, t(source ? "Quelle" : "Ziel")].join(" · ")),
    point.kind === "central" && el("p", "notice", t(scope)),
    ...buttons,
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
export function pointDetails(ctx, point, remove, choose) {
  const body = [hint(point.device_name), point.kind === "central" && el("p", "notice", t(scope))]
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
  body.push(actions)
  const objects = new Map(point.objects.map((o) => [o.id, o]))
  function entry(o) {
    const group = el(
      "div",
      "object",
      el("b", "", manufacturer(o)),
      hint(direction(o) + " · " + t(roleNames[o.role])),
      el("small", "", technical(o)),
    )
    for (const l of o.links)
      group.append(
        row(
          item(l.address, l.name, "layers", () => ctx.go({ kind: "groups", id: l.group_address_id })),
          tool(t("Trennen"), "off", () => remove(o.id, l.group_address_id)),
        ),
      )
    return group
  }
  for (const f of point.functions) {
    const members = f.objects.map((id) => objects.get(id)).filter((o) => o.role !== "unknown")
    if (members.length) body.push(el("section", "function", el("h3", "", f.label), ...members.map(entry)))
  }
  const unknown = point.objects.filter((o) => o.role === "unknown")
  if (unknown.length)
    body.push(el("section", "function", el("h3", "", t("Herstellertext")), ...unknown.map(entry)))
  body.push(hint(point.reason))
  pop(point.label, ...body)
}
