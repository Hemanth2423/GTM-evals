"""Cached chat client for any OpenAI-compatible endpoint (DeepSeek by default).

Every request is cached on disk by a hash of the request (never the API key),
so repeat runs cost nothing and work offline.
"""
import hashlib
import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


class LLMClient:
    def __init__(self, model=None, cache_dir=".cache/llm", client=None):
        self.model = model or os.getenv("AGENT_MODEL", "deepseek-chat")
        self.cache_dir = Path(cache_dir)
        self._client = client
        self.stats = {"hits": 0, "misses": 0}

    def _get_client(self):
        if self._client is None:
            api_key = os.getenv("LLM_API_KEY")
            if not api_key:
                raise RuntimeError("LLM_API_KEY is not set in .env (cached responses still work).")
            from openai import OpenAI

            self._client = OpenAI(
                api_key=api_key,
                base_url=os.getenv("LLM_BASE_URL", "https://api.deepseek.com"),
            )
        return self._client

    def chat(self, messages, tools=None, sample=None, **kwargs):
        """Return {"message": {...}, "usage": {...}} for one chat completion.

        Temperature defaults to 0 (demo runs). `sample` is only part of the cache key: pass a different
        index per trial, with temperature > 0, to get independent samples for measuring rates.
        """
        request = {"model": self.model, "messages": messages, "tools": tools, "temperature": 0, **kwargs}
        key_material = {**request, "sample": sample} if sample is not None else request
        key = hashlib.sha256(json.dumps(key_material, sort_keys=True).encode()).hexdigest()
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            self.stats["hits"] += 1
            return json.loads(path.read_text())

        self.stats["misses"] += 1
        params = {k: v for k, v in request.items() if v is not None}
        response = self._get_client().chat.completions.create(**params)
        result = {
            "message": response.choices[0].message.model_dump(exclude_none=True),
            "usage": response.usage.model_dump() if response.usage else None,
        }
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2))
        return result


if __name__ == "__main__":
    # One cheap live call to check the key: python -m gtm_sim.llm
    llm = LLMClient()
    print(llm.chat([{"role": "user", "content": "Reply with the single word: ok"}])["message"]["content"])
    print(llm.stats)
