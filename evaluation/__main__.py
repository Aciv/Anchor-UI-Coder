"""Render a local static page or compare a screenshot with a reference."""

import argparse
import json
from pathlib import Path

from PIL import Image

from .browser import browser_renderer
from .metrics import evaluate, score


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path, help="Local HTML or screenshot")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    with Image.open(args.reference) as source:
        reference = source.convert("RGB")
    if args.candidate.suffix.lower() in {".html", ".htm"}:
        folder = args.candidate.resolve().parent
        document = args.candidate.read_text(encoding="utf-8")
        with browser_renderer(
            folder,
            dict(width=reference.width, height=reference.height),
            local_files=True,
        ) as snapshot:
            image, result = evaluate(snapshot, document, reference)
    else:
        with Image.open(args.candidate) as source:
            image = source.convert("RGB")
        result = score(reference, image)
    args.output.mkdir(parents=True, exist_ok=True)
    image.save(args.output / "render.png")
    result.update(reference_size=reference.size, render_size=image.size)
    text = json.dumps(result, indent=2)
    (args.output / "metrics.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
