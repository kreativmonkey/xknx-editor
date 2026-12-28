import {el,row,hint,title,button,tool,item,input,select,field,close,pop,api,windowed,image,pic,dialog,notify} from "./ui.js"
import {hero} from "./views.js"
import {keyIcon} from "./art.js"
import {t} from "./words.js"

const describe=o=>[o.number,o.name,o.function,o.size,o.dpt,o.dpt_name,o.flags].filter(v=>v!=null && v!=="").join(" · ")
export function details(ctx,point,pick) {
    const body=[hint(point.device_name),hint(point.reason)]
    for (const o of point.objects) {
        body.push(pick?item(o.name||point.label,describe(o),"check",()=>{close();pick(o.id)}):el("p","notice",describe(o)))
        for (const link of o.links) {
            body.push(row(item(link.address,link.name,"layers",()=>ctx.go({kind:"groups",id:link.group_address_id})),
                tool(t("Trennen"),"off",()=>removal(ctx,o.id,link.group_address_id))))
        }
    }
    pop(pick?t("Objekt auswählen"):point.label,...body)
}
function main(point) {
    const o=point.objects.find(o=>o.id===point.main_object_id)
    return o && o.role!=="unknown" ? o.id : null
}
function notes(list) {
    return list.map(x=>el("p",x.severity==="error"?"error":"notice",t(x.severity)+" · "+x.text))
}
function summary(ctx,result,again) {
    const body=[]
    for (const change of result.rows) {
        body.push(el("h3","",change.address+" · "+(change.name||t("Ohne Namen"))))
        if (change.dpt) body.push(hint("DPT "+change.dpt))
        for (const [key,label] of [["added","Hinzufügen"],["removed","Trennen"],["others","Weitere Teilnehmer"]]) {
            if (!change[key].length) continue
            body.push(el("p","sub",t(label)))
            for (const x of change[key]) body.push(row(pic(x.sends?"box":"chip"),el("span","",el("b","",x.device)," · "+x.label,el("small","", " · "+x.space))))
        }
        body.push(...notes(change.notes),el("div","divider"))
    }
    if (result.unpaired.length) body.push(hint(t("Ohne Paar")+" · "+result.unpaired.map(id=>ctx.names?.get(id)||id).join(", ")))
    const apply=()=>ctx.edit("links/apply",{token:result.token},()=>{
        Object.assign(ctx.r,{sources:[],targets:[],addresses:null})
    })
    const actions=el("div","actions",button(t("Abbrechen"),null,close,"outline"),again && button(t("Ändern"),"edit",again),
        button(t("Übernehmen"),"check",result.token?apply:null,"primary"))
    pop(t("Vorschau"),...body,...notes(result.notes),actions)
}
export async function removal(ctx,object_id,group_address_id) {
    const result=await api("links/preview-removal",{revision:ctx.state.revision,links:[{object_id,group_address_id}]})
    summary(ctx,result)
}
async function preview(ctx) {
    const {r,state}=ctx
    if (!r.sources.length || !r.targets.length) return notify(t("Wähle Quelle und Ziel."))
    const mode=r.mode==="pairs"?"pairs":"shared"
    const size=mode==="pairs"?Math.min(r.sources.length,r.targets.length):1
    r.addresses=Array.from({length:size},(_,i)=>r.addresses?.[i]||{kind:"suggest"})
    const request={revision:state.revision,mode,sources:r.sources,targets:r.targets,addresses:r.addresses}
    const result=await api("links/preview",request)
    summary(ctx,result,()=>addresses(ctx))
}
async function addresses(ctx) {
    const {r,names}=ctx
    const list=await api("group-addresses")
    const body=[]
    r.addresses.forEach((a,i)=>{
        const ids=r.mode==="pairs"?[r.sources[i],r.targets[i]]:[...r.sources,...r.targets]
        body.push(hint(ids.map(id=>names.get(id)||id).join(" · ")))
        const fields=el("div","")
        function change(kind) {
            if (a.kind!==kind) a=r.addresses[i]={kind}
            fields.replaceChildren()
            if (kind==="existing") {
                a.group_address_id??=list[0]?.id
                fields.append(field(t("Gruppenadresse"),select(t("Gruppenadresse"),list.map(g=>[g.id,g.address+" "+g.name]),a.group_address_id,id=>a.group_address_id=+id)))
            }
            if (kind==="new") {
                for (const key of ["address","name"]) {
                    const label=t(key==="address"?"Gruppenadresse":"Name")
                    const control=input("text",label,a[key])
                    control.oninput=()=>a[key]=control.value
                    fields.append(field(label,control))
                }
            }
        }
        const options=[["suggest",t("Assistiert")],["new",t("Neu")]]
        if (list.length) options.push(["existing",t("Vorhanden")])
        body.push(field(t("Adressvergabe"),select(t("Adressvergabe"),options,a.kind,change)),fields)
        change(a.kind)
    })
    pop(t("Gruppenadressen"),...body,button(t("Vorschau"),"right",()=>preview(ctx),"primary"))
}
const groups=point=>new Set(point.objects.flatMap(o=>o.links.map(l=>l.group_address_id)))
function draw(rows) {
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg")
    svg.classList.add("wires")
    svg.setAttribute("aria-hidden","true")
    const container=rows.parentElement
    container.querySelector(".wires")?.remove()
    rows.append(svg)
    const visible=[...rows.querySelectorAll(".line")]
    // The middle column is the only geometry needed, regardless of project size.
    svg.setAttribute("viewBox","0 0 100 "+visible.length*100)
    svg.setAttribute("preserveAspectRatio","none")
    visible.forEach((line,i)=>{
        const source=line.querySelector("[data-source]")
        if (!source) return
        visible.forEach((other,j)=>{
            const target=other.querySelector("[data-target]")
            if (!target || ![...source.groups].some(g=>target.groups.has(g))) return
            const path=document.createElementNS(svg.namespaceURI,"path")
            const y=100*i+50,z=100*j+50
            path.setAttribute("d","M0 "+y+" C55 "+y+" 45 "+z+" 100 "+z)
            svg.append(path)
        })
    })
}
export async function board(ctx) {
    const {r,go,redraw}=ctx
    const [all,device]=await Promise.all([api("points"),r.id==null?null:api("devices/"+r.id)])
    if (device && !device.card.loaded) return [title(t("Nicht geladen")),hint(device.card.problem),button(t("Erneut laden"),"undo",redraw)]
    const head=device?hero(ctx,device.card,device.card.product,device.path):title(ctx.state.project)
    if (!all.length) return [head,hint(t("Keine Einträge"))]
    const byId=new Map()
    ctx.names=new Map()
    for (const point of all) for (const o of point.objects) {
        byId.set(o.id,point)
        ctx.names.set(o.id,point.device_name+" · "+point.label+" · "+o.name)
    }
    const source=all.filter(p=>p.side!=="load" || p.objects.some(o=>o.can_send))
    const target=all.filter(p=>p.side!=="control" || p.objects.some(o=>o.can_receive))
    if (!r.sources) {
        r.sources=[]
        r.targets=[]
        r.mode="single"
        const load=device?.card.side==="load"
        r.left=load?0:r.id||0
        r.right=load?r.id:0
        const point=source.find(p=>p.id===r.point)
        if (point && main(point)!=null) r.sources.push(main(point))
    }
    function bank(list,key,label) {
        const choices=new Map([[0,t("Alle")]])
        for (const x of list) choices.set(x.device_id,[x.device_name,x.device_address,x.space].filter(Boolean).join(" · "))
        return field(t(label),select(t(label),choices,r[key],id=>{
            r[key]=+id
            redraw()
        }))
    }
    const left=source.filter(x=>!r.left||x.device_id===r.left)
    const right=target.filter(x=>!r.right||x.device_id===r.right)
    const candidates=new Map()
    const area=el("div","")
    async function highlight() {
        if (!r.sources.length) return
        const ids=[...r.sources]
        const data=await api("links/candidates",{sources:ids})
        if (String(ids)!==String(r.sources)) return
        for (const x of data) candidates.set(x.object_id,x)
        area.querySelectorAll("[data-target]").forEach(b=>b.update())
    }
    function choose(point,key,drag=false) {
        const accept=id=>{
            if (key==="targets" && !r.sources.length) return notify(t("Wähle zuerst eine Quelle."))
            const current=r[key]
            if (r.mode==="single") r[key]=[id]
            else r[key]=current.includes(id)?current.filter(x=>x!==id):[...current,id]
            r.addresses=null
            if (key==="sources" && r.mode==="single") r.targets=[]
            if (drag || key==="targets" && r.mode==="single") return preview(ctx)
            redraw()
        }
        const id=main(point)
        if (id==null) details(ctx,point,accept)
        else accept(id)
    }
    let dragPoint
    function port(point,isSource,index) {
        if (!point) return el("span","")
        const key=isSource?"sources":"targets"
        const selected=r[key].findIndex(id=>byId.get(id)===point)
        const label=[point.label,point.device_name,point.device_address].join(" · ")
        const b=button(label,null,()=>choose(point,key),"port "+(isSource?"":"target ")+(selected>=0?" ison":""),true)
        b.groups=groups(point)
        b.ariaPressed=String(selected>=0)
        const tile=selected>=0?(r.mode==="pairs"?String(selected+1):pic("check")):isSource?image(keyIcon(index%4)):pic("chip")
        b.append(el("span","tile"+(isSource?"":" lamp"),tile),
            el("span","grow",el("b","clamp",point.label),el("small","clip",point.device_name+" · "+(point.device_address||point.space))),
            !r.table && el("span","socket"+(b.groups.size?" used":"")))
        if (isSource) {
            b.dataset.source=""
            b.draggable=true
            b.ondragstart=e=>{
                dragPoint=point
                e.dataTransfer.setData("text/plain",point.label)
                if (main(point)!=null && !r.sources.includes(main(point))) {
                    r.sources=r.mode==="single"?[main(point)]:[...r.sources,main(point)]
                    highlight()
                }
            }
            b.ondragend=()=>{dragPoint=null}
        } else {
            b.dataset.target=""
            b.update=()=>{
                const c=candidates.get(main(point))
                b.classList.toggle("fits",!!c?.fits)
                if (c?.reason) b.title=label+" · "+c.reason
            }
            b.update()
            b.ondragover=e=>{if (dragPoint) {e.preventDefault();b.classList.add("hover")}}
            b.ondragleave=()=>b.classList.remove("hover")
            b.ondrop=e=>{
                e.preventDefault()
                b.classList.remove("hover")
                if (!dragPoint) return
                if (main(dragPoint)==null) details(ctx,dragPoint,id=>{r.sources=[id];choose(point,"targets",true)})
                else choose(point,"targets",true)
            }
        }
        return b
    }
    function line(_,i) {
        const a=left[i],b=right[i]
        const links=a?.objects.flatMap(o=>o.links)||[]
        const link=links[0]
        const middle=link?button(link.address+(links.length>1?" +":""),null,()=>go({kind:"groups",id:link.group_address_id}),"ga"):
            a?tool(t("Verbinden"),"plus",()=>choose(a,"sources"),"ga empty"):el("span","")
        const side=(point,src)=>point?el("div","end",port(point,src,i),tool(t("Details")+" · "+point.label,"info",()=>details(ctx,point))):el("span","")
        return el("div",r.table?"gridrow":"diagram",side(a,true),middle,side(b,false))
    }
    const range=Array.from({length:Math.max(left.length,right.length)})
    area.append(windowed(range,100,line,r.table?"table":"diagramRows",()=>1,r.table?null:draw))
    const mode=(key,label)=>button(t(label),null,()=>{
        Object.assign(r,{mode:key,sources:[],targets:[],addresses:null})
        redraw()
    },key===r.mode?"sel":"")
    const change=table=>{r.table=table;redraw()}
    const tools=el("div","boardTools row",mode("single","Einzeln"),mode("shared","Gemeinsam"),mode("pairs","Paarweise"),
        el("div","grow"),tool(t("Diagramm"),"wire",()=>change(false),!r.table?"sel":""),tool(t("Tabelle"),"table",()=>change(true),r.table?"sel":""))
    const controls=el("div","banks",bank(source,"left","Quellen"),pic("arrow"),bank(target,"right","Ziele"))
    const review=button(t("Vorschau"),"check",r.sources.length&&r.targets.length?()=>preview(ctx):null,"primary")
    highlight()
    return [head,title(t("Verbindungen"),review),hint(t("Wähle Quelle und Ziel oder ziehe sie zueinander.")),controls,tools,
        r.mode!=="single" && hint(t("Auswahl")+" · "+r.sources.length+" → "+r.targets.length),area]
}
