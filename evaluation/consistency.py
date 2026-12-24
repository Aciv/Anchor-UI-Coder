"""Read-only Chromium consistency diagnostics for final rendered pages."""

import json
from collections import Counter
from html import escape
from pathlib import Path

from anchorUICoder.common.files import _save_json
from anchorUICoder.common.tree import walk

LABELS = {
    "ancestor_offset": "疑似重复计入定位祖先偏移",
    "sibling_drift": "同组起点偏差发生变化",
    "cross_slot_cover": "其他区域的不透明背景遮挡",
    "unmatched_selector": "选择器未命中",
    "layout_wrapper": "布局容器可能多包了一层",
    "position_context": "核对绝对定位参照与偏移",
    "media_scale": "素材尺寸与参考框差异大",
    "large_control_icon": "控件内图标过大",
    "collapsed_media": "素材尺寸为零",
    "image_unloaded": "图片未加载",
    "outside_view": "图片在可视范围外",
    "mostly_clipped": "图片大部分被裁切",
}


def inspect(snapshot, document, tree):
    nodes = {}
    assets = {}
    parents = {c["id"]: n["id"] for n in walk(tree) for c in n.get("children", [])}
    owners = {
        child["id"]: f"s{i}"
        for i, region in enumerate(
            tree.get("children", []) if tree["id"] == "root" else [tree], 1
        )
        for child in walk(region)
    }
    for n in walk(tree):
        m = n.get("measure", {})
        nodes[n["id"]] = dict(
            id=n["id"],
            parent=parents.get(n["id"]),
            slot=owners.get(n["id"]),
            foreground=n.get("layer", {}).get("role") == "foreground",
            label=n.get("text") or n.get("name"),
            crop=n.get("artwork", {}).get("crop"),
            decoration=n.get("layer", {}).get("role") in ("decoration", "background"),
            extent=m.get("target") if m.get("source") == "content" else None,
            kind=n.get("kind"),
            layout=n.get("layout"),
            direct=m.get("target") if m.get("source") == "direct" else None,
        )
        a = n.get("artwork") or {}
        if a.get("asset") and a.get("crop"):
            assets[a["asset"]] = dict(id=n["id"], crop=a["crop"])
    script = Path(__file__).with_suffix(".js").read_text()
    data = snapshot.inspect_dom(document, script, dict(nodes=nodes, assets=assets))
    issues = data["findings"]
    data["summary"] = dict(
        groups=len({(x["slot"], x["code"]) for x in issues}),
        total=len(issues),
        observed=sum(x["level"] == "observed" for x in issues),
        by_code=dict(Counter(x["code"] for x in issues)),
    )
    return data


def write_report(out, data, *, webpage="index.html", reference="reference.png"):
    _save_json(out / "consistency.json", data)
    w, h = data["viewport"]
    head = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>布局一致性检查</title><style>
body{font:15px/1.55 system-ui;background:#f1f5f8;color:#173550;margin:20px}
a,button{color:#065b97}button{display:block;text-align:left;background:white;border:1px solid #cbd9e5;padding:9px;width:100%;cursor:pointer;border-radius:7px;margin-bottom:5px;font:inherit;overflow-wrap:anywhere}
button.active{border:2px solid #006ac4;background:#e5f3ff}
main{display:grid;grid-template-columns:minmax(0,2fr) minmax(275px,1fr);gap:18px}section{position:sticky;align-self:start;top:12px}
figure{margin:0;position:relative;overflow:hidden}img{width:100%;display:block}#box{position:absolute;outline:3px solid #e50056;background:#ff00551c;pointer-events:none;outline-offset:-2px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:30vh;overflow:auto;background:white;padding:10px}summary{margin:10px 0;font-weight:bold;cursor:pointer}small{color:#53697c}
@media(max-width:760px){main{display:block}section{position:static}}</style>"""
    doc = [
        head,
        f"<h2>布局一致性检查 · {escape(out.name)}</h2>",
        f'<a href="{escape(webpage)}">最终网页</a> · <a href="{escape(reference)}">参考图</a> · <a href="consistency.json">全部数据及定位容器</a>',
        f"<p>共 {data['summary']['total']} 条记录。观测为当前视口事实，待核对项仅提示可能的原因。选择器未命中时标示相似元素或所在区域。</p>",
        '<main><section><figure><img src="compiled.png"><div id="box" hidden></div></figure><pre id="detail"></pre></section><aside>',
    ]
    groups = {}
    for i, item in enumerate(data["findings"]):
        groups.setdefault((item["slot"], item["code"]), []).append((i, item))
    for (slot, code), items in groups.items():
        level = "观测" if items[0][1]["level"] == "observed" else "待核对"
        doc.append(
            f"<details open><summary>{level} · {escape(slot or '全局')} · {LABELS[code]} × {len(items)}</summary>"
        )
        for i, item in items:
            name = item.get("cssSelector") or item.get("src") or item["selector"]
            if item.get("delta"):
                name += f"　Δ {item['delta']} px"
            doc.append(f'<button data-i="{i}">{escape(name)}</button>')
        doc.append("</details>")
    if not groups:
        doc.append("本次未发现上述问题。")
    rows = json.dumps(data["findings"], ensure_ascii=False).replace("<", r"\u003c")
    doc.append(
        f"</aside></main><script>const rows={rows},W={w},H={h};"
        + r"""
    const buttons=document.querySelectorAll('button'),box=document.querySelector('#box');
    buttons.forEach(b=>b.onclick=()=>{
      buttons.forEach(a=>a.classList.toggle('active',a===b));
      const row=rows[b.dataset.i], [x,y,r,d]=row.box;
      const outside = x>=W || y>=H || r<=0 || d<=0;
      document.querySelector('#detail').textContent=JSON.stringify(row,null,2);
      box.hidden=outside;
      if(outside) document.querySelector('#detail').prepend('元素已在视口外，以下为实际位置。\n');
      Object.assign(box.style,{left:100*x/W+'%',top:100*y/H+'%',width:100*(r-x)/W+'%',height:100*(d-y)/H+'%'})
    });buttons[0]?.click()</script>"""
    )
    (out / "consistency.html").write_text("".join(doc))
    return data["summary"]


def audit(snapshot, document, tree, out):
    data = inspect(snapshot, document, tree)
    return write_report(out, data)
