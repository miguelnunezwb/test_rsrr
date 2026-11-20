"""Structured LLM callers for LINK-KG.

Defines the ``StructuredCaller`` protocol, a Databricks serving-endpoint
client for Stage B and graph extract, and Spark ``ai_query`` helpers for
Stages A and C. ServingCaller is for sequential calls. Stages A and C use
the Spark ``ai_query`` path instead.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Callable, Optional, Protocol, runtime_checkable

DEFAULT_LINKKG_MODEL = "databricks-qwen35-122b-a10b"
RATE_LIMIT_RETRIES = 10
RATE_LIMIT_BASE_WAIT_SECONDS = 30
RATE_LIMIT_MAX_WAIT_SECONDS = 180


@runtime_checkable
class StructuredCaller(Protocol):
    """Protocol for structured JSON model calls.

    Notebooks or adapters implement this interface. Stage B and 06d use
    :class:`ServingCaller`. Stages A and C use Spark ``ai_query`` helpers.
    """

    def complete_json(
        self,
        system: str,
        user: str,
        *,
        model: str,
        reasoning_effort: str,
    ) -> dict:
        """Call the model and return a parsed JSON object.

        Takes system and user prompt strings, model name, and reasoning
        effort level. Returns a dict parsed from the model JSON output.
        A 429 rate limit waits and retries. Other errors raise at once.
        """
        ...


def _message_content_to_text(content: Any) -> str:
    """Flatten chat message content to a single string.

    Some serving endpoints return a plain string. Others return a list of
    content parts such as ``[{"type": "text", "text": "..."}]``.
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
                continue
            if isinstance(item, dict):
                text = item.get("text")
                if not isinstance(text, str):
                    text = item.get("content")
                if isinstance(text, str):
                    parts.append(text)
                continue
            text = getattr(item, "text", None)
            if isinstance(text, str):
                parts.append(text)
        return "".join(parts)
    return str(content)


def _parse_json_content(content: Any) -> dict:
    """Parse model content into a JSON object.

    Accepts a string, a list of content parts, or an already-parsed dict.
    Raises ValueError when the content is not a JSON object.
    """
    if isinstance(content, dict):
        return content

    text = _message_content_to_text(content).strip()
    if not text:
        raise ValueError("Model returned empty content; expected a JSON object")
    # Strip optional markdown fences some models still emit.
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Model content is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(
            f"Model JSON must be an object, got {type(parsed).__name__}"
        )
    return parsed


def _is_rate_limit_error(exc: BaseException) -> bool:
    """Return True when the model call hit a 429 rate limit."""
    name = type(exc).__name__
    status = getattr(exc, "status_code", 0) or 0
    return "RateLimit" in name or status == 429


def _is_retryable_model_error(exc: BaseException) -> bool:
    """Return True when the model call should wait and retry."""
    if _is_rate_limit_error(exc):
        return True
    if isinstance(exc, ValueError) and "empty content" in str(exc).lower():
        return True
    return False


def _rate_limit_wait_seconds(attempt: int) -> int:
    """Return seconds to wait after a rate limit.

    Attempt 1 waits 30 seconds. Later attempts double, up to 180 seconds.
    """
    wait = RATE_LIMIT_BASE_WAIT_SECONDS * (2 ** (attempt - 1))
    return min(RATE_LIMIT_MAX_WAIT_SECONDS, wait)


