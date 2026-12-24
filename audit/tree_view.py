"""Local viewer for detection and layout trees."""

from anchorUICoder.common.paths import link
from anchorUICoder.common.tree import walk


def preview(paths, plan, dom=None):
    import json

    out = paths.audit
    forest = json.loads(paths.forest_data.read_text())
    nodes = {x["id"]: x for x in forest["nodes"]}

    def branch(k):
        n = nodes[k]
        return dict(
            id=k,
            name=n["kind"],
            bbox=n["bbox"],
            children=[branch(i) for i in n["children"]],
        )

    data = {
        "forest": [branch(k) for k in forest["root_children"]],
        "tree": plan["root"]["children"],
        "boxes": {k: n["bbox"] for k, n in nodes.items()},
        "dom": dom or {},
    }
    page = """<!doctype html><html lang=zh><meta charset=utf-8><title>视觉森林与布局树</title>
<style>body{font:14px system-ui;margin:0;color:#193249;background:#edf2f6}header{padding:14px}button,select{font:inherit;padding:6px}main{display:grid;grid-template-columns:36% 64%}aside{background:white;overflow:auto;height:84vh}article{padding:8px;min-width:0}canvas{width:100%;display:block}button{border:0;background:none;cursor:pointer;text-align:left}button:hover,.on{background:#d2e8ff}small{color:#5a6b7e}details{padding-left:12px}#info{padding:10px}a{color:#145a85}</style>
<header><select id=mode><option value=tree>生成前语义树</option><option value=forest>原始视觉森林</option></select> <label><input id=all type=checkbox>显示全部检测框</label>　蓝色为选中节点范围，橙色为锚点，红色虚线为叶节点预测，紫点为模型中心，青框为共享区域内的标签，虚线为采样范围，粉框为墨迹，红色实线为候选裁片，绿色为最终 DOM。 <a href="index.html">最终网页</a></header>
<main><aside id=nodes></aside><article><div id=info></div><canvas id=pic></canvas></article></main><script>
const d=DATA, el=id=>document.getElementById(id),image=new Image(),canvas=el('pic'),ctx=canvas.getContext('2d');
let current;
function box(b,color,size){if(!b)return;ctx.lineWidth=size;ctx.strokeStyle=color;ctx.strokeRect(b[0],b[1],b[2]-b[0],b[3]-b[1])}
function render(n){
current=n;ctx.drawImage(image,0,0);
if(el('all').checked)Object.values(d.boxes).forEach(b=>box(b,'#56657b90',2));
box(n.bbox||n.evidence,'#1676d8',4);
const ids=new Set();function collect(v){for(let k of v.usable||[])ids.add(k);v.children.forEach(collect)}collect(n);
ids.forEach(i=>box(d.boxes[i],'#f77800',3));box(d.dom[n.id],'#059354',3);
box(n.label_bbox,'#009aa4',4);ctx.setLineDash([6,5]);box(n.sample_bbox,'#963d84',2);ctx.setLineDash([]);box(n.ink_bbox,'#ec3683',2);
if(n.prediction){ctx.setLineDash([9,4]);box(n.prediction,'#dc2942',4);ctx.setLineDash([])}
if(n.center){ctx.beginPath();ctx.arc(...n.center,6,0,2*Math.PI);ctx.fillStyle='#8833ff';ctx.fill()}
el('info').textContent=n.id+' '+n.name+' '+(n.text||'')+' '+(n.visual||n.kind||'')+' · '+(n.ink?n.ink[0]+' / 墨迹高 '+n.ink[1]+'px · ':n.sample?n.sample+' · ':'')+(n.fill?'背景 '+n.fill+' · ':'')+ (n.repeat_style?'重复控件 '+JSON.stringify(n.repeat_style)+' · ':'')+(n.font_px?'试排字号约 '+n.font_px+'px · ':'')+(n.line_height?'行高约 '+n.line_height+'px · ':'')+(n.inset_x?'左右留白 '+n.inset_x.join('/')+'px · ':'')+(n.label_source?'共享框 b'+n.label_source+' · ':'')+(ids.size?'关联框 '+[...ids].join(', '):n.label_source?'标签定位':'无绑定')+(n.position_check?' · '+n.position_check:'')+(n.match_iou?' · 坐标匹配 '+n.match_iou:'')+(Object.keys(n.ignored||{}).length?' · 忽略 '+JSON.stringify(n.ignored):''); 
if(n.node_id)el('info').textContent+=' · '+n.node_id+' · 初始 '+(n.original_ids.join(', ')||'无')+(n.prediction?' · 预测 '+n.prediction.join(', '):'');
if(n.painted_by)el('info').textContent+=' · 采用 '+n.painted_by+' 截图时已包含';
for(const candidate of n.candidates_art||[])box(candidate.crop,'#d42f54',3);
if(n.artwork?.crop){box(n.artwork.crop,'#d42f54',3);el('info').textContent+=' · 候选裁片 '+n.artwork.crop.join(', ')}
if(n.layer?.role){
el('info').textContent+=' · '+n.layer.role+' · '+(n.layer.z==null?'按树顺序':'z='+n.layer.z);

}
if(n.constraint){
const c=n.constraint,v=n.validation;
el('info').textContent+=' · 来源 '+c.source+' · '+(n.strategy?.mode||'叶节点')+' · '+(c.binding||c.skip||'')+(v?' · '+(v.issues.join(', ')||'检查通过')+' · 全局差 '+(v.delta?.slice(0,2)||'—')+' · 同级差 '+(v.peer_delta||'—')+' · 父级内差 '+(v.local_delta||'—'):'');
}
}
function add(n,parent){
const line=document.createElement(n.children.length?'details':'div');line.open=true;
const title=document.createElement(n.children.length?'summary':'div');const b=document.createElement('button');
b.textContent=n.id+' '+(n.visual||n.kind||'')+' '+n.name+' '+(n.layout||'')+' '+(n.usable||[]).join(',')+(n.label_source?' ◇'+n.label_source:'');
b.onclick=e=>{e.preventDefault();document.querySelectorAll('.on').forEach(x=>x.classList.remove('on'));b.classList.add('on');render(n)};
title.append(b);line.append(title);parent.append(line);n.children.forEach(c=>add(c,line))}
function init(){el('nodes').replaceChildren();const list=d[el('mode').value];list.forEach(n=>add(n,el('nodes')));render(list[0]||{name:'空',id:'',children:[]})}
image.onload=()=>{canvas.width=image.width;canvas.height=image.height;init()};image.src='reference.png';el('mode').onchange=init;el('all').onchange=()=>render(current)
</script></html>"""
    if dom is None:
        page = page.replace(
            '绿色为最终 DOM。 <a href="index.html">最终网页</a>',
            '当前为生成前预览。 <a href="reference.png">查看原图</a>',
        )
    page = page.replace("reference.png", link(paths.reference, out)).replace(
        "index.html", link(paths.html, out)
    )
    (out / "tree.html").write_text(
        page.replace(
            "DATA", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
        )
    )


