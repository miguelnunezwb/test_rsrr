"""Response storage and resume for LINK-KG model calls.

A run can stop at any point. This module saves every raw model answer
before it is parsed, so a rerun can reuse answers instead of paying again.

Pieces:

- :func:`request_key` builds a stable key for one request.
- :class:`ResponseStore` saves answers. There are in-memory, local JSONL
  (one JSON object per line), and Delta versions.
- :class:`CachedCaller` wraps a structured caller and uses a store.
- Completion helpers decide when a document is ready to publish.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional, Protocol, Sequence

STATUS_SUCCESS = "success"
STATUS_EMPTY = "empty"
STATUS_PARSE_FAILED = "parse_failed"
STATUS_REQUEST_FAILED = "request_failed"

# A stored answer with one of these statuses can be reused without a call.
REUSABLE_STATUSES = frozenset({STATUS_SUCCESS, STATUS_EMPTY})
ALL_STATUSES = frozenset(
    {STATUS_SUCCESS, STATUS_EMPTY, STATUS_PARSE_FAILED, STATUS_REQUEST_FAILED}
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def request_key(
    *,
    stage: str,
    source_content: str,
    step_number: Optional[int],
    selection_fingerprint: str,
    rendered_prompt: str,
    model: str,
    settings: Optional[Mapping[str, Any]] = None,
    memory_version: str = "",
) -> str:
    """Return a stable hash for one model request.

    The key covers everything that can change the answer:

    - ``stage``: ``"A"``, ``"B"``, or ``"D"``
    - ``source_content``: the text the model reads
    - ``step_number``: the writing step
    - ``selection_fingerprint``: the ontology rows offered
    - ``rendered_prompt``: the full system prompt
    - ``model`` and ``settings`` such as reasoning effort
    - ``memory_version``: for Stage B, the identity memory before this call

    A change to any field gives a new key. The same inputs always give the
    same key.
    """
    material = json.dumps(
        {
            "stage": stage,
            "source": source_content,
            "step": step_number,
            "selection": selection_fingerprint,
            "prompt": rendered_prompt,
            "model": model,
            "settings": dict(sorted((settings or {}).items())),
            "memory_version": memory_version,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


@dataclass(frozen=True)
class RawResult:
    """The raw answer from one model call.

    Holds the text, token usage when the endpoint reports it, and the
    elapsed seconds.
    """

    text: str
    usage: Mapping[str, Any] = field(default_factory=dict)
    elapsed_seconds: float = 0.0


@dataclass(frozen=True)
class StoredResponse:
    """One saved model answer.

    ``raw_text`` is kept for every status that got an answer, so a parse
    failure can be fixed later without a new call.
    """

    request_key: str
    stage: str
    status: str
    raw_text: str = ""
    error: str = ""
    document_id: str = ""
    chunk_id: str = ""
    entity_category: str = ""
    model: str = ""
    memory_version: str = ""
    step_number: Optional[int] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    elapsed_seconds: Optional[float] = None
    created_at: Optional[datetime] = None

    def to_row(self) -> dict:
        """Return a dict for a Delta row or a JSONL line."""
        return {
            "request_key": self.request_key,
            "stage": self.stage,
            "status": self.status,
            "raw_text": self.raw_text,
            "error": self.error,
            "document_id": self.document_id,
            "chunk_id": self.chunk_id,
            "entity_category": self.entity_category,
            "model": self.model,
            "memory_version": self.memory_version,
            "step_number": self.step_number,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "elapsed_seconds": self.elapsed_seconds,
            "created_at": self.created_at or _utc_now(),
        }

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "StoredResponse":
        """Build a response from a Delta row or a JSONL dict."""
        created = row.get("created_at")
        if isinstance(created, str):
            try:
                created = datetime.fromisoformat(created)
            except ValueError:
                created = None
        step = row.get("step_number")
        return cls(
            request_key=str(row.get("request_key") or ""),
            stage=str(row.get("stage") or ""),
            status=str(row.get("status") or ""),
            raw_text=str(row.get("raw_text") or ""),
            error=str(row.get("error") or ""),
            document_id=str(row.get("document_id") or ""),
            chunk_id=str(row.get("chunk_id") or ""),
            entity_category=str(row.get("entity_category") or ""),
            model=str(row.get("model") or ""),
            memory_version=str(row.get("memory_version") or ""),
            step_number=None if step is None else int(step),
            prompt_tokens=row.get("prompt_tokens"),
            completion_tokens=row.get("completion_tokens"),
            elapsed_seconds=row.get("elapsed_seconds"),
            created_at=created,
        )


class ResponseStore(Protocol):
    """Where model answers are saved. The newest answer for a key wins."""

    def get(self, key: str) -> Optional[StoredResponse]:
        """Return the newest saved answer for a key, or None."""
        ...

    def put(self, response: StoredResponse) -> None:
        """Save an answer."""
        ...


class InMemoryResponseStore:
    """A response store that keeps answers in a dict. Used in tests."""

    def __init__(self) -> None:
        self._rows: dict[str, StoredResponse] = {}
        self.writes = 0

    def get(self, key: str) -> Optional[StoredResponse]:
        return self._rows.get(key)

    def put(self, response: StoredResponse) -> None:
        self._rows[response.request_key] = response
        self.writes += 1

    def __len__(self) -> int:
        return len(self._rows)


class JsonlResponseStore:
    """A response store backed by one local JSONL file.

    Each save appends one line. Loading keeps the last line for each key.
    Use it for local runs and for debugging.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._rows: dict[str, StoredResponse] = {}
        if self.path.is_file():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                resp = StoredResponse.from_row(json.loads(line))
                self._rows[resp.request_key] = resp

    def get(self, key: str) -> Optional[StoredResponse]:
        return self._rows.get(key)

    def put(self, response: StoredResponse) -> None:
        row = response.to_row()
        row["created_at"] = row["created_at"].isoformat()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        self._rows[response.request_key] = response


