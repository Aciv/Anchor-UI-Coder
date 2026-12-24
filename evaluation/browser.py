"""Chromium rendering and DOM inspection of local static documents."""

from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from shutil import which
from urllib.parse import unquote, urlsplit

from PIL import Image

from anchorUICoder.common.tree import walk


def capture_visual(page, structure):
    width, height = structure["width"], structure["height"]
    cap = round(height * 1.30)
    result = page.evaluate(
        """() => ({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight})"""
    )
    full_page = result["width"] <= width + 4 and result["height"] <= cap
    image = Image.open(
        BytesIO(page.screenshot(full_page=full_page, animations="disabled"))
    ).convert("RGB")
    return image, result


@contextmanager
def browser_renderer(output, structure, *, local_files=False):
    """Use an explicit asset list by default. Offline evaluation may load local static files."""
    from playwright.sync_api import sync_playwright

    width, height = structure["width"], structure["height"]
    url = "http://anchor-uicoder.invalid/"
    assets = {
        node["asset"]: Path(output) / node["asset"]
        for node in walk(structure.get("root", {}))
        if "asset" in node
    }
    for variant in structure.get("variants", {}).values():
        assets[variant["asset"]] = Path(output) / variant["asset"]
    executable = which("chromium") or which("google-chrome")
    base = Path(output).resolve()
    html = ""

    def route_request(route):
        path = route.request.url.removeprefix(url)
        if route.request.url == url:
            route.fulfill(body=html, content_type="text/html; charset=utf-8")
        elif (
            local_files
            and route.request.url.startswith(url)
            and route.request.resource_type in {"image", "font", "stylesheet"}
        ):
            file = (
                base / unquote(urlsplit(route.request.url).path.lstrip("/"))
            ).resolve()
            if file.is_relative_to(base) and file.is_file():
                route.fulfill(path=file)
            else:
                route.abort()
        elif path in assets and route.request.url.startswith(url):
            route.fulfill(path=assets[path], content_type="image/png")
        else:
            route.abort()

    with sync_playwright() as playwright:
        with playwright.chromium.launch(
            executable_path=executable, timeout=15000
        ) as browser:
            page = browser.new_page(
                viewport={"width": width, "height": height},
                device_scale_factor=1,
                java_script_enabled=not local_files,
                service_workers="block",
            )
            page.set_default_timeout(15000)
            page.route("**/*", route_request)

            def load_document(document):
                nonlocal html
                html = document
                page.goto(url, wait_until="load")
                page.evaluate("document.fonts.ready")

            def inspect_dom(document, expression, arg=None):
                # Read-only DOM queries do not need a screenshot or another navigation.
                if html != document:
                    load_document(document)
                return page.evaluate(expression, arg)

            def snapshot(document, visual=False, inspect=None):
                load_document(document)
                if visual:
                    pixels, details = capture_visual(page, structure)
                else:
                    pixels = Image.open(
                        BytesIO(page.screenshot(animations="disabled"))
                    ).convert("RGB")
                    details = {}
                if inspect is not None:
                    details["inspection"] = page.evaluate(inspect)
                return pixels, details

            snapshot.inspect_dom = inspect_dom
            snapshot.page = page
            yield snapshot
