"""Load immutable client defaults once per process. Keep credentials out of logs."""

import os
from dataclasses import dataclass, field, fields
from pathlib import Path
from urllib.parse import urlsplit

import yaml


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    model: str
    api_key: str = field(repr=False)
    html_model: str | None
    timeout: int
    tree_max_tokens: int
    review_max_tokens: int
    html_max_tokens: int
    reasoning_effort: str | None


def _read(path):
    try:
        values = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except yaml.YAMLError:
        raise ValueError(f"Invalid LLM YAML in {path}") from None
    if not isinstance(values, dict):
        raise ValueError(f"Expected a mapping in {path}")
    known = {field.name for field in fields(LLMConfig)}
    if "port" in values and "base_url" not in values:
        values["base_url"] = local_url(values.pop("port"))
    extra = values.keys() - known
    if extra:
        raise ValueError(
            f"Unknown LLM settings in {path}: {', '.join(map(str, extra))}"
        )
    return values


def local_url(port):
    if not str(port).isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("UI2CODE_LLM_PORT must be between 1 and 65535")
    return f"http://127.0.0.1:{port}/v1"


def _apply(settings, overrides):
    if "model" in overrides and "html_model" not in overrides:
        settings["html_model"] = None
    settings.update(overrides)


def load_config(path=None, *, environ=None):
    """Environment overrides optional local YAML, then package defaults."""
    env = os.environ if environ is None else environ
    settings = _read(Path(__file__).with_name("config.yaml"))
    override = path or env.get("UI2CODE_LLM_CONFIG")
    if override:
        _apply(settings, _read(override))
    overrides = {
        f.name: env["UI2CODE_LLM_" + f.name.upper()]
        for f in fields(LLMConfig)
        if "UI2CODE_LLM_" + f.name.upper() in env
    }
    if "UI2CODE_LLM_PORT" in env and "base_url" not in overrides:
        overrides["base_url"] = local_url(env["UI2CODE_LLM_PORT"])
    _apply(settings, overrides)
    for item in fields(LLMConfig):
        name = item.name
        key = "UI2CODE_LLM_" + name.upper()
        value = settings.get(name)
        if name in {"base_url", "model", "api_key"}:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key} must be a nonempty string")
            settings[name] = value.strip()
            continue
        if name in {"reasoning_effort", "html_model"}:
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{key} must be a string or null")
            settings[name] = (value or "").strip() or None
            continue
        if isinstance(value, str) and value.isdecimal():
            value = int(value)
        if type(value) is not int or value < 1:
            raise ValueError(f"{key} must be a positive integer")
        settings[name] = value
    url = urlsplit(settings["base_url"])
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
    ):
        raise ValueError(
            "UI2CODE_LLM_BASE_URL must be an HTTP(S) API root without credentials, query or fragment"
        )
    settings["base_url"] = settings["base_url"].rstrip("/")
    return LLMConfig(**settings)


CONFIG = load_config()