def responses_write_schema() -> Any:
    """Return the Spark schema for the responses table."""
    from pyspark.sql import types as T

    return T.StructType(
        [
            T.StructField("request_key", T.StringType(), True),
            T.StructField("stage", T.StringType(), True),
            T.StructField("status", T.StringType(), True),
            T.StructField("raw_text", T.StringType(), True),
            T.StructField("error", T.StringType(), True),
            T.StructField("document_id", T.StringType(), True),
            T.StructField("chunk_id", T.StringType(), True),
            T.StructField("entity_category", T.StringType(), True),
            T.StructField("model", T.StringType(), True),
            T.StructField("memory_version", T.StringType(), True),
            T.StructField("step_number", T.IntegerType(), True),
            T.StructField("prompt_tokens", T.LongType(), True),
            T.StructField("completion_tokens", T.LongType(), True),
            T.StructField("elapsed_seconds", T.DoubleType(), True),
            T.StructField("created_at", T.TimestampType(), True),
        ]
    )


class DeltaResponseStore:
    """A response store backed by a Delta table.

    Call :meth:`prefetch` once per document. After that, :meth:`get` reads
    from memory. A key that was not prefetched falls back to one query.
    Each :meth:`put` appends one row, so an interrupted run keeps every
    answer received so far.
    """

    def __init__(self, spark: Any, table_fqn: str) -> None:
        self.spark = spark
        self.table_fqn = table_fqn
        self._rows: dict[str, StoredResponse] = {}

    def prefetch(self, document_id: str, stage: Optional[str] = None) -> int:
        """Load saved answers for one document into memory. Returns the count."""
        from pyspark.sql import functions as F

        df = self.spark.table(self.table_fqn).where(F.col("document_id") == document_id)
        if stage:
            df = df.where(F.col("stage") == stage)
        count = 0
        for row in df.orderBy("created_at").collect():
            resp = StoredResponse.from_row(row.asDict())
            old = self._rows.get(resp.request_key)
            if (
                old is not None
                and old.created_at == resp.created_at
                and old.status in REUSABLE_STATUSES
                and resp.status not in REUSABLE_STATUSES
            ):
                continue  # same time: keep the usable answer
            self._rows[resp.request_key] = resp
            count += 1
        return count

    def get(self, key: str) -> Optional[StoredResponse]:
        if key in self._rows:
            return self._rows[key]
        from pyspark.sql import functions as F

        rows = (
            self.spark.table(self.table_fqn)
            .where(F.col("request_key") == key)
            .orderBy(F.col("created_at").desc())
            .limit(1)
            .collect()
        )
        if not rows:
            return None
        resp = StoredResponse.from_row(rows[0].asDict())
        self._rows[key] = resp
        return resp

    def put(self, response: StoredResponse) -> None:
        self.put_many([response])

    def put_many(self, responses: Sequence[StoredResponse]) -> None:
        """Append several answers in one write."""
        if not responses:
            return
        data = [r.to_row() for r in responses]
        df = self.spark.createDataFrame(data, schema=responses_write_schema())
        df.write.format("delta").mode("append").saveAsTable(self.table_fqn)
        for r in responses:
            self._rows[r.request_key] = r


