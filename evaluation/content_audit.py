"""Check visible content and match repeated siblings independently of their positions."""

import re

from anchorUICoder.common.tree import lines, walk

# Inspect text ranges rather than innerText alone: hidden or clipped descendants
# may still be present in the HTML. Measure each occurrence, including repeats.
INSPECT = r"""()=>{
function visible(el,rect,checkCover=false) {
 let x=0,y=0,r=innerWidth,b=innerHeight;
 if(!rect.width||!rect.height)return false;
 for(let e=el;e;e=e.parentElement){
   const s=getComputedStyle(e),q=e.getBoundingClientRect();
   if(s.visibility!=='visible'||s.display==='none'||+s.opacity===0)return false;
   if(s.overflowX!=='visible'){x=Math.max(x,q.left);r=Math.min(r,q.right)}
   if(s.overflowY!=='visible'){y=Math.max(y,q.top);b=Math.min(b,q.bottom)}
 }
 if(checkCover){
   for(const [f,v] of [[.25,.35],[.5,.5],[.75,.65]]){
     const x=rect.left+rect.width*f,y=rect.top+rect.height*v;
     for(const hit of document.elementsFromPoint(x,y)){
       if(hit===el||el.contains(hit))break;
       if(!hit.contains(el)&&getComputedStyle(hit).backgroundColor!=='rgba(0, 0, 0, 0)'&&+getComputedStyle(hit).opacity>.9)return false
     }
   }
 }
 return Math.min(r,rect.right)-Math.max(x,rect.left)>=rect.width*.9 &&
        Math.min(b,rect.bottom)-Math.max(y,rect.top)>=rect.height*.65
}
function hasFollowingBlock(el){
 for(let cur=el;cur && cur!==document.body && !cur.hasAttribute('data-slot');cur=cur.parentElement){
  const s=getComputedStyle(cur.parentElement);
  if(s.display.includes('flex') && s.flexDirection.startsWith('row'))return false;
  if(cur.nextElementSibling)return true;
 }
 return false;
}
const elements=Array.from(document.querySelectorAll(document.querySelector('[data-slot]') ? '[data-slot] *' : 'body,body *')), index=new Map(elements.map((e,i)=>[e,i]));
const groups=[],items={};
for(const el of elements){
 const slot=el.closest('[data-slot]')?.dataset.slot ?? 's1';
 const list=items[slot]??=[];
 for(const t of el.childNodes){
  if(t.nodeType!==3||!t.textContent.trim()||el.closest('style,script,option,textarea'))continue;
  const range=document.createRange();range.selectNodeContents(t);
  const boxes=Array.from(range.getClientRects()).filter(r=>r.width>0);
  if(boxes.length&&boxes.every(r=>visible(el,r,true)))list.push(t.textContent.trim());
 }
 if(el.matches('input,select,textarea,img')&&visible(el,el.getBoundingClientRect()))
   list.push('@'+el.localName+':'+(el.placeholder||el.value||el.alt||''));
 if(el.children.length<2)continue;
 const entries=Array.from(el.children,e=>{
   let rect=e.getBoundingClientRect();
   return {index:index.get(e),text:e.innerText?.trim()||'',uid:e.dataset.t,
           box:[rect.left,rect.top,rect.right,rect.bottom],visible:visible(e,rect,true)&&e.scrollWidth<=e.clientWidth+3}
 });
 if(entries.filter(e=>e.text).length>=2)groups.push({slot,entries,following:hasFollowingBlock(el)});
}
return {items,groups}
}"""


def inspect(snapshot, document, slots):
    data = snapshot.inspect_dom(document, INSPECT)
    groups = match_groups(slots, data["groups"])
    seen = {g["id"] for g in groups}
    uncertain = [
        dict(
            slot=k, id=n["id"], expected=len(n["children"]), rows=n.get("row_hint", [])
        )
        for k, n in sibling_sets(slots)
        if n["id"] not in seen
    ]
    return {"items": data["items"], "groups": groups, "unverified": uncertain}


def aliases(value):
    # Compare a semantic role + label to the full string or a path suffix.
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", value)

    def norm(t):
        return re.sub(r"[\W_]+", "", t.lower().replace("++", "pp"))

    result = {norm(value)}
    parts = value.split(maxsplit=1)
    if len(parts) == 2:
        result.add(norm(parts[1]))
    for tail in re.split(r"[/|:]", value)[1:]:
        result.add(norm(tail))
    return {s for s in result if len(s) >= 2}


def sibling_sets(slots):
    for key, slot in slots.items():
        for branch in slot.get("branches", []):
            for node in walk(branch):
                children = node["children"]
                if len(children) >= 3 and all(not c["children"] for c in children):
                    yield key, node


def match_groups(slots, candidates):
    """Only compare like siblings in one slot. Ambiguous groups remain unverified."""
    matches = []
    used_indices = set()
    for key, node in sibling_sets(slots):
        children = node["children"]
        ranked = []
        for candidate in candidates:
            if candidate["slot"] != key or any(
                e["index"] in used_indices for e in candidate["entries"]
            ):
                continue
            entries = candidate["entries"]
            pairs = []
            used = set()
            for c in children:
                tokens = aliases(c["name"])
                choices = [
                    e
                    for e in entries
                    if e["index"] not in used and tokens & aliases(e["text"])
                ]
                if not choices:
                    continue
                e = choices[0]
                used.add(e["index"])
                pairs.append(
                    dict(
                        id=c["id"],
                        target=c.get("evidence") if c.get("usable") else None,
                        **e,
                    )
                )
            score = len(pairs) / max(len(entries), len(children))
            if score >= 0.65:
                ranked.append(
                    (score, pairs, len(entries), candidate.get("following", False))
                )
        ranked.sort(key=lambda r: r[0], reverse=True)
        if not ranked or len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
            continue
        _, pairs, count, following = ranked[0]
        used_indices.update(e["index"] for e in pairs)
        present = {e["id"] for e in pairs if e["visible"]}
        indices = [e["index"] for e in pairs]
        matches.append(
            dict(
                id=node["id"],
                slot=key,
                expected=len(children),
                actual=count,
                following=following,
                missing=[
                    c["name"]
                    for c in children
                    if c.get("kind") not in ("image", "icon") and c["id"] not in present
                ],
                ordered=indices == sorted(indices),
                members=pairs,
                expected_rows=lines(
                    [c.get("evidence") if c.get("usable") else None for c in children]
                ),
                actual_rows=lines(
                    [
                        e["box"]
                        for e in sorted(pairs, key=lambda e: e["index"])
                        if e["visible"]
                    ]
                ),
            )
        )
    return matches


def unresolved(audit):
    return {g["id"] for g in audit.get("unverified", []) if g.get("rows")}


def summary(final):
    return {
        "groups": len(final["groups"]),
        "unresolved": sorted(unresolved(final)),
        "unverified": len(final["unverified"]),
        "order_errors": [g["id"] for g in final["groups"] if not g["ordered"]],
        "missing": [name for g in final["groups"] for name in g["missing"]],
        "row_mismatches": [
            g["id"]
            for g in final["groups"]
            if g["expected_rows"] and g["expected_rows"] != g["actual_rows"]
        ],
    }
