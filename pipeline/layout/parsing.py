"""Parse and recover the two structured model responses."""

import json
import re

from anchorUICoder.llm.messages import (
    _json_response,
    _unwrap,
)

from . import leaf_prompts

FIELDS = ("id", "name", "kind", "layout", "ids", "children")
LAYOUTS = {"row", "column", "grid", "flow", "overlay", "leaf"}
B_ID = re.compile(r"b[0-9]+")


def _validate_plan(data):
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("regions"), list)
        or not data["regions"]
    ):
        raise ValueError("Return an object with a nonempty regions list")
    seen = set()

    def validate(row, depth):
        if isinstance(row, dict):
            row = leaf_prompts.fields(row)
        if depth > 32 or not isinstance(row, list) or len(row) != 6:
            raise ValueError("Use nested node objects with id and name")
        uid, name, kind, layout, ids, kids = row
        if (
            not isinstance(uid, str)
            or not re.fullmatch(r"n[\w.-]+", uid)
            or uid in seen
        ):
            raise ValueError("Use a unique n-prefixed ID for each node")
        seen.add(uid)
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(kind, str)
            or not isinstance(layout, str)
            or layout not in LAYOUTS
        ):
            raise ValueError(f"{uid}: provide a text name and omit uncertain layout")
        if (
            not isinstance(ids, list)
            or not all(isinstance(i, str) and re.fullmatch("b[0-9]+", i) for i in ids)
            or not isinstance(kids, list)
        ):
            raise ValueError(
                f"{uid}: use a list of b IDs or [] and a list of child nodes"
            )
        for child in kids:
            validate(child, depth + 1)

    for row in data["regions"]:
        validate(row, 0)
    return data


def _plan_node_dict(row):
    """Convert a standard or recoverable malformed plan node to a field map."""
    if isinstance(row, dict):
        if all(k in row for k in FIELDS) and isinstance(row["ids"], list):
            return {k: row[k] for k in FIELDS}
        return None
    if not isinstance(row, list) or len(row) < 5:
        return None
    if not all(isinstance(x, str) for x in row[:4]) or not isinstance(row[4], list):
        return None
    if len(row) == 6 and isinstance(row[5], list):
        return dict(zip(FIELDS, row))
    if len(row) == 5:
        rest = list(row[4])
        ids = []
        while rest and isinstance(rest[0], str) and B_ID.fullmatch(rest[0]):
            ids.append(rest.pop(0))
        if all(isinstance(x, (list, dict)) for x in rest):
            return dict(
                id=row[0],
                name=row[1],
                kind=row[2],
                layout=row[3],
                ids=ids,
                children=rest,
            )
    if len(row) > 5:
        ids = list(row[4])
        children = list(row[5:])
        if all(isinstance(x, str) and B_ID.fullmatch(x) for x in ids) and all(
            isinstance(x, (list, dict)) for x in children
        ):
            return dict(
                id=row[0],
                name=row[1],
                kind=row[2],
                layout=row[3],
                ids=ids,
                children=children,
            )
    return None


def _normalize_plan_node(row):
    obj = _plan_node_dict(row)
    if obj is None or not isinstance(obj["children"], list):
        return None
    children = []
    for child in obj["children"]:
        normalized = _normalize_plan_node(child)
        if normalized is None:
            return None
        children.append(normalized)
    return dict(
        id=obj["id"],
        name=obj["name"],
        kind=obj["kind"],
        layout=obj["layout"],
        ids=list(obj["ids"]),
        children=children,
    )


def _flat_reference_forest(items):
    """Rebuild a flattened node list whose children are IDs of sibling rows."""
    if not items or not all(isinstance(x, (list, dict)) for x in items):
        return None
    rows = []
    for item in items:
        row = _plan_node_dict(item)
        if row is None or not isinstance(row["children"], list):
            return None
        rows.append(row)
    child_elems = [x for row in rows for x in row["children"]]
    if not child_elems or not all(isinstance(x, str) for x in child_elems):
        return None
    by_id = {}
    for row in rows:
        uid = row["id"]
        if not isinstance(uid, str):
            return None
        if uid in by_id:
            raise ValueError("Use a unique n-prefixed ID for each node")
        by_id[uid] = row
    referenced = set()
    for row in rows:
        for child_id in row["children"]:
            if child_id not in by_id:
                raise ValueError(f"Unknown child reference {child_id!r}")
            if child_id in referenced:
                raise ValueError(f"Repeated child reference {child_id!r}")
            referenced.add(child_id)
    roots = [row for row in rows if row["id"] not in referenced]
    if not roots:
        raise ValueError("Node reference graph has no root")

    # With at most one parent per node, cycles cannot be reached from roots.
    visited = set()

    def build(uid, depth):
        if depth > 32:
            raise ValueError("Node reference depth exceeds 32")
        visited.add(uid)
        row = by_id[uid]
        return dict(
            id=row["id"],
            name=row["name"],
            kind=row["kind"],
            layout=row["layout"],
            ids=list(row["ids"]),
            children=[build(child_id, depth + 1) for child_id in row["children"]],
        )

    forest = [build(row["id"], 0) for row in roots]
    if len(visited) != len(by_id):
        raise ValueError("Node reference cycle outside the rooted forest")
    return forest


