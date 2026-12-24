"""Render the final layout tree over the original screenshot.

This is a tree-only audit: target boxes, source confidence, binding/skip and
DOM issues. It deliberately does not draw the generated HTML geometry.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from anchorUICoder.common.paths import PagePaths
from PIL import Image, ImageDraw, ImageFont

COLORS = {
    "region": (32, 112, 214),
    "direct": (0, 150, 90),
    "content": (226, 138, 0),
    "estimate": (190, 170, 0),
    "unknown": (120, 120, 120),
}
UNMATCHED = (220, 40, 40)
ISSUE = (210, 30, 150)


def _walk(node):
    yield node
    for child in node.get("children", []):
        yield from _walk(child)


def _font(size=12):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _label(draw, xy, text, font, color, pad=2):
    x, y = xy
    box = draw.textbbox((x, y), text, font=font)
    draw.rectangle(
        (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad),
        fill=(255, 255, 255, 220),
        outline=color,
        width=1,
    )
    draw.text((x, y), text, font=font, fill=(20, 20, 20, 255))


def _dashed_rect(draw, box, color, width=1, dash=4, gap=3):
    x1, y1, x2, y2 = (round(v) for v in box)
    for x in range(x1, x2, dash + gap):
        draw.line((x, y1, min(x + dash, x2), y1), fill=color, width=width)
        draw.line((x, y2, min(x + dash, x2), y2), fill=color, width=width)
    for y in range(y1, y2, dash + gap):
        draw.line((x1, y, x1, min(y + dash, y2)), fill=color, width=width)
        draw.line((x2, y, x2, min(y + dash, y2)), fill=color, width=width)


def _forest_boxes(page_dir: Path):
    path = PagePaths(page_dir.parents[1], page_dir.name).forest_data
    if not path.is_file():
        return {}
    data = json.loads(path.read_text())
    return {
        str(node["id"]): node["bbox"]
        for node in data.get("nodes", [])
        if node.get("id") is not None and node.get("bbox")
    }


def render_page(page_dir: Path, out_dir: Path, labels=True):
    tree = json.loads((page_dir / "tree.json").read_text())
    forest = _forest_boxes(page_dir)
    ref = Image.open(PagePaths(page_dir.parents[1], page_dir.name).reference).convert(
        "RGBA"
    )
    overlay = Image.new("RGBA", ref.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = _font(11)
    small = _font(9)
    counts = Counter()
    issues = Counter()
    node_count = 0
    target_count = 0
    unmatched_count = 0
    partial_count = 0
    overlap_count = 0
    rejected = Counter()
    seen_anchors = set()
    for node in _walk(tree):
        node_count += 1
        measure = node.get("measure") or {}
        target = measure.get("target")
        source = measure.get("source", "unknown")
        binding = measure.get("binding")
        skip = measure.get("skip")
        if measure.get("partial"):
            partial_count += 1
        if measure.get("overlaps"):
            overlap_count += 1
        dom_issues = (node.get("dom") or {}).get("issues") or []
        color = COLORS.get(source, COLORS["unknown"])
        counts[source] += 1
        if binding == "unmatched":
            color = UNMATCHED
            unmatched_count += 1
        for issue in dom_issues:
            issues[issue] += 1
        is_container = bool(node.get("children"))
        tag = node["id"]
        if skip:
            tag += " !" + skip.replace(" ", "_")[:18]
        if binding == "unmatched":
            tag += " UNMATCHED"
        if target:
            target_count += 1
            x1, y1, x2, y2 = (round(v) for v in target)
            fill = color + ((20 if is_container else 0) if not labels else 30,)
            draw.rectangle(
                (x1, y1, x2, y2),
                fill=fill,
                outline=color,
                width=3 if is_container else 1,
            )
            if labels:
                _label(draw, (x1 + 2, max(0, y1 + 1)), tag, small, color)
            if dom_issues:
                draw.rectangle(
                    (x2 - 8, y1 - 8, x2, y1),
                    fill=ISSUE + (230,),
                    outline=(255, 255, 255, 255),
                )
        else:
            # Show the evidence that was considered and rejected, so a missing
            # target is distinguishable from a missing detection.
            for anchor in node.get("anchors") or []:
                anchor = str(anchor)
                box = forest.get(anchor)
                if not box or anchor in seen_anchors:
                    continue
                seen_anchors.add(anchor)
                rejected["anchors"] += 1
                _dashed_rect(draw, box, (190, 55, 55, 210), width=1)
                if labels:
                    ax, ay = round(box[0]) + 2, round(box[1]) + 1
                    _label(draw, (ax, ay), "a" + anchor, small, (190, 55, 55))
            center = node.get("center") or []
            if len(center) == 2:
                cx, cy = center
                draw.line((cx - 6, cy, cx + 6, cy), fill=color, width=2)
                draw.line((cx, cy - 6, cx, cy + 6), fill=color, width=2)
                if labels or is_container:
                    _label(draw, (cx + 6, cy - 6), tag + " no_bbox", small, color)
    result = Image.alpha_composite(ref, overlay).convert("RGB")
    no_bbox = node_count - target_count
    stamp = (
        f"{page_dir.name}  nodes={node_count}  targets={target_count}  no_bbox={no_bbox}  "
        f"region={counts['region']} direct={counts['direct']} "
        f"content={counts['content']} estimate={counts['estimate']} "
        f"unknown={counts['unknown']} unmatched={unmatched_count}  "
        f"partial={partial_count} overlap={overlap_count}  "
        f"rejected_anchor_boxes={rejected['anchors']}  issues={dict(issues)}"
    )
    header = Image.new("RGB", (result.width, 32), "#f2f5f8")
    hd = ImageDraw.Draw(header)
    hd.text((8, 9), stamp, font=font, fill="#17324a")
    out = Image.new("RGB", (result.width, result.height + 32), "white")
    out.paste(header, (0, 0))
    out.paste(result, (0, 32))
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = "tree" if labels else "tree-clean"
    path = out_dir / f"{suffix}-{page_dir.name}.png"
    out.save(path)
    return path, counts, issues, target_count


def page_summary(page_dir: Path):
    tree = json.loads((page_dir / "tree.json").read_text())
    rows = []
    no_bbox = 0

    def walk(node, parent=None, depth=0):
        nonlocal no_bbox
        measure = node.get("measure") or {}
        target = measure.get("target")
        dom = node.get("dom") or {}
        rows.append(
            {
                "id": node["id"],
                "parent": parent or "",
                "depth": depth,
                "target": target,
                "source": measure.get("source", "unknown"),
                "confidence": measure.get("confidence") or {},
                "binding": measure.get("binding", ""),
                "skip": measure.get("skip", ""),
                "issues": dom.get("issues") or [],
                "container": bool(node.get("children")),
                "text": node.get("text") or "",
                "center": node.get("center") or [],
                "anchors": node.get("anchors") or [],
                "soft_anchors": node.get("soft_anchors") or {},
                "ignored": node.get("ignored") or {},
                "partial": bool(measure.get("partial")),
                "expanded": bool(measure.get("expanded")),
                "overlaps": measure.get("overlaps") or [],
                "raise": bool(measure.get("raise")),
                "trimmed": bool(measure.get("trimmed_from")),
                "artwork": node.get("artwork") or {},
                "position_check": node.get("position_check") or "",
            }
        )
        if not target:
            no_bbox += 1
        for child in node.get("children", []):
            walk(child, node["id"], depth + 1)

    walk(tree)
    return rows, no_bbox


def _html_index(pages, out):
    from html import escape

    sections = []
    stats = []
    for page in pages:
        rows, no_bbox = page_summary(page)
        name = page.name
        target = sum(1 for r in rows if r["target"])
        sources = Counter(r["source"] for r in rows)
        unmatched = sum(1 for r in rows if r["binding"] == "unmatched")
        issues = Counter(i for r in rows for i in r["issues"])
        rejected = Counter(
            reason for r in rows for reason in (r["ignored"] or {}).values()
        )
        skips = Counter(r["skip"] for r in rows if r["skip"])
        partial = sum(1 for r in rows if r["partial"])
        soft = sum(len(r["soft_anchors"]) for r in rows)
        overlap = sum(1 for r in rows if r["overlaps"])
        stats.append(
            (
                name,
                len(rows),
                target,
                no_bbox,
                sources,
                unmatched,
                issues,
                skips,
                rejected,
                partial,
                soft,
                overlap,
            )
        )
        table = []
        for r in rows:
            cls = (
                "no-bbox"
                if not r["target"]
                else ("unmatched" if r["binding"] == "unmatched" else "")
            )
            conf = r["confidence"]
            conf_text = (
                "/".join(str(conf.get(k, 0)) for k in ("hard", "soft", "unknown"))
                if conf
                else ""
            )
            ignored = " ".join(
                f"{k}:{v}" for k, v in sorted((r["ignored"] or {}).items())
            )
            soft_text = " ".join(
                f"{k}:{v}" for k, v in sorted((r["soft_anchors"] or {}).items())
            )
            flags = []
            if r["partial"]:
                flags.append("partial")
            if r["expanded"]:
                flags.append("expanded")
            if r["overlaps"]:
                flags.append("overlap=" + ",".join(r["overlaps"]))
            if r["raise"]:
                flags.append("raised")
            if r["trimmed"]:
                flags.append("trimmed")
            art = r["artwork"]
            if art:
                flags.append("art=" + art.get("crop_source", "?"))
                if art.get("absorbed"):
                    flags.append("absorbed=" + str(len(art["absorbed"])))
            if r["position_check"]:
                flags.append("salvage")
            table.append(
                "<tr class='{}'><td>{}</td><td>{}</td><td>{}</td><td>{}</td>"
                "<td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td>"
                "<td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                    cls,
                    escape(r["id"]),
                    r["depth"],
                    escape(r["parent"]),
                    "yes" if r["target"] else "NO",
                    escape(r["source"]),
                    escape(conf_text),
                    escape(r["binding"]),
                    escape(r["skip"]),
                    escape(",".join(str(a) for a in r["anchors"])),
                    escape(soft_text[:60]),
                    escape(ignored[:60]),
                    escape(",".join(str(round(v)) for v in r["center"])),
                    escape(",".join(flags)),
                    escape(",".join(r["issues"])),
                )
            )
        sections.append(
            f"""
