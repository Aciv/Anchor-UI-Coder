"""Label the exported image files for the single HTML generation request."""

from PIL import Image, ImageDraw, ImageFont

from anchorUICoder.llm.messages import _image_part, _text_part


def sheets(out, structure, *, sheets_dir=None):
    """Show the exact exported pixels, labelled with the path used in HTML."""
    assets = structure["root"]["children"]
    if not assets:
        return []
    parts = [
        _text_part(
            "Asset index. Labels are exact local filenames. Each tile previews one file, not its display size. Do not draw labels or tile backgrounds."
        )
    ]
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    for start in range(0, len(assets), 24):
        batch = assets[start : start + 24]
        sheet = Image.new("RGB", (1200, ((len(batch) + 3) // 4) * 192), "#e5e7eb")
        draw = ImageDraw.Draw(sheet)
        for i, item in enumerate(batch):
            x, y = i % 4 * 300, i // 4 * 192
            path = item["asset"]
            draw.text((x + 6, y + 4), path, fill="#142333", font=font)
            try:
                with Image.open(out / path) as src:
                    tile = src.convert("RGBA")
                    tile.thumbnail((290, 158), Image.Resampling.LANCZOS)
                    sheet.paste(
                        tile,
                        (
                            x + (300 - tile.width) // 2,
                            y + 27 + (158 - tile.height) // 2,
                        ),
                        tile,
                    )
            except OSError:
                draw.text(
                    (x + 6, y + 64), "preview unavailable", fill="#5c6470", font=font
                )
        sheet.save((sheets_dir or out) / f"asset-sheet-{start // 24 + 1}.png")
        parts.append(_image_part(sheet, 1200, 1200))
    return parts
