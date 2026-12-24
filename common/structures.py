"""Data shared by forest construction, semantic planning and grounding."""

from dataclasses import dataclass
from typing import Literal, TypedDict

# Original screenshot pixels [left, top, right, bottom]. Internal IDs omit "b".
BBox = list[int]
BoxIndex = dict[str, BBox]


class TextPart(TypedDict):
    type: Literal["text"]
    text: str


class ImagePart(TypedDict):
    type: Literal["image_url"]
    image_url: dict[str, str]


MessageParts = list[TextPart | ImagePart]


@dataclass(frozen=True)
class VisualForest:
    """Both model views share the same numbering and source coordinates."""

    boxes: BoxIndex  # All retained primary and supplemental detections.
    primary_ids: set[str]  # Only these IDs may be claimed on the first pass.
    parts: MessageParts  # Screenshot, primary forest text and crop sheets.
    review_parts: MessageParts  # Full view including supplemental evidence.


@dataclass(frozen=True)
class SiblingGroup:
    """Evidence from one child subtree, used only during spatial review."""

    node_id: str
    owners: dict[str, list[str]]  # Box ID -> all leaf IDs claiming that box.
    bounds: BBox  # Enclosing rectangle of the distinct claimed boxes.
