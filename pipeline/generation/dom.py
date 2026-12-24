from anchorUICoder.common.tree import walk

"""Static HTML validation and safe asset references."""

import re
from html import escape
from html.parser import HTMLParser


class PageParser(HTMLParser):
    VOID = set(
        "area base br col embed hr img input link meta param source track wbr".split()
    )
    HIDDEN_CONTENT = {"script", "iframe", "object", "embed", "base"}

    def __init__(self):
        super().__init__()
        self.nodes = {}
        self.stack = []
        self.tags = set()
        self.asset_paths = {}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in self.HIDDEN_CONTENT or any(key.startswith("on") for key in values):
            raise ValueError("HTML must be a static document")
        self.tags.add(tag)
        key = values.get("data-node-id")
        if key is not None:
            if key in self.nodes:
                raise ValueError(f"Duplicate data-node-id in HTML: {key}")
            self.nodes[key] = next(
                (node for _, node in reversed(self.stack) if node), None
            )
            if tag == "img":
                self.asset_paths[key] = values.get("src")
        if tag not in self.VOID:
            self.stack.append((tag, key))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                return


_CSP = (
    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
    "style-src 'unsafe-inline'; img-src 'self' file: data:; form-action 'none'; base-uri 'none'\">"
)


class _DraftParser(PageParser):
    def __init__(self, assets):
        super().__init__()
        self.assets = assets
        self.images = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in {"link", "frame", "frameset", "source", "video", "audio"} or (
            tag == "meta" and "http-equiv" in values
        ):
            raise ValueError(f"Unsupported draft element: {tag}")
        if any(
            key in values
            for key in ("srcset", "ping", "poster", "formaction", "action")
        ):
            raise ValueError("Use static controls and declared image assets")
        if "src" in values:
            src = values["src"]
            if tag != "img" or src not in self.assets:
                raise ValueError(f"Unexpected draft asset path: {src}")
            self.images.add(src)
        for key in ("href", "xlink:href"):
            if key in values and not (values[key] or "").startswith("#"):
                raise ValueError("Draft links must point to an in-page fragment")
        super().handle_starttag(tag, attrs)


def declared_crop_paths(structure):
    return [node["asset"] for node in walk(structure["root"]) if node.get("asset")]


def normalize_draft_bindings(html, structure, *, static_form_fragments=False):
    """Retain visual links and restore crop paths for exact source-node matches."""
    line_starts = [0, *(match.end() for match in re.finditer("\n", html))]
    by_node = {
        node["id"]: node["asset"]
        for node in walk(structure["root"])
        if node.get("asset")
    }
    declared = set(by_node.values())
    changes = []

    class Bindings(HTMLParser):
        def handle_starttag(self, tag, attrs):
            self.rebind(tag, attrs, ">")

        def handle_startendtag(self, tag, attrs):
            self.rebind(tag, attrs, " />")

        def rebind(self, tag, attrs, ending):
            values = dict(attrs)
            if static_form_fragments and tag == "form" and values.get("action") == "#":
                fields = [
                    (name, value)
                    for name, value in attrs
                    if name not in ("action", "method")
                ]
            elif (
                tag == "a"
                and "href" in values
                and not (values["href"] or "").startswith("#")
            ):
                fields = [(name, value) for name, value in attrs if name != "href"] + [
                    ("href", "#")
                ]
            elif tag == "img" and values.get("data-node-id") in by_node:
                to = by_node[values["data-node-id"]]
                if values.get("src") == to:
                    return
                fields = [(name, value) for name, value in attrs if name != "src"] + [
                    ("src", to)
                ]
            elif (
                tag == "img"
                and values.get("src") not in declared
                and re.fullmatch(r"assets/[A-Za-z0-9_-]+\.png", values.get("src") or "")
                and sum(name == "src" for name, _ in attrs) == 1
            ):
                # Keep the CSS box, but never request an invented local file.
                fields = [
                    (name, value) for name, value in attrs
                    if name not in ("src", "alt", "data-missing-asset")
                ]
                fields.extend([("alt", ""), ("data-missing-asset", values["src"])])
                if values.get("alt") and "aria-label" not in values:
                    fields.append(("aria-label", values["alt"]))
            else:
                return
            attributes = "".join(
                f' {name}="{escape(value, quote=True)}"'
                if value is not None
                else f" {name}"
                for name, value in fields
            )
            line, column = self.getpos()
            start = line_starts[line - 1] + column
            changes.append(
                (
                    start,
                    start + len(self.get_starttag_text()),
                    f"<{tag}{attributes}{ending}",
                )
            )

    parser = Bindings()
    parser.feed(html)
    parser.close()
    for start, end, replacement in reversed(changes):
        html = html[:start] + replacement + html[end:]
    return html


def static_draft(html, structure, *, require_all_assets=True):
    parser = _DraftParser(set(declared_crop_paths(structure)))
    parser.feed(html)
    parser.close()
    if not {"html", "head", "body"} <= parser.tags:
        raise ValueError("Expected a complete HTML document")
    if require_all_assets and parser.assets != parser.images:
        raise ValueError("Use all declared image crops in the draft")
    head = re.search(r"<head\s*>", html, re.I)
    if head is None:
        raise ValueError("Expected a plain head element")
    return html[: head.end()] + _CSP + html[head.end() :]
