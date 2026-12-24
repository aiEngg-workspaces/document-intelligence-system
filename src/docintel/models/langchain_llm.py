"""One adapter for every provider, through LangChain's init_chat_model.

    MODEL=bedrock_converse:us.amazon.nova-2-lite-v1:0
    MODEL=openai:<model id>
    MODEL=anthropic:<model id>
"""

from __future__ import annotations

import base64
from collections.abc import Callable

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel

from ..config import get_settings
from .gateway import Reply


def _reply(message: AIMessage) -> Reply:
    usage = message.usage_metadata or {}
    return Reply(text=message.text, input_tokens=usage.get("input_tokens", 0),
                 output_tokens=usage.get("output_tokens", 0))


def _options(name: str, max_tokens: int) -> dict:
    """What each family of models accepts. Reasoning models think first, and that thinking counts as output tokens."""
    if name.startswith(("openai:gpt-5", "openai:gpt-6", "openai:o")):
        return {"reasoning_effort": "low", "max_tokens": max_tokens + 2000}
    options = {"temperature": 0, "max_tokens": max_tokens}
    return options | {"region_name": get_settings().aws_region} if name.startswith("bedrock") else options


class LangChainLLM:
    def __init__(self, name: str):
        self.name = name
        self._make = lambda max_tokens: init_chat_model(name, **_options(name, max_tokens))
        self._cache: dict[int, object] = {}

    def _model(self, max_tokens: int):
        if max_tokens not in self._cache:
            self._cache[max_tokens] = self._make(max_tokens)
        return self._cache[max_tokens]

    @staticmethod
    def _messages(system: str, user: str, image: bytes | None = None) -> list[BaseMessage]:
        if image is None:
            return [SystemMessage(system), HumanMessage(user)]
        picture = {"type": "image", "base64": base64.b64encode(image).decode(), "mime_type": "image/png"}
        return [SystemMessage(system), HumanMessage([{"type": "text", "text": user}, picture])]

    def text(self, task: str, system: str, user: str, max_tokens: int, image: bytes | None = None) -> Reply:
        return _reply(self._model(max_tokens).invoke(self._messages(system, user, image)))

    def stream(self, task: str, system: str, user: str, max_tokens: int, on_token: Callable[[str], None]) -> Reply:
        full = None
        for part in self._model(max_tokens).stream(self._messages(system, user)):
            if part.text:
                on_token(part.text)
            full = part if full is None else full + part
        return _reply(full) if full is not None else Reply()

    def structured[T: BaseModel](self, task: str, system: str, user: str, schema: type[T]) -> tuple[T, Reply]:
        model = self._model(1500).with_structured_output(schema, include_raw=True)
        out = model.invoke(self._messages(system, user))
        if out["parsed"] is None:
            raise ValueError(f"The model did not return a valid {schema.__name__}: {out['parsing_error']}")
        return out["parsed"], _reply(out["raw"])

    def chat(self, messages: list[BaseMessage], tools: list) -> tuple[AIMessage, Reply]:
        model = self._model(1200)
        message = (model.bind_tools(tools) if tools else model).invoke(messages)
        return message, _reply(message)