<section>
  <h2>{escape(name)}</h2>
  <p><a href="tree-{escape(name)}.png">full labels</a> ·
     <a href="tree-clean-{escape(name)}.png">boxes only</a></p>
  <img class="audit" src="tree-{escape(name)}.png" alt="{escape(name)} tree audit">
  <details><summary>node table ({len(rows)})</summary>
  <table><thead><tr><th>id</th><th>depth</th><th>parent</th><th>target</th>
  <th>source</th><th>hard/soft/unknown</th><th>binding</th><th>skip</th>
  <th>anchors</th><th>soft anchors</th><th>ignored anchors</th><th>center</th>
  <th>flags</th><th>issues</th>
  </tr></thead><tbody>{"".join(table)}</tbody></table></details>
</section>"""
        )
    stat_rows = "".join(
        "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td>"
        "<td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td>"
        "<td>{}</td></tr>".format(
            escape(name),
            n,
            target,
            no_bbox,
            " ".join(f"{k}:{v}" for k, v in sorted(sources.items())),
            unmatched,
            partial,
            overlap,
            "skip "
            + " ".join(f"{k}:{v}" for k, v in sorted(skips.items()))
            + "<br>anchor "
            + " ".join(f"{k}:{v}" for k, v in sorted(rejected.items())),
            soft,
            " ".join(f"{k}:{v}" for k, v in sorted(issues.items())),
        )
        for name, n, target, no_bbox, sources, unmatched, issues, skips, rejected, partial, soft, overlap in stats
    )
    html = f"""<!doctype html>
