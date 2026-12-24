"""The only production LLM transport. Accept any configured OpenAI-compatible API."""

import httpx
from openai import APIConnectionError, APIStatusError, OpenAI, OpenAIError

from ..common.files import _save_json
from .config import CONFIG, local_url


class TruncatedResponse(ValueError):
    def __init__(self, stage, content):
        super().__init__(f"{stage}: model response reached max_tokens")
        self.content = content if isinstance(content, str) else ""


def _response_text(data, stage):
    choice = data["choices"][0]
    if choice.get("finish_reason") == "length":
        raise TruncatedResponse(stage, (choice.get("message") or {}).get("content"))
    text = choice["message"]["content"]
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{stage}: model response has no text")
    return text


class Gateway:
    def __init__(
        self,
        port=None,
        timeout=None,
        reasoning_effort=None,
        resume=False,
        *,
        config=CONFIG,
    ):
        self.base_url = local_url(port) if port is not None else config.base_url
        self.config = config
        self.timeout = config.timeout if timeout is None else timeout
        self.reasoning_effort = (
            config.reasoning_effort if reasoning_effort is None else reasoning_effort
        )
        self.resume = resume
        self.requests = []

    def model_for(self, stage):
        if stage == "standalone-html" or stage.startswith("standalone-html-"):
            return self.config.html_model or self.config.model
        return self.config.model

    def call(self, stage, response_path, parts, max_tokens, history=()):
        messages = [*history, {"role": "user", "content": parts}]
        model = self.model_for(stage)
        data = self.chat(response_path, messages, max_tokens, model=model)
        return _response_text(data, stage)

    def chat(self, response_path, messages, max_tokens, tools=None, *, model=None):
        options = {}
        if tools:
            options["tools"] = tools
        if self.reasoning_effort:
            options["reasoning_effort"] = self.reasoning_effort
        # Cached stages never allocate a client. Do not let proxies or redirects
        # send screenshots outside the configured endpoint.
        try:
            with OpenAI(
                base_url=self.base_url,
                api_key=self.config.api_key,
                timeout=self.timeout,
                max_retries=0,
                http_client=httpx.Client(trust_env=False, follow_redirects=False),
            ) as client:
                result = client.chat.completions.create(
                    model=model or self.config.model,
                    messages=messages,
                    max_tokens=max_tokens,
                    **options,
                )
                data = result.model_dump(mode="json", exclude_unset=True)
        except APIStatusError as error:
            detail = error.response.text.replace(self.config.api_key, "[redacted]")
            raise ValueError(
                f"{response_path.stem}: gateway HTTP {error.status_code}: {detail}"
            ) from None
        except APIConnectionError as error:
            raise OSError(f"{response_path.stem}: gateway {error}") from error
        except OpenAIError as error:
            raise ValueError(f"{response_path.stem}: gateway {error}") from error
        _save_json(response_path, data)
        return data
