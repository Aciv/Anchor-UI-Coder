"""Single-line foreground measurement and browser typography trials."""

import base64
from collections import Counter
from io import BytesIO

from PIL import Image

FONT_FAMILIES = (
    "Arial",
    "Noto Sans",
    "DejaVu Sans",
    "Liberation Sans Narrow",
    "monospace",
)


def _hex(pixel):
    return "#%02x%02x%02x" % pixel


def _pixels(image):
    return (
        image.get_flattened_data()
        if hasattr(image, "get_flattened_data")
        else image.getdata()
    )


def _dominant(image):
    colors = Counter(_pixels(image))
    return colors.most_common(1)[0]


def _ink_mask(crop):
    background, _ = _dominant(crop)
    mask = Image.new("L", crop.size)
    pixels = []
    foreground = []

    def lightness(rgb):
        return (2 * rgb[0] + 7 * rgb[1] + rgb[2]) / 10

    bg_lightness = lightness(background)
    direction = 1 if bg_lightness < 135 else -1
    for pixel in _pixels(crop):
        contrast = (lightness(pixel) - bg_lightness) * direction
        pixels.append(255 if contrast >= 34 else 0)
        if contrast >= 65:
            foreground.append((contrast, pixel))
    mask.putdata(pixels)
    bounds = mask.getbbox()
    if not bounds or not 0.012 <= pixels.count(255) / len(pixels) <= 0.60:
        raise ValueError(
            "No distinct text foreground. Select only the letters and their immediate background."
        )
    left, top, right, bottom = bounds
    touched = [
        side
        for side, clips in (
            ("left", left == 0),
            ("top", top == 0),
            ("right", right == crop.width),
            ("bottom", bottom == crop.height),
        )
        if clips
    ]
    if touched:
        raise ValueError(
            f"Text ink touches the {', '.join(touched)} edge. Expand those sides beyond the letters."
        )
    line_starts = 0
    previous = False
    for y in range(top, bottom):
        occupied = any(pixels[y * crop.width + left : y * crop.width + right])
        if occupied and not previous:
            line_starts += 1
        previous = occupied
    if line_starts != 1:
        raise ValueError(
            "Single-line typography tool requires one connected band of text."
        )
    color = None
    if foreground:
        peak = max(contrast for contrast, _ in foreground)
        core = Counter(pixel for contrast, pixel in foreground if contrast >= peak - 15)
        pixel, count = core.most_common(1)[0]
        if count >= 5:
            color = _hex(pixel)
    return mask.crop(bounds), bounds, background, color