def coverage(paths, plan, data):
    """Render a side-by-side, offline report without rerunning any model."""
    from html import escape

    out = paths.audit
    labels = {n["id"]: n["name"] for n in walk(plan["root"])}

    def counts(rows):
        return " + ".join(map(str, rows)) or "—"

    def title(g):
        return escape(g["id"] + " · " + labels.get(g["id"], ""))

    body = []
    for group in data["groups"]:
        missing = group["missing"]
        status = (
            ("缺失或不可见 " + ", ".join(missing))
            if missing
            else "顺序错误"
            if not group["ordered"]
            else "换行偏差"
            if group["expected_rows"] and group["actual_rows"] != group["expected_rows"]
            else "匹配"
        )
        body.append(
            f"<tr><th>{title(group)}</th><td>{group['expected'] - len(missing)} / {group['expected']}</td><td>{counts(group['expected_rows'])}</td><td>{counts(group['actual_rows'])}</td><td>{escape(status)}</td></tr>"
        )
    uncertain = "、".join(title(g) for g in data["unverified"]) or "无"
    table = (
        "".join(body) or '<tr><td colspan="5">未匹配到可逐项核对的兄弟组。</td></tr>'
    )
    images = "".join(
        f'<figure><figcaption>{name}</figcaption><a href="{file}"><img src="{file}"></a></figure>'
        for name, file in [
            ("参考截图", link(paths.reference, out)),
            ("最终渲染", "compiled.png"),
        ]
    )
    (out / "content.html").write_text(
        f"""<!doctype html><html lang="zh"><meta charset=utf-8><title>可见内容检查</title>
<style>body{{background:#f1f5f9;color:#17324a;font:15px system-ui;margin:28px}}table{{border-collapse:collapse;background:white;width:100%}}td,th{{text-align:left;padding:12px;border-bottom:1px solid #d6e0e9}}main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(360px,100%),1fr));gap:14px}}figure{{margin:0}}img{{width:100%;background:white}}figcaption{{padding:10px 0;font-weight:bold}}a{{color:#0969a4}}</style>
<h2>{escape(out.name)} · 可见内容检查</h2><p><a href="tree.html">树和锚点</a>　<a href="{link(paths.html, out)}">最终网页</a>　<a href="content-audit.json">逐项记录</a></p>
<p>应有项来自语义树，参考行数由子框推算。只核对能匹配的同级元素。此表无法证明整页内容完整。</p>
<table><tr><th>组</th><th>匹配可见 / 应有</th><th>参考每行项数</th><th>实际每行项数</th><th>状态</th></tr>{table}</table>
<p>无法逐项验证的候选组　{uncertain}</p><main>{images}</main></html>""",
        encoding="utf8",
    )
