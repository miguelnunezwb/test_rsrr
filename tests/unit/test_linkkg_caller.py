"""Unit tests for LINK-KG model callers (no live Databricks)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from rsrs.linkkg import (
    DEFAULT_LINKKG_MODEL,
    ServingCaller,
    build_ai_query_expr,
)
from rsrs.linkkg.caller import _message_content_to_text, _parse_json_content


def test_default_linkkg_model_is_qwen35() -> None:
    assert DEFAULT_LINKKG_MODEL == "databricks-qwen35-122b-a10b"


def test_build_ai_query_expr_shape() -> None:
    expr = build_ai_query_expr("databricks-qwen35-122b-a10b", "prompt_text")
    assert expr == (
        "ai_query('databricks-qwen35-122b-a10b', prompt_text, "
        "responseFormat => '{\"type\":\"json_object\"}')"
    )


def test_build_ai_query_expr_rejects_bad_endpoint() -> None:
    with pytest.raises(ValueError, match="Invalid model_endpoint"):
        build_ai_query_expr("bad;drop", "prompt_text")


def test_build_ai_query_expr_rejects_bad_column() -> None:
    with pytest.raises(ValueError, match="Invalid prompt_col"):
        build_ai_query_expr("databricks-qwen35-122b-a10b", "prompt-text")


def test_parse_json_content_object() -> None:
    assert _parse_json_content('{"a": 1}') == {"a": 1}


def test_parse_json_content_from_content_parts_list() -> None:
    assert _parse_json_content(
        [{"type": "text", "text": '{"a": 1}'}]
    ) == {"a": 1}


def test_message_content_to_text_joins_parts() -> None:
    assert (
        _message_content_to_text(
            [{"type": "text", "text": '{"a":'}, {"type": "text", "text": " 1}"}]
        )
        == '{"a": 1}'
    )


def test_parse_json_content_strips_markdown_fence() -> None:
    assert _parse_json_content('```json\n{"a": 1}\n```') == {"a": 1}


def test_parse_json_content_rejects_non_object() -> None:
    with pytest.raises(ValueError, match="must be an object"):
        _parse_json_content("[1, 2]")


class _FakeCompletions:
    def __init__(self, content: str) -> None:
        self._content = content
        self.last_kwargs: dict | None = None

    def create(self, **kwargs):  # type: ignore[no-untyped-def]
        self.last_kwargs = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))]
        )


class _FakeClient:
    def __init__(self, content: str) -> None:
        self.chat = SimpleNamespace(completions=_FakeCompletions(content))


def test_serving_caller_complete_json_parses() -> None:
    fake = _FakeClient('{"entity_id": "e1"}')
    caller = ServingCaller(client=fake)
    out = caller.complete_json(
        "system",
        "user",
        model=DEFAULT_LINKKG_MODEL,
        reasoning_effort="medium",
    )
    assert out == {"entity_id": "e1"}
    assert fake.chat.completions.last_kwargs is not None
    assert fake.chat.completions.last_kwargs["model"] == DEFAULT_LINKKG_MODEL
    assert fake.chat.completions.last_kwargs["reasoning_effort"] == "medium"
    assert fake.chat.completions.last_kwargs["response_format"] == {
        "type": "json_object"
    }
    # Databricks requires the word "json" in the user message for json_object.
    user_msg = fake.chat.completions.last_kwargs["messages"][1]["content"]
    assert "json" in user_msg.lower()


def test_serving_caller_appends_json_to_user_even_when_system_has_it() -> None:
    """System JSON is not enough; user payload from json.dumps has no 'json'."""
    fake = _FakeClient("{}")
    caller = ServingCaller(client=fake)
    caller.complete_json(
        "Return JSON only. Structured JSON only.",
        '{"chunk_id": "c1", "mentions": []}',
        model="m",
        reasoning_effort="low",
    )
    system_msg = fake.chat.completions.last_kwargs["messages"][0]["content"]
    user_msg = fake.chat.completions.last_kwargs["messages"][1]["content"]
    assert system_msg == "Return JSON only. Structured JSON only."
    assert "json" in user_msg.lower()
    assert user_msg.startswith('{"chunk_id": "c1"')


def test_serving_caller_does_not_duplicate_json_instruction() -> None:
    fake = _FakeClient("{}")
    caller = ServingCaller(client=fake)
    caller.complete_json(
        "system",
        "Return JSON only.",
        model="m",
        reasoning_effort="low",
    )
    user_msg = fake.chat.completions.last_kwargs["messages"][1]["content"]
    assert user_msg == "Return JSON only."


def test_serving_caller_omits_empty_reasoning_effort() -> None:
    fake = _FakeClient("{}")
    caller = ServingCaller(client=fake)
    caller.complete_json("s", "u", model="m", reasoning_effort="  ")
    assert "reasoning_effort" not in fake.chat.completions.last_kwargs


def test_serving_caller_raises_on_invalid_json() -> None:
    caller = ServingCaller(client=_FakeClient("not-json"))
    with pytest.raises(ValueError, match="not valid JSON"):
        caller.complete_json("s", "u", model="m", reasoning_effort="low")


class _RateLimitError(Exception):
    def __init__(self, message: str = "rate limit") -> None:
        super().__init__(message)
        self.status_code = 429


class _FlakyRateLimitCompletions:
    def __init__(self, fail_times: int, content: str) -> None:
        self._fail_times = fail_times
        self._calls = 0
        self._content = content

    def create(self, **kwargs):  # type: ignore[no-untyped-def]
        self._calls += 1
        if self._calls <= self._fail_times:
            raise _RateLimitError()
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))]
        )


def test_serving_caller_retries_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[int] = []
    monkeypatch.setattr("rsrs.linkkg.caller.time.sleep", sleeps.append)
    completions = _FlakyRateLimitCompletions(2, '{"ok": true}')
    fake = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    caller = ServingCaller(client=fake)
    out = caller.complete_json("s", "u", model="m", reasoning_effort="low")
    assert out == {"ok": True}
    assert completions._calls == 3
    assert sleeps == [30, 60]


def test_serving_caller_raises_after_rate_limit_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("rsrs.linkkg.caller.time.sleep", lambda _s: None)
    completions = _FlakyRateLimitCompletions(20, '{"ok": true}')
    fake = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    caller = ServingCaller(client=fake)
    with pytest.raises(_RateLimitError):
        caller.complete_json("s", "u", model="m", reasoning_effort="low")
    from rsrs.linkkg.caller import RATE_LIMIT_RETRIES

    assert completions._calls == RATE_LIMIT_RETRIES + 1


def test_serving_caller_does_not_retry_value_error() -> None:
    caller = ServingCaller(client=_FakeClient("not-json"))
    with pytest.raises(ValueError, match="not valid JSON"):
        caller.complete_json("s", "u", model="m", reasoning_effort="low")


class _FlakyEmptyCompletions:
    def __init__(self, empty_times: int, content: str) -> None:
        self._empty_times = empty_times
        self._calls = 0
        self._content = content

    def create(self, **kwargs):  # type: ignore[no-untyped-def]
        self._calls += 1
        text = "" if self._calls <= self._empty_times else self._content
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
        )


def test_serving_caller_retries_empty_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[int] = []
    monkeypatch.setattr("rsrs.linkkg.caller.time.sleep", sleeps.append)
    completions = _FlakyEmptyCompletions(1, '{"ok": true}')
    fake = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    caller = ServingCaller(client=fake)
    out = caller.complete_json("s", "u", model="m", reasoning_effort="low")
    assert out == {"ok": True}
    assert completions._calls == 2
    assert sleeps == [30]


def test_resolve_serving_credentials_uses_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from rsrs.linkkg.caller import _resolve_serving_credentials

    monkeypatch.setenv("DATABRICKS_TOKEN", "tok-abc")
    monkeypatch.setenv("DATABRICKS_HOST", "https://example.cloud.databricks.com")
    key, url = _resolve_serving_credentials()
    assert key == "tok-abc"
    assert url == "https://example.cloud.databricks.com/serving-endpoints"


def test_resolve_serving_credentials_uses_sdk_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from rsrs.linkkg import caller as caller_mod

    monkeypatch.delenv("DATABRICKS_TOKEN", raising=False)
    monkeypatch.delenv("DATABRICKS_HOST", raising=False)

    class _FakeCfg:
        host = "https://workspace.cloud.databricks.com"

        def authenticate(self):
            return {"Authorization": "Bearer sdk-token"}

    monkeypatch.setattr(
        caller_mod,
        "_credentials_from_sdk_config",
        lambda: ("sdk-token", "https://workspace.cloud.databricks.com/serving-endpoints"),
    )
    key, url = caller_mod._resolve_serving_credentials()
    assert key == "sdk-token"
    assert url.endswith("/serving-endpoints")


def test_serving_caller_missing_auth_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from rsrs.linkkg import caller as caller_mod

    monkeypatch.delenv("DATABRICKS_TOKEN", raising=False)
    monkeypatch.delenv("DATABRICKS_HOST", raising=False)
    monkeypatch.setattr(
        caller_mod, "_credentials_from_sdk_config", lambda: (None, None)
    )
    monkeypatch.setattr(
        caller_mod, "_credentials_from_notebook_context", lambda: (None, None)
    )
    with pytest.raises(ValueError, match="could not find a Databricks token"):
        ServingCaller()


def test_pick_struct_field_takes_first_present_name_and_raises_when_missing():
    import pytest

    from rsrs.linkkg.caller import pick_struct_field

    assert pick_struct_field(["result", "errorMessage"], ("response", "result")) == "result"
    assert pick_struct_field(["response", "result"], ("response", "result")) == "response"
    with pytest.raises(ValueError):
        pick_struct_field(["other"], ("response", "result"))
