"""Normalize semantic groups and settle competing anchor claims."""

from anchorUICoder.common.geometry import _intersection as _overlap
from anchorUICoder.common.tree import walk

from . import leaf_prompts
from .leaf_prompts import is_group_node

GUIDE = """Supplemental matching policy for this audit:
The primary forest and its crop sheets are followed by a separate lower-confidence bank. For leaf binding, use the bank only to fill an uncovered leaf. An uncovered leaf has [] or its current crops clearly do not identify that content (wrong line, only an adjacent icon, incomplete fragment or shared ID). Check the actual text, surrounding lines and parent role. Keep every correct primary match unchanged, including all correctly aligned repeated rows. Never bulk-shift a list. Do not append alternatives to a valid match.
For each uncovered leaf look for a primary match first, then compare supplemental crops. Choose the single tightest complete match, prefer text-only bounds over a wide row for a text label. Avoid partial words, unrelated content, mixed rows and duplicate extents. A low score is not a reason to reject a clear match. Never assign a supplementary crop just to use it. If no evidence fits, use [] and predict. Use the response schema below.
"""


def normalize(data):
    """Keep a labelled leaf with its own children as a group of the label and those children."""
    unpack = leaf_prompts.fields

    def ids(rows):
        for row in rows:
            uid, *_, kids = unpack(row)
            yield uid
            yield from ids(kids)

    taken = set(ids(data["regions"]))

    def visit(row):
        uid, name, kind, layout, refs, kids = unpack(row)
        children = [visit(c) for c in kids]
        if children and layout == "leaf" and kind in ("heading", "text"):
            group = uid + ".group"
            while group in taken:
                group += ".group"
            taken.add(group)
            return [
                group,
                "Content group",
                "container",
                "column",
                [],
                [[uid, name, kind, layout, refs, []], *children],
            ]
        return [uid, name, kind, layout, refs, children]

    return dict(data, regions=[visit(r) for r in data["regions"]])


def settle_claims(tree, boxes):
    """Resolve residual shared leaves only when one group provides independent support."""
    from collections import defaultdict

    from anchorUICoder.common.geometry import union

    owners = defaultdict(list)
    for parent in walk(tree["root"]):
        for index, child in enumerate(parent["children"]):
            if not is_group_node(
                child["kind"], child.get("children", []), child.get("anchors", [])
            ):
                for key in child["anchors"]:
                    owners[key].append((parent, index, child))

    def support(rect, parent, index):
        # An explicit local frame may exclude a claim, but cannot alone establish it.
        frames = [boxes[k] for k in parent.get("anchors", []) if k not in owners]
        if frames and not _overlap(union(frames), rect):
            return False
        group = parent["children"]
        if not 0 < index < len(group) - 1:
            return False
        neighbors = []
        for sibling in (group[index - 1], group[index + 1]):
            unique = [
                boxes[k]
                for k in sibling.get("anchors", [])
                if len(owners.get(k, ())) == 1
            ]
            if not unique:
                return False
            neighbors.append(union(unique))
        left, right = neighbors
        for axis in (0, 1):
            cross = 1 - axis
            if not (left[axis + 2] <= rect[axis] and rect[axis + 2] <= right[axis]):
                continue
            if min(b[cross + 2] for b in (*neighbors, rect)) <= max(
                b[cross] for b in (*neighbors, rect)
            ):
                continue
            # Require the same local pitch, e.g. an unambiguous hole in a list.
            step = right[axis] - left[axis]
            if abs(2 * rect[axis] - left[axis] - right[axis]) <= 0.20 * step:
                return True
        return False

    decisions = []
    for k, claims in owners.items():
        if len(claims) < 2:
            continue
        matches = [c for p, i, c in claims if support(boxes[k], p, i)]
        winner = matches[0] if len(matches) == 1 else None
        decisions.append(
            dict(
                box="b" + k,
                claimants=[n["node_id"] for _, _, n in claims],
                owner=winner["node_id"] if winner else None,
            )
        )
        if winner:
            for _, _, n in claims:
                if n is not winner:
                    n["anchors"].remove(k)
    tree["shared_claims"] = decisions
