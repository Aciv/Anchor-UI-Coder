"""One optional local report for a completed generation batch."""

from html import escape

from anchorUICoder.common.files import _save_json
from anchorUICoder.common.paths import PagePaths, link


def publish(root, reports, errors):
    out = root / "audit"
    out.mkdir(exist_ok=True)
    _save_json(out / "status.json", {"pages": reports, "errors": errors})
    sections = []
    for key, report in reports.items():
        p = PagePaths(root, key)
        files = [
            ("检测", p.detection),
            ("布局树", p.audit / "tree.html"),
            ("语义树", p.semantic),
            ("复核", p.reviewed),
            ("源属性", p.plan),
            ("生成输入", p.flow),
            ("请求", p.context),
            ("测量", p.audit / "measurements.json"),
        ]
        pictures = [p.reference]
        if report["state"] == "generated":
            files.extend(
                [
                    ("网页", p.html),
                    ("内容", p.audit / "content.html"),
                    ("一致性", p.audit / "consistency.html"),
                ]
            )
            pictures.append(p.audit / "compiled.png")
        links = " · ".join(
            f'<a href="{link(file, out)}">{name}</a>'
            for name, file in files
            if file.is_file()
        )
        images = "".join(
            f'<a href="{link(file, out)}"><img loading="lazy" src="{link(file, out)}"></a>'
            for file in pictures
        )
        sections.append(
            f"<section><h2>{escape(key)}</h2><p>{links}</p><div>{images}</div></section>"
        )
    failures = "".join(
        f"<p>{escape(key)} · {escape(error)}</p>" for key, error in errors.items()
    )
    (out / "index.html").write_text(
        '<!doctype html><html lang="zh"><meta charset="utf-8"><title>网页还原审计</title>'
        "<style>body{font:16px system-ui;margin:24px;background:#edf2f6}section{padding:16px;background:white;margin:18px 0}"
        "div{display:grid;grid-template-columns:1fr 1fr;gap:12px}img{width:100%}a{color:#14579d}</style>"
        "<h1>网页还原审计</h1><p>左侧为参考图，右侧为浏览器渲染结果。仅建树的页面只显示参考图。</p>"
        + failures
        + "".join(sections)
        + "</html>",
        encoding="utf-8",
    )
