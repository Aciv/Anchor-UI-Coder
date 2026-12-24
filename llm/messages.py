"""Build multimodal content and decode fenced text or JSON."""

import base64
import json
import re
from io import BytesIO

from PIL import Image

from ..common.structures import ImagePart, MessageParts, TextPart


def _text_part(value: str) -> TextPart:
    return {"type": "text", "text": value}


def _image_part(image, max_width, max_height) -> ImagePart:
    copy = image.copy()
    copy.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
    with BytesIO() as stream:
        copy.save(stream, format="JPEG", quality=88)
        data = base64.b64encode(stream.getvalue()).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{data}"}}


def _image_parts(image) -> MessageParts:
    width, height = image.size
    parts = [
        _text_part(
            f"Full screenshot overview. Reference source dimensions {width}×{height} pixels."
        ),
        _image_part(image, 1360, 1600),
    ]
    if height > 1600:
        step = max(1120, (height + 7) // 8)
        for y1 in range(0, height, step):
            top = max(0, y1 - 40)
            bottom = min(height, y1 + step + 40)
            parts.extend(
                [
                    _text_part(
                        f"Detail tile, original coordinates x=0..{width}, y={top}..{bottom}."
                    ),
                    _image_part(image.crop((0, top, width, bottom)), 1360, 1820),
                ]
            )
    return parts


def _json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _unwrap(value, language):
    match = re.fullmatch(
        rf"\s*\x60\x60\x60(?:{language})?[ \t]*\r?\n(.*?)\x60\x60\x60\s*",
        value,
        flags=re.DOTALL | re.IGNORECASE,
    )
    return match[1].strip() if match else value.strip()


def _json_response(text):
    value = json.loads(_unwrap(text, "json"))
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value
