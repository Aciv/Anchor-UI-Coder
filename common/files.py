"""Write readable UTF-8 reports."""

import json


def _save_json(filename, value):
    filename.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