<meta charset="utf-8">
<title>Final layout tree audit</title>
<style>
body {{ font: 14px/1.5 system-ui, sans-serif; margin: 24px; color: #17324a; }}
h1 {{ margin: 0 0 4px; }} h2 {{ margin-top: 36px; }}
table {{ border-collapse: collapse; font-size: 12px; }}
th, td {{ border: 1px solid #c9d5df; padding: 3px 7px; text-align: left; }}
th {{ background: #eef3f7; position: sticky; top: 0; }}
tr.no-bbox td {{ background: #f4f4f4; color: #777; }}
tr.unmatched td {{ background: #ffe8e8; }}
img.audit {{ max-width: 100%; border: 1px solid #c9d5df; }}
.legend span {{ display: inline-block; margin-right: 14px; }}
.sw {{ display: inline-block; width: 12px; height: 12px; border: 2px solid; vertical-align: -2px; }}
details {{ margin-top: 8px; }} summary {{ cursor: pointer; }}
</style>
<h1>Final layout tree audit</h1>
<p>Only the tree's target boxes are drawn on the original screenshot. The generated HTML geometry is not drawn.
Dashed red boxes are candidate detector anchors the tree considered but rejected for a node without a target.</p>
<p class="legend">
<span><i class="sw" style="border-color:#2070d6"></i> region</span>
<span><i class="sw" style="border-color:#00965a"></i> direct</span>
<span><i class="sw" style="border-color:#e28a00"></i> content</span>
<span><i class="sw" style="border-color:#beb400"></i> estimate</span>
<span><i class="sw" style="border-color:#787878"></i> no target / unknown</span>
<span><i class="sw" style="border-color:#dc2828"></i> unmatched</span>
<span><i class="sw" style="border-color:#be3737"></i> rejected anchor</span>
<span><i class="sw" style="border-color:#d21e96"></i> DOM issue marker</span>
<span>containers: thick outline · leaves: thin outline · ×: no bbox</span>
</p>
<table><thead><tr><th>page</th><th>nodes</th><th>targets</th><th>no bbox</th>
<th>sources</th><th>unmatched</th><th>partial</th><th>overlap</th>
<th>skips / rejected anchor reasons</th><th>soft anchors</th><th>DOM issues</th></tr></thead>
<tbody>{stat_rows}</tbody></table>
{"".join(sections)}
"""
    path = out / "index.html"
    path.write_text(html)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Run anchorUICoder.audit first")
    root = parser.parse_args().run.resolve()
    status = json.loads((root / "audit/status.json").read_text())
    pages = [PagePaths(root, key).audit for key in status["pages"]]
    out = root / "audit/overlays"
    paths = []
    for page in pages:
        path, counts, issues, targets = render_page(page, out)
        clean, _, _, _ = render_page(page, out, labels=False)
        paths.append(clean)
        print(path, dict(counts), dict(issues), "targets", targets)
        print(clean)
    # Contact sheet uses the uncluttered version so geometry stays visible.
    thumbs = []
    for path in paths:
        im = Image.open(path)
        im.thumbnail((720, 520))
        thumbs.append(im)
    if thumbs:
        cols = 2
        rows = (len(thumbs) + cols - 1) // cols
        w = max(i.width for i in thumbs) * cols
        h = max(i.height for i in thumbs) * rows
        sheet = Image.new("RGB", (w, h), "#dfe6ed")
        for i, im in enumerate(thumbs):
            sheet.paste(im, ((i % cols) * (w // cols), (i // cols) * (h // rows)))
        sheet.save(out / "tree-overview.png")
        print(out / "tree-overview.png")
    if pages:
        print(_html_index(pages, out))


if __name__ == "__main__":
    main()
