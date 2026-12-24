"""Replay existing responses, validate outputs and enforce per-stage retry limits."""

import json
from hashlib import sha256

from .client import TruncatedResponse, _response_text
from .messages import _json_text, _text_part


class StageValidationError(ValueError):
    pass


def _stage(
    gateway,
    responses,
    name,
    prompt,
    images,
    parse,
    max_tokens,
    max_requests=2,
    history=(),
):
    original = [_text_part(prompt), *images]
    parts = original
    attempt = 1

    def correction(error, text):
        return [
            *original,
            _text_part(
                "Previous output failed validation. Return the complete corrected result. "
                f"Validation error: {error}\nPrevious output:\n{text}"
            ),
        ]

    if gateway.resume:
        previous = sorted(
            responses.glob(f"{name}-response-*.json"),
            key=lambda path: int(path.stem.rsplit("-", 1)[-1]),
        )
        for filename in previous:
            attempt = int(filename.stem.rsplit("-", 1)[-1]) + 1
            try:
                text = _response_text(
                    json.loads(filename.read_text(encoding="utf-8")), name
                )
            except TruncatedResponse:
                continue
            except (ValueError, TypeError, KeyError, IndexError):
                continue
            try:
                return parse(text)
            except ValueError as error:
                if max_requests != 1:
                    parts = correction(error, text)
    if not max_requests:
        raise StageValidationError(f"{name}: saved responses failed validation")
    for index in range(max_requests):
        print(f"{name}: request {attempt + index}", flush=True)
        response_path = responses / f"{name}-response-{attempt + index}.json"
        try:
            if history:
                text = gateway.call(
                    name, response_path, parts, max_tokens, history=history
                )
            else:
                text = gateway.call(name, response_path, parts, max_tokens)
        except (OSError, ValueError) as error:
            if index == max_requests - 1:
                raise StageValidationError(f"{name}: {error}") from error
            print(
                f"{name}: retrying after an unavailable or incomplete response",
                flush=True,
            )
            continue
        try:
            return parse(text)
        except ValueError as error:
            if index == max_requests - 1:
                raise StageValidationError(f"{name}: {error}") from error
            parts = correction(error, text)


def _request(gateway, folder, name, prompt, parts, parse, tokens):
    folder.mkdir(parents=True, exist_ok=True)
    fingerprint = [prompt, parts, tokens]
    if hasattr(gateway, "model_for"):
        model = gateway.model_for(name)
        # Preserve historical replay files for the original gateway routes.
        default = "ui2code-html" if name == "standalone-html" else "ui2code"
        if gateway.base_url != "http://127.0.0.1:8787/v1" or model != default:
            fingerprint.append([gateway.base_url, model])
    effort = getattr(gateway, "reasoning_effort", None)
    if effort:
        fingerprint.append({"reasoning_effort": effort})
    fp = sha256(_json_text(fingerprint).encode()).hexdigest()[:12]
    
    prefix = f"{name}-{fp}"
    if hasattr(gateway, "requests"):
        gateway.requests.append(
            dict(
                stage=name,
                prefix=prefix,
                prompt=prompt,
                inputs=[p.get("text", "[image]") for p in parts],
            )
        )
    return _stage(
        gateway,
        folder,
        prefix,
        prompt,
        parts,
        parse,
        tokens,
        max_requests=1 if name == "standalone-html" else 2,
    )