class ServingCaller:
    """Sequential Databricks Foundation Model caller via OpenAI client.

    Points the OpenAI SDK at the workspace ``/serving-endpoints`` base URL.
    Use this for Stage B identity mapping and 06d graph extract. Do not use
    this for Stage A or C batch ``ai_query`` paths.

    Auth resolution order (same idea as Vector Search notebooks):
    1. Explicit ``api_key`` / ``base_url``
    2. ``DATABRICKS_TOKEN`` + ``DATABRICKS_HOST`` env vars
    3. ``databricks.sdk.core.Config`` (Connect profile / ``~/.databrickscfg``)
    4. Databricks notebook context token + host (when running on DBR)
    """

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        client: Any = None,
    ) -> None:
        if client is not None:
            self._client = client
            return

        key, url = _resolve_serving_credentials(api_key=api_key, base_url=base_url)
        if not key:
            raise ValueError(
                "ServingCaller could not find a Databricks token. "
                "Set DATABRICKS_TOKEN (and DATABRICKS_HOST), or configure "
                "DATABRICKS_CONFIG_PROFILE / ~/.databrickscfg "
                "(VS Code Databricks Connect uses .databricks/.databricks.env)."
            )
        if not url:
            raise ValueError(
                "ServingCaller could not find a workspace host. "
                "Set DATABRICKS_HOST or configure a Databricks SDK profile."
            )

        from openai import OpenAI

        self._client = OpenAI(api_key=key, base_url=url.rstrip("/") + "/")

    def complete_json(
        self,
        system: str,
        user: str,
        *,
        model: str,
        reasoning_effort: str,
    ) -> dict:
        """Call the serving endpoint and return a parsed JSON object.

        Same as :meth:`complete_raw`, then parses the text. A 429 rate limit
        or empty model reply waits and retries. Other errors raise at once.
        """
        raw = self.complete_raw(
            system, user, model=model, reasoning_effort=reasoning_effort
        )
        return _parse_json_content(raw.text)

    def complete_raw(
        self,
        system: str,
        user: str,
        *,
        model: str,
        reasoning_effort: str,
    ):
        """Call the serving endpoint and return the raw answer.

        Returns a :class:`rsrs.linkkg.responses.RawResult` with the text, the
        token usage when the endpoint reports it, and the elapsed seconds.

        Databricks/OpenAI require the word ``json`` in the messages when
        ``response_format`` is ``json_object``. Stage B system prompts already
        mention JSON, but some endpoints still reject unless the user message
        contains it (a ``json.dumps`` payload alone does not). Always append a
        short JSON instruction to the user message.
        A 429 rate limit or empty model reply waits and retries.
        Other errors raise at once.
        """
        from rsrs.linkkg.responses import RawResult

        system_text = system or ""
        user_text = (user or "").rstrip()
        if "json" not in user_text.lower():
            user_text = (
                user_text
                + "\n\nReturn a single JSON object only. Do not wrap it in markdown."
            )

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_text},
                {"role": "user", "content": user_text},
            ],
            "response_format": {"type": "json_object"},
        }
        effort = (reasoning_effort or "").strip()
        if effort:
            kwargs["reasoning_effort"] = effort

        attempts = RATE_LIMIT_RETRIES + 1
        last_exc: Exception | None = None
        for attempt in range(1, attempts + 1):
            started = time.monotonic()
            try:
                response = self._client.chat.completions.create(**kwargs)
                content = response.choices[0].message.content or ""
                text = _message_content_to_text(content)
                if not text.strip():
                    raise ValueError(
                        "Model returned empty content; expected a JSON object"
                    )
                usage_obj = getattr(response, "usage", None)
                usage = {
                    "prompt_tokens": getattr(usage_obj, "prompt_tokens", None),
                    "completion_tokens": getattr(usage_obj, "completion_tokens", None),
                }
                if not isinstance(usage["prompt_tokens"], (int, type(None))):
                    usage = {}
                return RawResult(
                    text=text,
                    usage=usage,
                    elapsed_seconds=time.monotonic() - started,
                )
            except Exception as exc:
                last_exc = exc
                if not _is_retryable_model_error(exc) or attempt >= attempts:
                    raise
                wait = _rate_limit_wait_seconds(attempt)
                print(
                    f"ServingCaller retryable error on attempt {attempt}/{attempts}; "
                    f"waiting {wait}s ({type(exc).__name__})"
                )
                time.sleep(wait)
        raise last_exc  # pragma: no cover


def _host_to_serving_base_url(host: str) -> str:
    """Normalize a workspace host to ``https://{host}/serving-endpoints``."""
    text = (host or "").strip()
    if text.startswith("https://") or text.startswith("http://"):
        root = text.rstrip("/")
    else:
        root = "https://" + text.rstrip("/")
    if root.endswith("/serving-endpoints"):
        return root
    return root + "/serving-endpoints"


def _default_serving_base_url() -> Optional[str]:
    """Build serving-endpoints URL from ``DATABRICKS_HOST`` when set."""
    host = (os.environ.get("DATABRICKS_HOST") or "").strip()
    if not host:
        return None
    return _host_to_serving_base_url(host)


def _credentials_from_sdk_config() -> tuple[Optional[str], Optional[str]]:
    """Return (token, serving_base_url) from databricks.sdk Config, if any."""
    try:
        from databricks.sdk.core import Config
    except ImportError:
        return None, None
    try:
        cfg = Config()
        headers = cfg.authenticate()
    except Exception:
        return None, None
    auth = (headers or {}).get("Authorization", "")
    if not cfg.host or not auth.lower().startswith("bearer "):
        return None, None
    token = auth.split(" ", 1)[1].strip()
    if not token:
        return None, None
    return token, _host_to_serving_base_url(cfg.host)