def classify_response(
    raw_text: str,
    parser: Callable[[str], dict],
) -> tuple[str, Optional[dict], str]:
    """Parse a raw answer and return ``(status, parsed, error)``.

    Takes the raw text and a parser that returns a dict or raises
    ``ValueError``. Returns ``success`` for a parsed answer with content,
    ``empty`` for a valid answer with no items, and ``parse_failed`` when the
    parser raises. Blank text is ``parse_failed``.
    """
    try:
        parsed = parser(raw_text)
    except (ValueError, TypeError) as exc:
        return STATUS_PARSE_FAILED, None, str(exc)
    return (STATUS_EMPTY if is_empty_payload(parsed) else STATUS_SUCCESS), parsed, ""


def is_empty_payload(parsed: Mapping[str, Any]) -> bool:
    """Return True when a parsed answer holds no items.

    An answer is empty when it has no list with items and no non-list value
    other than blanks. ``{"mentions": []}`` is empty.
    """
    if not parsed:
        return True
    for value in parsed.values():
        if isinstance(value, (list, tuple, dict)) and value:
            return False
        if isinstance(value, (str, int, float, bool)) and value not in ("", None):
            return False
    return True


@dataclass
class CallStats:
    """Counts for one :class:`CachedCaller`."""

    calls: int = 0
    reused: int = 0
    reparsed: int = 0
    parse_failed: int = 0
    request_failed: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    elapsed_seconds: float = 0.0


