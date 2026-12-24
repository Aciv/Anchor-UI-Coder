"""Export measured crops and verified local artwork."""

from pathlib import Path

from anchorUICoder.common.tree import walk


def _chunk_assets(plan, image, out):
    assets = []
    (out / "assets").mkdir(exist_ok=True)
    for i, b in enumerate(plan["images"]):
        path = f"assets/{i}.png"
        image.crop(b).save(out / path)
        assets.append(dict(id=f"img{i}", asset=path, bbox=b))
        if path in plan.get("spare_crops", {}):
            assets[-1]["spare"] = True
    return assets


def export_assets(plan, image, out):
    # Trusted local resources can be attached by callers. Never interpret
    # a model-supplied path as a source file or overwrite it with a screenshot.
    resources = {}
    destinations = {
        (out / f"assets/{i}.png").resolve() for i in range(len(plan["images"]))
    }
    for slot in plan["slots"]:
        for branch in slot.get("branches", []):
            for node in walk(branch):
                art = node.get("artwork", {})
                path = art.get("asset")
                if not path or art.get("origin") == "screenshot":
                    continue
                if art.get("crop") and art.get("origin") != "resource":
                    continue
                file = (out / path).resolve()
                if file in destinations:
                    raise ValueError(
                        "Independent resource conflicts with screenshot output path"
                    )
                if (
                    Path(path).is_absolute()
                    or not file.is_relative_to(out.resolve())
                    or not file.is_file()
                ):
                    node.pop("artwork")
                    continue
                resources[path] = node.get("evidence") or slot["bbox"]
    assets = _chunk_assets(plan, image, out)
    for path, rect in resources.items():
        assets.append(
            dict(id=f"img{len(assets)}", asset=path, origin="resource", bbox=rect)
        )
    return dict(width=image.width, height=image.height, root=dict(children=assets))
