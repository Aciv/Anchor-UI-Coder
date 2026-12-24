"""Compare RGB screenshots and inspect the rendered viewport."""


def score(ref, picture):
    """Symmetric distance between high-contrast edges and coarse color error."""
    import cv2
    import numpy as np

    from .benchmark.displacement import estimate, summarize

    picture = picture.crop((0, 0, *ref.size))

    def edges(im):
        return cv2.Canny(np.array(im.convert("L")), 45, 115)

    def distance(a, b):
        if not a.any():
            return 0
        return (
            cv2.distanceTransform(255 - b, cv2.DIST_L2, 3)[a != 0].clip(max=32).mean()
        )

    def gray(im):
        # Use the same PNG grayscale decoder as the offline comparison.
        bgr = cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)
        _, png = cv2.imencode(".png", bgr, [cv2.IMWRITE_PNG_COMPRESSION, 0])
        return cv2.imdecode(png, cv2.IMREAD_GRAYSCALE)

    points, fields = estimate(gray(ref), gray(picture))
    offset = summarize(points, fields["checked"], *ref.size)
    a, b = edges(ref), edges(picture)
    size = tuple(max(1, n // 16) for n in ref.size)
    color = np.abs(
        np.array(ref.resize(size), float) - np.array(picture.resize(size), float)
    ).mean()
    return dict(
        normalized_displacement=offset["normalized_displacement"],
        offset_pct=offset["mean_pct"],
        offset_x_pct=offset["mean_abs_x_pct"],
        offset_y_pct=offset["mean_abs_y_pct"],
        offset_coverage=offset["coverage"],
        displacement=offset,
        edge_px=round(float((distance(a, b) + distance(b, a)) / 2), 3),
        color16=round(float(color), 3),
        edge_ratio=round(float((b > 0).sum() / max(1, (a > 0).sum())), 3),
    )


AUDIT = """() => {
  const root = document.documentElement;
  return {
    chars: document.body.innerText.trim().length,
    overflowX: Math.max(0, root.scrollWidth - innerWidth),
    overflowY: Math.max(0, root.scrollHeight - innerHeight),
    images: [...document.images].filter(i => i.naturalWidth).length,
    missing_assets: [...new Set([...document.images]
      .filter(i => !i.naturalWidth)
      .map(i => i.getAttribute('src') || i.dataset.missingAsset).filter(Boolean))]
  };
}"""


def evaluate(snapshot, document, image):
    pic, data = snapshot(document, visual=True, inspect=AUDIT)
    return pic, dict(data["inspection"], **score(image, pic))