def _fit_in_browser(page, text, mask, hint=None):
    # The browser uses the same font renderer as the generated HTML.
    payload = {
        "text": text,
        "w": mask.width,
        "h": mask.height,
        "target": list(_pixels(mask)),
        "fonts": FONT_FAMILIES,
        "hint": hint or {},
    }
    results = page.evaluate(
        """({text,w,h,target,fonts,hint}) => {
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(256, Math.min(2800, Math.ceil(w * 2.2)));
      canvas.height = Math.max(64,h*4);
      const ctx = canvas.getContext('2d',{willReadFrequently:true});
      const options = [];
      const search = {metric_trials:0, raster_trials:0, hint};
      const weights = [...new Set([400,600,700,...(hint.weights || [])])];
      const spaces = Math.max(1, [...text].length-1);
      const sizeStep = value => Math.round(value*2)/2;
      const distortion = (width,height) => Math.abs(width-w)/w+Math.abs(height-h)/h;
      function metricsFor(family,size,weight,spacing) {
        search.metric_trials++;
        ctx.font = weight+' '+size+'px '+(family.includes(' ')?'"'+family+'"':family);
        ctx.letterSpacing = spacing+'px';
        return ctx.measureText(text);
      }
      function draw(family, size, weight, spacing) {
        ctx.clearRect(0,0,canvas.width,canvas.height);
        const metrics = metricsFor(family,size,weight,spacing);
        const x = Math.ceil(metrics.actualBoundingBoxLeft)+4;
        const y = Math.ceil(metrics.actualBoundingBoxAscent)+4;
        const width = Math.ceil(metrics.actualBoundingBoxRight+x)+4;
        const height = Math.ceil(metrics.actualBoundingBoxDescent+y)+4;
        if (width>canvas.width || height>canvas.height) return null;
        ctx.fillText(text,x,y);
        const a = ctx.getImageData(0,0,width,height).data;
        let l=width,t=height,r=0,b=0;
        for(let y=0;y<height;y++)for(let x=0;x<width;x++)if(a[(y*width+x)*4+3]>=100){
          l=Math.min(l,x); t=Math.min(t,y); r=Math.max(r,x+1); b=Math.max(b,y+1);
        }
        return r>l && b>t ? {a,width,l,t,w:r-l,h:b-t} : null;
      }
      for(const family of fonts) for(const weight of weights) {
        const seed = metricsFor(family,32,weight,0);
        const seedHeight = seed.actualBoundingBoxAscent+seed.actualBoundingBoxDescent;
        if (!seedHeight) continue;
        const guess = h*32/seedHeight;
        const sizes = new Set([-2,-1,0,1,2].map(delta=>sizeStep(guess+delta)));
        if (hint.size_px) {
          const [lo,hi]=hint.size_px;
          sizes.add(sizeStep(Math.max(lo,Math.min(hi,guess))));
          sizes.add(sizeStep((lo+hi)/2));
        }
        const shortlisted = [];
        for (const size of sizes) {
          if (size<4 || size>128) continue;
          const m=metricsFor(family,size,weight,0);
          const baseWidth=m.actualBoundingBoxLeft+m.actualBoundingBoxRight;
          const fitted=Math.round(Math.max(-1,Math.min(1.5,(w-baseWidth)/spaces))*10)/10;
          for (const spacing of new Set([0,fitted])) {
            const trial = metricsFor(family,size,weight,spacing);
            const width=trial.actualBoundingBoxLeft+trial.actualBoundingBoxRight;
            const height=trial.actualBoundingBoxAscent+trial.actualBoundingBoxDescent;
            const bias = (
              (hint.families && !hint.families.includes(family) ? .008:0) +
              (hint.weights && !hint.weights.includes(weight) ? .008:0) +
              (hint.size_px && (size<hint.size_px[0] || size>hint.size_px[1]) ? .012:0)
            );
            shortlisted.push({size,spacing,bias,geometry:distortion(width,height)});
          }
        }
        shortlisted.sort((a,b)=>a.geometry+a.bias-b.geometry-b.bias);
        for (const {size,spacing,bias} of shortlisted.slice(0,3)) {
          search.raster_trials++;
          const d = draw(family,size,weight,spacing);
          if(!d || Math.abs(d.w-w)>w*.35 || Math.abs(d.h-h)>h*.35) continue;
          let different=0,ink=0;
          for(let y=0;y<h;y++)for(let x=0;x<w;x++){
            const a = target[y*w+x]>0;
            const b = d.a[((d.t+Math.floor(y*d.h/h))*d.width+d.l+Math.floor(x*d.w/w))*4+3]>=100;
            different += a!==b; ink += a||b;
          }
          const score=distortion(d.w,d.h)+.45*different/Math.max(1,ink);
          options.push({score,rank:score+bias,ink_size:[d.w,d.h],
                        style:{font_family:family,font_size:size,font_weight:weight,letter_spacing:spacing}});
        }
      }
      options.sort((a,b)=>a.rank-b.rank);
      const seen = new Set();
      return options.filter(x=>!(seen.has(x.style.font_family)) && seen.add(x.style.font_family)).slice(0,3).map(r=>{
        const s=r.style;
        const d=draw(s.font_family,s.font_size,s.font_weight,s.letter_spacing);
        const crop=document.createElement('canvas');
        crop.width=d.w+8; crop.height=d.h+8;
        const c=crop.getContext('2d');
        c.fillStyle='#fff'; c.fillRect(0,0,crop.width,crop.height);
        c.drawImage(canvas,d.l,d.t,d.w,d.h,4,4,d.w,d.h);
        return {...r,search,score:Number(r.score.toFixed(4)),preview:crop.toDataURL('image/png').split(',')[1]};
      });
    }""",
        payload,
    )
    for item in results:
        item["preview"] = Image.open(
            BytesIO(base64.b64decode(item["preview"]))
        ).convert("RGB")
    return results


def surface_hint(node, rects, image):
    """Sample exposed surface, excluding child pixels. Abstain on mixed backgrounds."""
    if (
        node.get("layer", {}).get("crop")
        or node.get("artwork")
        or node["kind"] == "image"
    ):
        return
    if not node["children"] and node.get("visual") != "vector":
        return
    # A union of child boxes does not measure its parent's background.
    frame = node.get("bbox") if node.get("frame_source") == "detector" else None
    if not frame and len(rects) == 1 and not node.get("supplemental"):
        frame = rects[0]
    if not frame:
        return
    x, y, r, b = frame
    if min(r - x, b - y) < 12:
        return
    excluded = [c["evidence"] for c in node["children"] if c.get("evidence")]
    if any(l < x or t < y or u > r or v > b for l, t, u, v in excluded):
        return
    samples = []
    for j in range(10):
        for i in range(10):
            a = x + (2 * i + 1) * (r - x) // 20
            h = y + (2 * j + 1) * (b - y) // 20
            if any(l <= a < u and t <= h < v for l, t, u, v in excluded):
                continue
            samples.append(image.getpixel((a, h)))
    if len(samples) >= 20:
        color, count = Counter(samples).most_common(1)[0]
        if count >= 0.9 * len(samples) and isinstance(color, tuple):
            node["fill"] = _hex(color[:3])


