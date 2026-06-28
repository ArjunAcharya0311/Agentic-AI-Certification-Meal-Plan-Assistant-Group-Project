"""Factory for Nebius Token Factory model clients.

Nebius Token Factory exposes an **OpenAI-compatible** API, so we talk to it with
the standard ``openai`` SDK pointed at the Nebius base URL. Credentials are read
from the environment (``.env`` in the repo root, see ``.env.example``).

The model id is always an **input parameter** — never hard-coded — so each agent
can pick whichever model suits it (a tool-calling chat model, a cheaper small
model, or an embedding model). Example ids from the Nebius catalog:

* Chat / tool calling: ``meta-llama/Meta-Llama-3.1-70B-Instruct``,
  ``Qwen/Qwen3-235B-A22B``, ``zai-org/GLM-4.5``
* Embeddings: ``Qwen/Qwen3-Embedding-8B``, ``BAAI/bge-en-icl``

Always confirm the exact, currently-available id against the Token Factory
catalog — model availability changes over time.

Usage
-----
>>> from agent.nebius_model import create_model
>>> model = create_model("meta-llama/Meta-Llama-3.1-70B-Instruct")
>>> resp = model.chat([{"role": "user", "content": "Hi"}])
>>> print(resp.choices[0].message.content)

>>> embedder = create_model("Qwen/Qwen3-Embedding-8B")
>>> vec = embedder.embed("a banana")[0]
"""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from openai import OpenAI

# Load the repo-root .env once on import so callers don't have to.
load_dotenv()

DEFAULT_BASE_URL = "https://api.tokenfactory.nebius.com/v1/"


@lru_cache(maxsize=None)
def get_client() -> OpenAI:
    """Return an OpenAI-compatible client configured for Nebius Token Factory.

    Credentials come from the environment (loaded from the repo-root ``.env``):
    ``NEBIUS_API_KEY`` (required) and ``NEBIUS_BASE_URL`` (optional, defaults to
    :data:`DEFAULT_BASE_URL`). The key is intentionally **not** a function
    argument — secrets stay in the environment, never in call sites.

    The client is cached so repeated calls reuse one HTTP connection pool.
    """
    key = os.environ.get("NEBIUS_API_KEY")
    if not key:
        raise RuntimeError(
            "NEBIUS_API_KEY is not set. Add it to the repo-root .env file "
            "(see .env.example)."
        )
    url = os.environ.get("NEBIUS_BASE_URL") or DEFAULT_BASE_URL
    return OpenAI(api_key=key, base_url=url)


class NebiusModel:
    """A thin handle around a single Nebius model id.

    Wraps the shared OpenAI-compatible client and binds it to one ``model_id``,
    exposing convenience methods for chat (with optional tool calling) and
    embeddings. Anything not covered here is reachable via ``self.client``.
    """

    def __init__(
        self,
        model_id: str,
        *,
        client: OpenAI | None = None,
        **default_params,
    ) -> None:
        if not model_id:
            raise ValueError("model_id is required.")
        self.model_id = model_id
        self.client = client or get_client()
        # e.g. temperature/max_tokens applied to every call unless overridden.
        self.default_params = default_params

    def chat(self, messages, *, tools=None, **kwargs):
        """Create a chat completion. Pass ``tools=[...]`` to enable tool calling."""
        params = {**self.default_params, **kwargs}
        if tools is not None:
            params["tools"] = tools
        return self.client.chat.completions.create(
            model=self.model_id,
            messages=messages,
            **params,
        )

    def embed(self, inputs, **kwargs):
        """Return embedding vectors for a string or list of strings."""
        resp = self.client.embeddings.create(
            model=self.model_id,
            input=inputs,
            **{**self.default_params, **kwargs},
        )
        return [item.embedding for item in resp.data]

    def __repr__(self) -> str:
        return f"NebiusModel(model_id={self.model_id!r})"


def create_model(model_id: str, **default_params) -> NebiusModel:
    """Create a new :class:`NebiusModel` instance for ``model_id``.

    ``model_id`` is a required input so the caller (each agent) decides which
    model to use. Credentials are read from the environment by :func:`get_client`.
    ``default_params`` (e.g. ``temperature=0.2``) are applied to every request
    made through the returned instance.
    """
    return NebiusModel(model_id, client=get_client(), **default_params)
