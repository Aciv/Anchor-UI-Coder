"""Measure repeated semantic siblings without changing the layout tree."""

from statistics import median


def sequence_hints(nodes, boxes):
    result = []
    for axis in (0, 1):
        cross = 1 - axis
        i = 0
        while i + 2 < len(nodes):
            start = boxes[i]
            if not start:
                i += 1
                continue
            steps = []
            for j in range(i + 1, len(nodes)):
                box = boxes[j]
                if not box or nodes[j]["kind"] != nodes[i]["kind"]:
                    break
                step = box[axis] - boxes[j - 1][axis]
                if (
                    step < 8
                    or abs(box[cross] - start[cross]) > 8
                    or (
                        steps
                        and abs(step - median(steps)) > max(6, 0.16 * median(steps))
                    )
                ):
                    break
                steps.append(step)
            if len(steps) < 2:
                i += 1
                continue
            last = i + len(steps)
            group = boxes[i : last + 1]
            hint = {
                "range": [nodes[i]["id"], nodes[last]["id"]],
                ("pitchX" if axis == 0 else "pitchY"): round(median(steps), 1),
                "top" if axis == 0 else "left": round(median(b[cross] for b in group)),
            }
            for k, key in enumerate(("w", "h")):
                sizes = [b[k + 2] - b[k] for b in group]
                if max(sizes) - min(sizes) <= max(4, 0.08 * median(sizes)):
                    hint[key] = round(median(sizes))
            result.append(hint)
            i = last + 1
    return result