class CachedCaller:
    """Wrap a structured caller so every answer is saved and reused.

    The inner caller needs ``complete_raw`` (text, usage, elapsed) for
    full saving. Without it, the wrapper uses ``complete_json`` and stores
    the JSON text it gets back.

    Set the request context with :meth:`set_context` before each call.
    The context supplies the stage, step, ontology selection, memory
    version, and ids that go into the request key and the saved row.
    """

    def __init__(
        self,
        inner: Any,
        store: ResponseStore,
        *,
        stage: str = "B",
    ) -> None:
        self.inner = inner
        self.store = store
        self.stats = CallStats()
        self._ctx: dict[str, Any] = {
            "stage": stage,
            "step_number": None,
            "selection_fingerprint": "",
            "memory_version": "",
            "document_id": "",
            "chunk_id": "",
            "entity_category": "",
        }
        self.last_status = ""
        self.last_key = ""

    def set_context(self, **kwargs: Any) -> None:
        """Set request context fields. Unknown names raise ``KeyError``."""
        for name, value in kwargs.items():
            if name not in self._ctx:
                raise KeyError(f"Unknown CachedCaller context field: {name}")
            self._ctx[name] = value

    def complete_json(
        self,
        system: str,
        user: str,
        *,
        model: str,
        reasoning_effort: str,
    ) -> dict:
        """Return a parsed answer, reusing a saved one when possible.

        Order of work:

        1. A saved ``success`` or ``empty`` answer is returned. No call.
        2. A saved ``parse_failed`` answer is parsed again from its raw text.
           If that works, the fixed answer is saved. No call.
        3. Otherwise the model is called. The raw text is saved first, then
           parsed. A call error is saved as ``request_failed`` and re-raised.
        """
        from rsrs.linkkg.caller import _parse_json_content

        ctx = self._ctx
        key = request_key(
            stage=ctx["stage"],
            source_content=user,
            step_number=ctx["step_number"],
            selection_fingerprint=ctx["selection_fingerprint"],
            rendered_prompt=system,
            model=model,
            settings={"reasoning_effort": reasoning_effort},
            memory_version=ctx["memory_version"],
        )
        self.last_key = key
        base = StoredResponse(
            request_key=key,
            stage=ctx["stage"],
            status=STATUS_REQUEST_FAILED,
            document_id=ctx["document_id"],
            chunk_id=ctx["chunk_id"],
            entity_category=ctx["entity_category"],
            model=model,
            memory_version=ctx["memory_version"],
            step_number=ctx["step_number"],
        )

        saved = self.store.get(key)
        if saved is not None and saved.status in REUSABLE_STATUSES:
            self.stats.reused += 1
            self.last_status = saved.status
            return _parse_json_content(saved.raw_text) if saved.raw_text else {}
        if saved is not None and saved.status == STATUS_PARSE_FAILED and saved.raw_text:
            status, parsed, error = classify_response(saved.raw_text, _parse_json_content)
            if parsed is not None:
                self.store.put(replace(saved, status=status, error="", created_at=_utc_now()))
                self.stats.reparsed += 1
                self.last_status = status
                return parsed

        started = time.monotonic()
        try:
            raw = self._call_raw(system, user, model, reasoning_effort)
        except Exception as exc:
            self.stats.request_failed += 1
            self.store.put(
                replace(base, error=f"{type(exc).__name__}: {exc}", created_at=_utc_now())
            )
            self.last_status = STATUS_REQUEST_FAILED
            raise
        elapsed = raw.elapsed_seconds or (time.monotonic() - started)
        self.stats.calls += 1
        self.stats.elapsed_seconds += elapsed
        usage = dict(raw.usage or {})
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        self.stats.prompt_tokens += int(prompt_tokens or 0)
        self.stats.completion_tokens += int(completion_tokens or 0)
        with_raw = replace(
            base,
            raw_text=raw.text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            elapsed_seconds=elapsed,
        )
        # Save the raw answer before parsing, so a parse error loses nothing.
        self.store.put(replace(with_raw, status=STATUS_PARSE_FAILED, created_at=_utc_now()))
        status, parsed, error = classify_response(raw.text, _parse_json_content)
        self.last_status = status
        if parsed is None:
            self.stats.parse_failed += 1
            self.store.put(
                replace(with_raw, status=STATUS_PARSE_FAILED, error=error, created_at=_utc_now())
            )
            raise ValueError(error)
        self.store.put(replace(with_raw, status=status, created_at=_utc_now()))
        return parsed

    def _call_raw(
        self, system: str, user: str, model: str, reasoning_effort: str
    ) -> RawResult:
        complete_raw = getattr(self.inner, "complete_raw", None)
        if complete_raw is not None:
            return complete_raw(
                system, user, model=model, reasoning_effort=reasoning_effort
            )
        parsed = self.inner.complete_json(
            system, user, model=model, reasoning_effort=reasoning_effort
        )
        return RawResult(text=json.dumps(parsed, ensure_ascii=False))


# ---------------------------------------------------------------------------
# Completion tracking
# ---------------------------------------------------------------------------


