"""Build a portable paired review from scored screenshots and box assignments."""

import argparse
import base64
import csv
import io
import json
from pathlib import Path

from PIL import Image


def preview(path, w, h):
    with Image.open(path) as image:
        pic = image.crop((0, 0, w, h)).convert("RGB")
    pic.thumbnail((1080, 2500))
    buf = io.BytesIO()
    pic.save(buf, "WEBP", quality=82)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--regions", type=Path, required=True)
    args = p.parse_args()
    d = args.output
    annotations = json.loads(args.regions.read_text())
    pairs = json.loads((d / "assignments.json").read_text())
    data = {}
    with (d / "pages.csv").open() as f:
        for row in csv.DictReader(f):
            key, name = row["page"], row["method"]
            page = data.setdefault(key, {})
            r = json.loads((d / "matches" / key / (name + ".json")).read_text())
            w, h = r["width"], r["height"]
            for m, source, blocks in [
                ("reference", "reference.png", r["gt"]),
                (name, name + "/render.png", r["lines"]),
            ]:
                if m in page:
                    continue
                boxes = {
                    k: [[u / annotations["width"] * w for u in box] for box in values]
                    for k, values in annotations["pages"][key][m].items()
                }
                boxes["text"] = [v[1] for v in blocks]
                page[m] = dict(
                    boxes=boxes, w=w, h=h, pic=preview(args.root / key / source, w, h)
                )
            page[name].update(pairs=pairs[key][name], scores=row)
    with (d / "summary.csv").open() as f:
        summary = list(csv.DictReader(f))
    template = Path(__file__).with_name("view.html").read_text()
    payload = json.dumps(dict(data=data, summary=summary), ensure_ascii=False).replace(
        "<", r"\u003c"
    )
    (d / "index.html").write_text(template.replace("/*DATA*/", payload))


if __name__ == "__main__":
    main()
