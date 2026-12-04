from types import SimpleNamespace

import pytest

from gtm_sim.llm import LLMClient


class FakeOpenAI:
    """Stands in for the OpenAI SDK client and counts network calls."""

    def __init__(self):
        self.calls = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **params):
        self.calls += 1
        message = SimpleNamespace(model_dump=lambda **_: {"role": "assistant", "content": f"reply {self.calls}"})
        usage = SimpleNamespace(model_dump=lambda: {"total_tokens": 5})
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


MSGS = [{"role": "user", "content": "hi"}]


def test_repeat_call_hits_cache_without_network(tmp_path):
    fake = FakeOpenAI()
    llm = LLMClient(model="m", cache_dir=tmp_path, client=fake)
    first = llm.chat(MSGS)
    second = llm.chat(MSGS)
    assert first == second
    assert fake.calls == 1
    assert llm.stats == {"hits": 1, "misses": 1}


def test_different_request_misses_cache(tmp_path):
    fake = FakeOpenAI()
    llm = LLMClient(model="m", cache_dir=tmp_path, client=fake)
    llm.chat(MSGS)
    llm.chat([{"role": "user", "content": "something else"}])
    assert fake.calls == 2


def test_cache_survives_new_client_instance(tmp_path):
    LLMClient(model="m", cache_dir=tmp_path, client=FakeOpenAI()).chat(MSGS)
    offline = LLMClient(model="m", cache_dir=tmp_path)  # no client, no key needed
    assert offline.chat(MSGS)["message"]["content"] == "reply 1"


def test_missing_key_fails_clearly_on_cache_miss(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        LLMClient(model="m", cache_dir=tmp_path).chat(MSGS)


def test_sample_index_and_temperature_change_the_cache_key(tmp_path):
    fake = FakeOpenAI()
    llm = LLMClient(model="m", cache_dir=tmp_path, client=fake)
    llm.chat(MSGS)
    llm.chat(MSGS, sample=0, temperature=0.7)
    llm.chat(MSGS, sample=1, temperature=0.7)
    llm.chat(MSGS, sample=1, temperature=0.7)  # same sample -> cached
    assert fake.calls == 3


def test_sample_is_not_sent_to_the_api(tmp_path):
    sent = {}
    fake = FakeOpenAI()
    original = fake.chat.completions.create
    fake.chat.completions.create = lambda **p: (sent.update(p), original(**p))[1]
    LLMClient(model="m", cache_dir=tmp_path, client=fake).chat(MSGS, sample=3, temperature=0.7)
    assert "sample" not in sent and sent["temperature"] == 0.7
