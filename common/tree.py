"""Shared read-only traversal and grouping by visual row."""


def walk(node):
    yield node
    for child in node.get("children", ()):
        yield from walk(child)


def lines(rects):
    rows = []
    for b in rects:
        if not b:
            return []
        if not rows or min(b[3], rows[-1][0][3]) - max(b[1], rows[-1][0][1]) < 0.5 * (
            b[3] - b[1]
        ):
            rows.append([])
        rows[-1].append(b)
    return [len(r) for r in rows]