def _recover_plan(data):
    """Deterministically recover tested malformed shapes without changing meaning."""
    if not isinstance(data, dict) or not isinstance(data.get("regions"), list):
        return None
    regions = data["regions"]
    if not regions:
        return None
    fresh = _flat_reference_forest(regions)
    if fresh is not None:
        return {**data, "regions": fresh}
    if (
        all(isinstance(x, str) for x in regions[:4])
        and len(regions) % 5 == 0
        and all(
            all(isinstance(x, str) for x in regions[i : i + 4])
            and isinstance(regions[i + 4], list)
            for i in range(0, len(regions), 5)
        )
    ):
        chunks = [regions[i : i + 5] for i in range(0, len(regions), 5)]
        nodes = [_normalize_plan_node(chunk) for chunk in chunks]
        if all(node is not None for node in nodes):
            return {**data, "regions": nodes}
    nodes = [_normalize_plan_node(row) for row in regions]
    if all(node is not None for node in nodes):
        return {**data, "regions": nodes}
    return None


def parse_plan(text):
    """Accept named fields or tuples. Only semantic fields reach the renderer."""
    data = _review_json(text)
    if isinstance(data, dict) and isinstance(data.get("regions"), list):
        # Normalize only optional evidence. Never guess an identity or delete a subtree.
        pending = list(data["regions"])
        while pending:
            row = pending.pop()
            if not isinstance(row, dict) or "kind" in row:
                continue
            if row.get("visual") not in ("image", "text", "vector"):
                row.pop("visual", None)
            if not isinstance(row.get("layout"), str) or row["layout"] not in LAYOUTS:
                row.pop("layout", None)
            if "anchors" in row:
                ids = row["anchors"]
                if not isinstance(ids, list):
                    ids = [ids]
                row["anchors"] = [
                    i for i in ids if isinstance(i, str) and B_ID.fullmatch(i)
                ]
            if row.get("children") is None:
                row.pop("children", None)
            if isinstance(row.get("children"), list):
                pending.extend(row["children"])
    try:
        return _validate_plan(data)
    except ValueError:
        recovered = _recover_plan(data)
        if recovered is None:
            raise
        return _validate_plan(recovered)


def _strip_trailing_commas(text):
    """Remove commas immediately before } or ] outside JSON strings."""
    out = []
    in_string = False
    escaped = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _review_json(text):
    try:
        return _json_response(text)
    except ValueError as first:
        try:
            base = _unwrap(text, "json")
        except Exception:
            base = text.strip()
        cleaned = _strip_trailing_commas(base)
        if cleaned == base:
            raise first
        try:
            value = json.loads(cleaned)
        except ValueError:
            raise first
        if not isinstance(value, dict):
            raise first
        return value


def _normalize_rect_spec(spec, key):
    """Unambiguous shorthand: string bN is a detector ref, four ints are xyxy."""
    if isinstance(spec, str) and re.fullmatch(r"b[0-9]+", spec):
        return {"ref": spec}
    if isinstance(spec, list) and len(spec) == 4 and all(type(v) is int for v in spec):
        return {key: list(spec)}
    if isinstance(spec, list):
        return [_normalize_rect_spec(item, key) for item in spec]
    return spec


def parse_review(text, *, recovery=None):
    obj = _review_json(text)
    if not isinstance(obj, dict) or not any(
        isinstance(obj.get(k), dict)
        for k in ("replace", "predict", "regions", "assets", "conflicts")
    ):
        raise ValueError("Expected review maps")
    obj.pop("review_issues", None)
    for key in ("replace", "predict"):
        if not isinstance(obj.get(key), dict):
            obj[key] = {}
    if isinstance(obj.get("conflicts"), dict):
        for uid, entry in list(obj["conflicts"].items()):
            if isinstance(entry, str) and entry.strip().lower() in ("keep", "detach"):
                obj["conflicts"][uid] = {"decision": entry.strip().lower()}
    for field, key in (("regions", "bbox"), ("assets", "crop")):
        values = obj.get(field)
        if isinstance(values, dict):
            for uid, spec in list(values.items()):
                values[uid] = _normalize_rect_spec(spec, key)
    if recovery is not None:
        # A malformed leaf decision should not discard independent visual choices.
        for field in ("regions", "assets"):
            if isinstance(obj.get(field), dict):
                recovery[field] = obj[field]
    for uid, value in obj["replace"].items():
        if isinstance(value, str) and re.fullmatch(r"b[0-9]+", value):
            obj["replace"][uid] = [value]
    conflicts = obj.get("conflicts")
    if isinstance(conflicts, dict):
        for uid, entry in conflicts.items():
            if uid not in obj["replace"] or not isinstance(entry, dict):
                continue
            decision = entry.get("decision")
            ids = entry.get("ids")
            if decision == "replace" and ids == obj["replace"][uid]:
                del obj["replace"][uid]
            elif decision == "detach" and obj["replace"][uid] == []:
                del obj["replace"][uid]
    return obj