def source_properties(node, rects, image):
    """Measure only compatible properties. Sampling must not change the anchor."""
    kind = node.get("kind", "unknown")
    if node["children"] or kind not in {"text", "control"}:
        return
    from anchorUICoder.common.geometry import union

    if not rects:
        node["sample"] = "no verified anchor"
        return
    rect = union(rects)
    _single_line(node, rects, image)
    if "ink" not in node and node["sample"] != "multiple foreground colors":
        _sample_line(node, rect, image)
    if (
        kind == "control"
        and node.get("ink_bbox")
        and node.get("fill")
        and not node.get("label_bbox")
    ):
        l, _, r, _ = node["ink_bbox"]
        gaps = [l - rect[0], rect[2] - r]
        if min(gaps) >= 4 and rect[3] - rect[1] >= node["ink"][1] + 5:
            node["inset_x"] = gaps


def _single_line(node, rects, image):
    from anchorUICoder.common.geometry import union

    kind = node["kind"]
    x, y, r, b = union(rects)
    if len(rects) > 1:
        common = min(q[3] for q in rects) - max(q[1] for q in rects)
        if common < 0.5 * min(q[3] - q[1] for q in rects):
            node["sample"] = "anchors span different lines"
            return
    w, h = r - x, b - y
    if min(w, h) < 7 or h > 96:
        node["sample"] = "outside single-line size range"
        return
    if kind == "control":
        # Inspect inside the border; the object may contain no text at all.
        inset = min(4, max(1, round(h * 0.1)), (w - 2) // 2)
        center = image.crop((x + inset, y + inset, r - inset, b - inset))
        background, count = _dominant(center)
        if count >= 0.55 * center.width * center.height:
            node["fill"] = _hex(background)
        margins = (0, -inset, 2, 4)
    else:
        margins = (0, 2, 4)
    for margin in margins:
        bounds = [
            max(0, x - margin),
            max(0, y - margin),
            min(image.width, r + margin),
            min(image.height, b + margin),
        ]
        try:
            crop = image.crop(bounds)
            ink, local, bg, color = _ink_mask(crop)
        except ValueError as error:
            node["sample"] = str(error).split(".")[0]
            continue
        if (
            not color
            or ink.height < 5
            or ink.width < 3
            or (kind == "control" and ink.height > 0.85 * h)
        ):
            node["sample"] = "unreliable foreground"
            continue
        # Antialiased letters blend a single foreground with the background.
        # A second strong colour (e.g. a logo) invalidates this estimate.
        rgb = bytes.fromhex(color[1:])
        axis = max(range(3), key=lambda i: abs(rgb[i] - bg[i]))
        scale = rgb[axis] - bg[axis]
        ink_pixels = ink.histogram()[255]
        outliers = 0
        for pixel, count in Counter(_pixels(crop)).items():
            alpha = max(0, min(1, (pixel[axis] - bg[axis]) / scale))
            if count >= max(5, 0.03 * ink_pixels) and any(
                abs(pixel[i] - bg[i] - alpha * (rgb[i] - bg[i])) > 90 for i in range(3)
            ):
                outliers += count
        if outliers > max(6, 0.12 * ink_pixels):
            node["sample"] = "multiple foreground colors"
            continue
        left, top, right, bottom = local
        node.update(
            ink=[color, ink.height],
            sample="measured",
            sample_bbox=bounds,
            ink_bbox=[
                bounds[0] + left,
                bounds[1] + top,
                bounds[0] + right,
                bounds[1] + bottom,
            ],
        )
        break


def _runs(active):
    import numpy as np

    changes = np.flatnonzero(np.diff(active.astype(int), prepend=0, append=0)).tolist()
    return list(zip(changes[::2], changes[1::2]))


def _sample_line(node, rect, image):
    """Measure one band of text, excluding rules, controls' edges and adjacent icons."""
    import numpy as np

    x, y, r, b = rect
    w, h = r - x, b - y
    if w < 14 or h < 8 or h > 240 or w * h > 250000:
        return
    bg, _ = _dominant(image.crop((x + 2, y + 2, r - 2, b - 2)))
    pixels = np.asarray(image.crop(rect), dtype=np.int16)
    distance = np.abs(pixels - bg).mean(axis=2)
    mask = distance >= 36
    # Drop vertical borders and horizontal rules, including link underlines.
    edge = max(3, round(w * 0.03))
    border = mask.mean(axis=0) > 0.8
    border[edge:-edge] = False
    mask[:, border] = False
    if (
        node["kind"] == "control"
        and mask[:3].mean(axis=1).max() > 0.88
        and mask[-3:].mean(axis=1).max() > 0.88
        and w > 2 * h
    ):
        # Rounded borders link the upper and lower horizontal strokes.
        side = min(w // 5, h // 3)
        mask[:, :side] = False
        mask[:, -side:] = False
    mask[mask.mean(axis=1) > 0.88] = False
    spans = [(a, z) for a, z in _runs(mask.any(axis=1)) if 5 <= z - a <= 72]
    for a, z in spans:
        if (
            node["kind"] == "control"
            and z - a > h * 0.85
            and not node.get("label_bbox")
        ):
            continue
        line = mask[a:z]
        clusters = []
        for l, u in _runs(line.any(axis=0)):
            if clusters and l - clusters[-1][1] < max(6, (z - a) * 0.8):
                clusters[-1][1] = u
            else:
                clusters.append([l, u])
        clusters = [(l, u) for l, u in clusters if u - l >= max(10, (z - a) * 1.45)]
        if not clusters:
            continue
        l, u = max(clusters, key=lambda v: v[1] - v[0])
        band = line[:, l:u]
        rows = _runs(band.any(axis=1))
        start, end = max(rows, key=lambda v: v[1] - v[0])
        a, z = a + start, a + end
        band = band[start:end]
        if len(band) < 5:
            continue
        if max(band[:2].mean(axis=1).max(), band[-2:].mean(axis=1).max()) > 0.78:
            continue
        if (
            node["kind"] == "control"
            and len(band) > 0.75 * h
            and band.mean(axis=1).max() > 0.68
        ):
            continue
        # Text produces several strokes; reject solid fills, toggles and borders.
        if (
            not 0.06 <= band.mean() <= 0.60
            or (np.diff(band, axis=1)).sum(axis=1).max() < 5
        ):
            continue

        yy, xx = np.nonzero(band)
        values = pixels[a + yy, l + xx]
        contrast = distance[a + yy, l + xx]
        core = values[contrast >= np.percentile(contrast, 90)]
        color, count = Counter(map(tuple, core.tolist())).most_common(1)[0]
        if count < 3 or count < 0.1 * len(core):
            continue
        if (np.abs(core - color).max(axis=1) > 90).mean() > 0.15:
            continue
        bounds = [x + l, y + a, x + u, y + z]
        node.update(
            ink=[_hex(color), z - a],
            ink_bbox=bounds,
            sample_bbox=rect,
            sample="measured",
            sample_method="line",
        )
        if (
            node["kind"] == "text"
            and len(spans) >= 3
            and min(j - i for i, j in spans) >= 0.6 * max(j - i for i, j in spans)
        ):
            diffs = np.diff([(i + j) / 2 for i, j in spans])
            pitch = float(np.median(diffs))
            if z - a < pitch < 2.5 * (z - a) and max(abs(diffs - pitch)) <= 2:
                node["line_height"] = round(pitch)
        return


def fit_labels(root, image, out):
    """Use existing Chromium trials only for short labels. Retain a size hint on close raster matches."""
    import numpy as np

    from anchorUICoder.common.tree import walk
    from anchorUICoder.evaluation.browser import browser_renderer

    candidates = []
    for parent in walk(root):
        # Avoid a browser search for every instance of the same component.
        for node in (
            parent["children"][:2] if parent.get("repeat_style") else parent["children"]
        ):
            if not node.get("ink_bbox") or node.get("line_height"):
                continue
            text = node.get("text", node["name"]).strip()
            x, y, r, b = node["ink_bbox"]
            if 3 <= len(text) <= 45 and r - x <= 400:
                candidates.append((node, text))
    if not candidates:
        return
    structure = {"width": image.width, "height": image.height, "root": {"children": []}}
    with browser_renderer(out, structure) as snapshot:
        for node, text in candidates:
            pixels = np.asarray(image.crop(node["ink_bbox"]), dtype=float)
            color = list(bytes.fromhex(node["ink"][0][1:]))
            background = image.crop(node["sample_bbox"]).resize((1, 1)).getpixel((0, 0))
            mask = np.abs(pixels - color).mean(axis=2) < np.abs(
                pixels - background
            ).mean(axis=2)
            options = _fit_in_browser(
                snapshot.page, text, Image.fromarray(mask.astype("uint8") * 255)
            )
            if not options:
                continue
            best = options[0]
            node["font_error"] = best["score"]
            if best["score"] < 0.20:
                node["font_px"] = best["style"]["font_size"]