def _credentials_from_notebook_context() -> tuple[Optional[str], Optional[str]]:
    """Return (token, serving_base_url) from DBR notebook context, if any."""
    try:
        # Available when the notebook runs on Databricks Runtime.
        from pyspark.dbutils import DBUtils  # type: ignore[import-not-found]
        from pyspark.sql import SparkSession

        spark = SparkSession.getActiveSession()
        if spark is None:
            return None, None
        dbutils = DBUtils(spark)
        ctx = dbutils.notebook.entry_point.getDbutils().notebook().getContext()
        token = ctx.apiToken().get()
        host = ctx.apiUrl().get()
        if not token or not host:
            return None, None
        return token, _host_to_serving_base_url(host)
    except Exception:
        return None, None


def _resolve_serving_credentials(
    *,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
) -> tuple[Optional[str], Optional[str]]:
    """Resolve API token and serving-endpoints base URL for ServingCaller."""
    key = (api_key or os.environ.get("DATABRICKS_TOKEN") or "").strip() or None
    url = (base_url or "").strip() or _default_serving_base_url()

    if key and url:
        return key, url

    sdk_key, sdk_url = _credentials_from_sdk_config()
    key = key or sdk_key
    url = url or sdk_url
    if key and url:
        return key, url

    nb_key, nb_url = _credentials_from_notebook_context()
    key = key or nb_key
    url = url or nb_url
    return key, url


_SAFE_ENDPOINT_RE = re.compile(r"^[A-Za-z0-9._\-]+$")


def build_ai_query_expr(
    model_endpoint: str, prompt_col: str, *, fail_on_error: bool = True
) -> str:
    """Return a Spark SQL ``ai_query`` expression string.

    Matches the notebook 05 shape: endpoint name, prompt column, and
    ``responseFormat => '{"type":"json_object"}'``.

    Takes a Foundation Model endpoint id and a DataFrame column name that
    holds the full prompt text. Returns an expression for ``F.expr(...)``.

    With ``fail_on_error=False`` the expression adds ``failOnError => false``.
    A failed row then returns a struct instead of stopping the whole query.
    Databricks names the struct fields ``response`` and ``errorStatus`` on some
    runtimes, and ``result`` and ``errorMessage`` on others.
    :func:`pick_struct_field` finds the name that is present.
    """
    endpoint = (model_endpoint or "").strip()
    col = (prompt_col or "").strip()
    if not endpoint or not _SAFE_ENDPOINT_RE.match(endpoint):
        raise ValueError(f"Invalid model_endpoint for ai_query: {model_endpoint!r}")
    if not col or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", col):
        raise ValueError(f"Invalid prompt_col for ai_query: {prompt_col!r}")
    suffix = "" if fail_on_error else ", failOnError => false"
    return (
        f"ai_query('{endpoint}', {col}, "
        "responseFormat => '{\"type\":\"json_object\"}'" + suffix + ")"
    )


def pick_struct_field(field_names: Any, candidates: tuple[str, ...]) -> str:
    """Return the first candidate name found in ``field_names``.

    Takes the field names of a Spark struct and the names to look for, in order
    of preference. Raises ``ValueError`` when none is present.
    """
    names = list(field_names)
    for name in candidates:
        if name in names:
            return name
    raise ValueError(f"None of {list(candidates)} found in struct fields {names}")


def run_ai_query_json_column(
    df: Any,
    model_endpoint: str,
    prompt_col: str,
    *,
    output_col: str = "model_json",
    error_col: str = "model_error",
    fail_on_error: bool = True,
    expr_builder: Callable[..., str] = build_ai_query_expr,
) -> Any:
    """Add an ``ai_query`` JSON column to a Spark DataFrame.

    Notebooks call this when ``STEP1_AUTHORING_ONLY`` is False. Unit tests
    may pass a custom ``expr_builder``. Requires an active Spark session and
    PySpark DataFrame.

    With ``fail_on_error=False``, one bad row does not stop the query. The
    result has ``output_col`` (the answer text, null on error) and
    ``error_col`` (the error text, null on success).
    """
    from pyspark.sql import functions as F

    if fail_on_error:
        expr = expr_builder(model_endpoint, prompt_col)
        return df.withColumn(output_col, F.expr(expr))
    expr = expr_builder(model_endpoint, prompt_col, fail_on_error=False)
    with_result = df.withColumn("_ai_result", F.expr(expr))
    struct_names = with_result.schema["_ai_result"].dataType.fieldNames()
    response_field = pick_struct_field(struct_names, ("response", "result"))
    error_field = pick_struct_field(struct_names, ("errorStatus", "errorMessage"))
    return (
        with_result.withColumn(output_col, F.col(f"_ai_result.{response_field}"))
        .withColumn(error_col, F.col(f"_ai_result.{error_field}"))
        .drop("_ai_result")
    )