def completion_version_key(*parts: str) -> str:
    """Return a short key that names one version of a stage's inputs.

    Takes strings such as the ontology fingerprint, prompt fingerprints,
    model, and input version. A change to any part gives a new key, so an
    old completion row no longer counts.
    """
    material = "|".join(parts)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def completion_row(
    *,
    document_id: str,
    stage: str,
    version_key: str,
    expected_units: int,
    done_units: int,
    created_at: Optional[datetime] = None,
) -> dict:
    """Build a ``silver_linkkg_completion`` row.

    A unit is one required request (stage A) or one required chunk (stage B).
    ``status`` is ``complete`` only when done equals expected.
    """
    return {
        "document_id": document_id,
        "stage": stage,
        "version_key": version_key,
        "expected_units": int(expected_units),
        "done_units": int(done_units),
        "status": "complete" if done_units >= expected_units else "incomplete",
        "created_at": created_at or _utc_now(),
    }


def completion_write_schema() -> Any:
    """Return the Spark schema for ``silver_linkkg_completion``."""
    from pyspark.sql import types as T

    return T.StructType(
        [
            T.StructField("document_id", T.StringType(), True),
            T.StructField("stage", T.StringType(), True),
            T.StructField("version_key", T.StringType(), True),
            T.StructField("expected_units", T.IntegerType(), True),
            T.StructField("done_units", T.IntegerType(), True),
            T.StructField("status", T.StringType(), True),
            T.StructField("created_at", T.TimestampType(), True),
        ]
    )


def is_stage_complete(
    rows: Iterable[Mapping[str, Any]],
    *,
    document_id: str,
    stage: str,
    version_key: str,
) -> bool:
    """Return True when the newest completion row says the stage is done.

    Takes completion rows (dicts). Looks for the newest row for the
    document, stage, and version key. Rows for other versions are ignored,
    so a changed prompt or ontology makes the stage pending again.
    """
    matching = [
        r
        for r in rows
        if r.get("document_id") == document_id
        and r.get("stage") == stage
        and r.get("version_key") == version_key
    ]
    if not matching:
        return False
    newest = max(matching, key=lambda r: r.get("created_at") or datetime.min.replace(tzinfo=timezone.utc))
    return newest.get("status") == "complete" and int(newest.get("expected_units") or 0) <= int(newest.get("done_units") or 0)


def units_ready(statuses: Mapping[str, Optional[str]]) -> tuple[bool, list[str]]:
    """Check whether every required unit has a usable answer.

    Takes ``{unit_key: status or None}``. Returns ``(ready, missing_keys)``.
    A unit is ready when its status is ``success`` or ``empty``. A missing,
    ``parse_failed``, or ``request_failed`` unit blocks publishing.
    """
    missing = [k for k, s in statuses.items() if s not in REUSABLE_STATUSES]
    return (not missing), missing


def record_completion(spark: Any, table_fqn: str, row: Mapping[str, Any]) -> None:
    """Replace the completion row for one document and stage.

    Takes a Spark session, the completion table name, and a row from
    :func:`completion_row`. The write replaces only rows with the same
    ``document_id`` and ``stage``, using Delta ``replaceWhere``. If that
    fails, it deletes those rows and appends the new one.
    """
    doc = str(row["document_id"]).replace("'", "")
    stage = str(row["stage"]).replace("'", "")
    predicate = f"`document_id` = '{doc}' AND `stage` = '{stage}'"
    df = spark.createDataFrame([dict(row)], schema=completion_write_schema())
    try:
        (
            df.write.format("delta")
            .mode("overwrite")
            .option("replaceWhere", predicate)
            .saveAsTable(table_fqn)
        )
    except Exception as exc:  # noqa: BLE001 - fall back on any write error
        print(
            f"replaceWhere failed for {table_fqn} ({type(exc).__name__}); "
            "falling back to delete then append"
        )
        spark.sql(f"DELETE FROM {table_fqn} WHERE {predicate}")
        df.write.format("delta").mode("append").saveAsTable(table_fqn)
