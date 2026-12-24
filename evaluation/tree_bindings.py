"""Associate semantic nodes with the actual browser DOM."""

from anchorUICoder.common.tree import walk

MEASURE = """()=>Array.from(document.querySelectorAll('[data-t]'),e=>{
const r=e.getBoundingClientRect(),s=e.closest('[data-slot]');
return {id:e.dataset.t,slot:s?.dataset.slot ?? "s1",box:[r.left,r.top,r.right,r.bottom],tag:e.localName,text:Array.from((e.innerText||e.placeholder||'').trim()).slice(0,80).join('')}
})"""


def measure(snapshot, document, slots):
    from collections import Counter

    rows = snapshot.inspect_dom(document, MEASURE)
    counts = Counter(r["id"] for r in rows)
    lookup = {
        k: {n["id"]: n for branch in s["branches"] for n in walk(branch)}
        for k, s in slots.items()
    }
    for row in rows:
        n = lookup.get(row["slot"], {}).get(row["id"])
        row["valid"] = bool(n and counts[row["id"]] == 1)
        if row["valid"]:
            row.update(name=n["name"], anchors=n["usable"], target=n["evidence"])
    return rows
