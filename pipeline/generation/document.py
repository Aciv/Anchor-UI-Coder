"""Validate a standalone model document and measure it without rewriting layout."""

from anchorUICoder.llm.messages import _unwrap

from . import dom


def validate(text, structure):
    html = dom.normalize_draft_bindings(
        _unwrap(text, "html"), structure, static_form_fragments=True
    )
    return dom.static_draft(html, structure, require_all_assets=False)
