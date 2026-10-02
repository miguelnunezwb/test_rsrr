"""Helpers for bounded LINK-KG graph visualization.

Pure Python helpers for edge caps, status splits, HTML-escaped tooltips,
node groups, degree-based sizes, legends, and isolate tables.
The notebook owns Spark and Pyvis.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from collections.abc import Callable
from html import escape
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

HARD_MAX_EDGES = 500
DEFAULT_MAX_EDGES = 300
ACCEPTED_STATUS = "accepted"

# Fixed palette for vis.js group colors. Sorted group names map in order.
GROUP_COLOR_PALETTE = (
    "#4e79a7",
    "#f28e2b",
    "#e15759",
    "#76b7b2",
    "#59a14f",
    "#edc948",
    "#b07aa1",
    "#ff9da7",
    "#9c755f",
    "#bab0ac",
    "#1f77b4",
    "#ff7f0e",
    "#2ca02c",
    "#d62728",
    "#9467bd",
    "#8c564b",
    "#e377c2",
    "#7f7f7f",
    "#bcbd22",
    "#17becf",
)

NODE_TOOLTIP_FIELDS = (
    ("canonical_name", "Name"),
    ("entity_type", "Type"),
    ("schema_category", "Category"),
    ("entity_id", "Entity ID"),
    ("status", "Status"),
    ("country", "Country"),
    ("description", "Description"),
)

EDGE_TOOLTIP_FIELDS = (
    ("predicate", "Predicate"),
    ("document_id", "Document ID"),
    ("source_chunk_id", "Source chunk"),
    ("excerpt", "Excerpt"),
    ("confidence", "Confidence"),
    ("status", "Status"),
)


def clamp_max_edges(
    requested: Any,
    *,
    default: int = DEFAULT_MAX_EDGES,
    hard_max: int = HARD_MAX_EDGES,
) -> tuple[int, Optional[str]]:
    """Clamp a requested edge limit into ``[1, hard_max]``.

    Takes a widget value. Returns ``(max_edges, note)``.
    ``note`` explains a fallback when the value is not a valid integer.
    """
    try:
        value = int(requested)
    except (TypeError, ValueError):
        return default, f"Invalid MAX_EDGES={requested!r}; using default {default}."
    clamped = max(1, min(value, hard_max))
    return clamped, None


def has_column(columns: Sequence[str], name: str) -> bool:
    """Return True when *name* is present in *columns*."""
    return name in columns


def split_accepted_ids(
    rows: Sequence[Mapping[str, Any]],
    *,
    columns: Sequence[str],
    status_field: str = "status",
    accepted_status: str = ACCEPTED_STATUS,
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]], bool]:
    """Split rows into accepted graph edges and excluded rows.

    When *status* is absent from *columns*, all rows are accepted and the
    excluded list is empty. Returns
    ``(accepted_rows, excluded_rows, status_column_present)``.
    """
    if not has_column(columns, status_field):
        return list(rows), [], False

    accepted: list[Mapping[str, Any]] = []
    excluded: list[Mapping[str, Any]] = []
    for row in rows:
        if row.get(status_field) == accepted_status:
            accepted.append(row)
        else:
            excluded.append(row)
    return accepted, excluded, True


def collect_entity_ids(
    edge_rows: Sequence[Mapping[str, Any]],
    *,
    subject_field: str = "subject_entity_id",
    object_field: str = "object_entity_id",
) -> list[str]:
    """Return sorted unique non-null subject and object entity ids."""
    ids: set[str] = set()
    for edge in edge_rows:
        for field in (subject_field, object_field):
            value = edge.get(field)
            if value is None:
                continue
            text = str(value).strip()
            if text:
                ids.add(text)
    return sorted(ids)


def degree_sizes(
    edge_rows: Sequence[Mapping[str, Any]],
    *,
    subject_field: str = "subject_entity_id",
    object_field: str = "object_entity_id",
    base_size: int = 10,
    scale: int = 4,
    max_size: int = 40,
) -> dict[str, int]:
    """Compute node sizes from undirected degree inside the drawn edge set."""
    counts: Counter[str] = Counter()
    for edge in edge_rows:
        for field in (subject_field, object_field):
            value = edge.get(field)
            if value is None:
                continue
            text = str(value).strip()
            if text:
                counts[text] += 1
    return {
        entity_id: min(max_size, base_size + scale * degree)
        for entity_id, degree in counts.items()
    }


def split_connected_and_isolates(
    node_rows: Sequence[Mapping[str, Any]],
    edge_rows: Sequence[Mapping[str, Any]],
    *,
    entity_id_field: str = "entity_id",
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    """Split entity rows into nodes with edges and nodes without edges.

    A node is connected when its id appears in ``degree_sizes(edge_rows)``.
    Returns ``(connected_rows, isolate_rows)``.
    """
    connected_ids = set(degree_sizes(edge_rows))
    connected: list[Mapping[str, Any]] = []
    isolates: list[Mapping[str, Any]] = []
    for row in node_rows:
        entity_id = str(row.get(entity_id_field) or "").strip()
        if entity_id and entity_id in connected_ids:
            connected.append(row)
        else:
            isolates.append(row)
    return connected, isolates


def group_color_map(
    group_names: Sequence[str],
    *,
    palette: Sequence[str] = GROUP_COLOR_PALETTE,
) -> dict[str, str]:
    """Map sorted unique group names to fixed palette colors."""
    unique = sorted({str(name) for name in group_names if str(name).strip()})
    if not palette:
        return {name: "#999999" for name in unique}
    return {
        name: palette[index % len(palette)] for index, name in enumerate(unique)
    }


def node_group(
    entity: Mapping[str, Any],
    *,
    columns: Sequence[str],
) -> str:
    """Pick a group label from ``schema_category`` or ``entity_type``."""
    if has_column(columns, "schema_category"):
        value = entity.get("schema_category")
        if value is not None and str(value).strip():
            return str(value)
    if has_column(columns, "entity_type"):
        value = entity.get("entity_type")
        if value is not None and str(value).strip():
            return str(value)
    return "unknown"


def _format_tooltip_value(value: Any) -> str:
    if value is None:
        return ""
    return escape(str(value))


def build_tooltip(
    row: Mapping[str, Any],
    fields: Sequence[tuple[str, str]],
    *,
    columns: Sequence[str],
) -> str:
    """Build an HTML tooltip from present columns.

    Every database value is HTML-escaped. Missing columns are skipped.
    """
    parts: list[str] = []
    for field, label in fields:
        if not has_column(columns, field):
            continue
        value = row.get(field)
        if value is None:
            continue
        text = str(value).strip() if not isinstance(value, (int, float)) else str(value)
        if text == "":
            continue
        parts.append(f"<b>{escape(label)}</b>: {_format_tooltip_value(value)}")
    return "<br>".join(parts)


def node_tooltip(
    entity: Mapping[str, Any],
    *,
    columns: Sequence[str],
) -> str:
    """Build an escaped HTML tooltip for an entity node."""
    return build_tooltip(entity, NODE_TOOLTIP_FIELDS, columns=columns)


def edge_tooltip(
    edge: Mapping[str, Any],
    *,
    columns: Sequence[str],
) -> str:
    """Build an escaped HTML tooltip for a relationship edge."""
    return build_tooltip(edge, EDGE_TOOLTIP_FIELDS, columns=columns)


def node_label(entity: Mapping[str, Any]) -> str:
    """Return the display label for a node."""
    name = entity.get("canonical_name")
    if name is not None and str(name).strip():
        return str(name)
    entity_id = entity.get("entity_id")
    if entity_id is not None and str(entity_id).strip():
        return str(entity_id)
    return "unknown"


def edge_label(edge: Mapping[str, Any]) -> str:
    """Return the display label for an edge."""
    predicate = edge.get("predicate")
    if predicate is None:
        return ""
    return str(predicate)


def on_databricks_runtime() -> bool:
    """Return True when the process runs inside a Databricks runtime."""
    return bool(os.environ.get("DATABRICKS_RUNTIME_VERSION"))


def show_graph_html(
    html: str,
    *,
    preview_path: Path | str,
    height: int = 820,
    display_html_fn: Callable[[str], Any] | None = None,
) -> str:
    """Show interactive graph HTML in the active notebook kernel.

    Writes *html* to *preview_path* first. On Databricks, prefers
    ``displayHTML``. Elsewhere, prefers an IPython ``IFrame`` so embedded
    scripts can run in local Jupyter and Cursor. Falls back to
    ``IPython.display.HTML``, then ``displayHTML``.

    Returns the renderer name used: ``displayHTML``, ``iframe``,
    ``ipython_html``, or ``none``.
    """
    path = Path(preview_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")

    def _try_display_html() -> bool:
        if display_html_fn is None:
            return False
        display_html_fn(html)
        return True

    def _try_iframe() -> bool:
        from IPython.display import IFrame, display as ipy_display

        ipy_display(IFrame(src=path.resolve().as_uri(), width="100%", height=height))
        return True

    def _try_ipython_html() -> bool:
        from IPython.display import HTML, display as ipy_display

        ipy_display(HTML(html))
        return True

    if on_databricks_runtime():
        order = (
            ("displayHTML", _try_display_html),
            ("ipython_html", _try_ipython_html),
            ("iframe", _try_iframe),
        )
    else:
        # Prefer inline HTML locally. Cursor / VS Code notebooks often block
        # file:// IFrames and collapse that output to a blank ".." stub.
        order = (
            ("ipython_html", _try_ipython_html),
            ("iframe", _try_iframe),
            ("displayHTML", _try_display_html),
        )

    for name, attempt in order:
        try:
            if attempt():
                return name
        except Exception:
            continue
    return "none"


def parse_save_html_flag(raw: Any) -> bool:
    """Parse a SAVE_HTML widget value. Default is False."""
    if raw is None:
        return False
    text = str(raw).strip().lower()
    return text in {"1", "true", "yes", "y", "on"}


def summarize_selection(
    *,
    document_id: str,
    seed_entity_id: str,
    node_count: int,
    edge_count: int,
    max_edges: int,
    edge_limit_reached: bool,
    excluded_count: int,
    status_column_present: bool,
) -> str:
    """Return a short human-readable selection summary."""
    doc = document_id.strip() or "(all documents)"
    seed = seed_entity_id.strip() or "(all entities)"
    lines = [
        f"Document filter   : {doc}",
        f"Seed entity      : {seed}",
        f"Rendered nodes   : {node_count}",
        f"Rendered edges   : {edge_count}",
        f"MAX_EDGES        : {max_edges}",
        f"Edge limit hit   : {edge_limit_reached}",
    ]
    if status_column_present:
        lines.append(f"Excluded (non-accepted) : {excluded_count}")
    else:
        lines.append("Excluded table   : skipped (no status column)")
    return "\n".join(lines)


def empty_graph_message(
    *,
    document_id: str,
    seed_entity_id: str,
    status_column_present: bool,
    excluded_count: int,
) -> str:
    """Return a clear message when no relationships are drawn."""
    parts = ["No relationships to render."]
    if document_id.strip():
        parts.append(f"Document filter: {document_id.strip()}.")
    if seed_entity_id.strip():
        parts.append(f"Seed entity: {seed_entity_id.strip()}.")
    if status_column_present:
        parts.append("Graph shows only status=accepted.")
        parts.append(f"Excluded non-accepted rows: {excluded_count}.")
    else:
        parts.append("Check filters and whether gold_kg_relationships has rows.")
    return " ".join(parts)


def pyvis_options_json(
    groups: Mapping[str, str] | None = None,
) -> str:
    """Return vis.js options for hover, zoom, keyboard, physics, and groups.

    When *groups* maps group names to hex colors, those colors are written into
    the vis ``groups`` option so the canvas and legend share the same palette.
    """
    options: dict[str, Any] = {
        "interaction": {
            "hover": True,
            "zoomView": True,
            "dragView": True,
            "navigationButtons": True,
            "keyboard": {
                "enabled": True,
                "bindToWindow": False,
            },
            "tooltipDelay": 120,
        },
        "physics": {
            "enabled": True,
            "solver": "forceAtlas2Based",
            "forceAtlas2Based": {
                "gravitationalConstant": -50,
                "centralGravity": 0.01,
                "springLength": 100,
                "springConstant": 0.08,
            },
            "stabilization": {
                "enabled": True,
                "iterations": 150,
            },
        },
        "edges": {
            "arrows": {
                "to": {
                    "enabled": True,
                    "scaleFactor": 0.6,
                }
            },
            "smooth": {
                "enabled": True,
                "type": "dynamic",
            },
        },
    }
    if groups:
        options["groups"] = {
            name: {"color": {"background": color, "border": color}}
            for name, color in groups.items()
        }
    return json.dumps(options, indent=2)


def build_legend_html(group_colors: Mapping[str, str]) -> str:
    """Build an HTML legend of group name to color swatch.

    Returns an empty string when *group_colors* is empty.
    """
    if not group_colors:
        return ""
    items: list[str] = []
    for name in sorted(group_colors):
        color = group_colors[name]
        items.append(
            "<li style=\"display:flex;align-items:center;margin:4px 0;\">"
            f'<span style="display:inline-block;width:14px;height:14px;'
            f"border-radius:50%;background:{escape(color)};"
            f'margin-right:8px;border:1px solid #666;"></span>'
            f"<span>{escape(name)}</span>"
            "</li>"
        )
    return (
        '<div class="rsrs-graph-legend" style="margin:12px 0;">'
        "<h3 style=\"margin:0 0 8px 0;font-size:16px;\">Legend</h3>"
        '<ul style="list-style:none;padding:0;margin:0;">'
        + "".join(items)
        + "</ul></div>"
    )


def build_isolates_table_html(
    isolate_rows: Sequence[Mapping[str, Any]],
) -> str:
    """Build a one-column HTML table of nodes with no edges.

    Names come from ``node_label``. Rows are sorted by name.
    Returns an empty string when *isolate_rows* is empty.
    """
    if not isolate_rows:
        return ""
    names = sorted(node_label(row) for row in isolate_rows)
    rows = "".join(
        f"<tr><td style=\"padding:4px 8px;border:1px solid #ddd;\">"
        f"{escape(name)}</td></tr>"
        for name in names
    )
    return (
        '<div class="rsrs-graph-isolates" style="margin:12px 0;">'
        '<h3 style="margin:0 0 8px 0;font-size:16px;">'
        "Nodes with no edges</h3>"
        '<table style="border-collapse:collapse;width:100%;max-width:480px;">'
        "<thead><tr>"
        '<th style="text-align:left;padding:4px 8px;border:1px solid #ddd;'
        'background:#f5f5f5;">Name</th>'
        "</tr></thead>"
        f"<tbody>{rows}</tbody></table></div>"
    )


_HTML_TITLE_JS = """
function htmlTitle(html) {
  var el = document.createElement("div");
  el.innerHTML = html;
  return el;
}
function withHtmlTitles(items) {
  for (var i = 0; i < items.length; i++) {
    if (items[i].title) {
      items[i].title = htmlTitle(items[i].title);
    }
  }
  return items;
}
""".strip()

_TOOLTIP_CSS = """
.vis-tooltip {
  white-space: normal !important;
  max-width: 360px;
  z-index: 50;
}
""".strip()

_DATASET_LINE_RE = re.compile(
    r"((?:nodes|edges)\s*=\s*new\s+vis\.DataSet\()(.*?)(\)\s*;)",
    flags=re.DOTALL,
)


def enable_html_tooltips(html: str) -> str:
    """Patch Pyvis HTML so node and edge titles render as HTML.

    Vis-network 9 treats a string title as plain text. This inserts an
    ``htmlTitle`` helper and wraps DataSet payloads with ``withHtmlTitles``
    before creation. Also adds ``.vis-tooltip`` CSS for wrapping and stacking.
    """
    if "function htmlTitle(" not in html:
        marker = "function drawGraph()"
        if marker in html:
            html = html.replace(
                marker,
                _HTML_TITLE_JS + "\n\n" + marker,
                1,
            )
        else:
            html = html.replace(
                "</head>",
                f"<script>{_HTML_TITLE_JS}</script></head>",
                1,
            )

    if ".vis-tooltip" not in html:
        html = html.replace(
            "</head>",
            f"<style>{_TOOLTIP_CSS}</style></head>",
            1,
        )

    if "DataSet(withHtmlTitles(" not in html:

        def _wrap_dataset(match: re.Match[str]) -> str:
            return f"{match.group(1)}withHtmlTitles({match.group(2)}){match.group(3)}"

        html = _DATASET_LINE_RE.sub(_wrap_dataset, html, count=2)
    return html


def append_graph_page_sections(
    html: str,
    *,
    legend_html: str = "",
    isolates_html: str = "",
) -> str:
    """Insert legend and isolate table under the graph canvas.

    Wraps the blocks in a cleared div so they sit below Pyvis ``#mynetwork``,
    which floats left. Returns *html* unchanged when both sections are empty.
    """
    sections = [s for s in (legend_html, isolates_html) if s]
    if not sections:
        return html
    block = (
        '<div class="rsrs-graph-below" style="clear:both;padding:12px 8px;">'
        + "".join(sections)
        + "</div>"
    )
    lower = html.lower()
    idx = lower.rfind("</body>")
    if idx == -1:
        return html + block
    return html[:idx] + block + html[idx:]


LOCAL_GRAPH_HTML_DIR = ".local_data/linkkg_graphs"


def chunked_document_ids_without_gold(
    chunked_document_ids: Sequence[str],
    gold_document_ids: Sequence[str],
) -> list[str]:
    """Return chunked document ids that have no gold graph rows.

    Takes distinct ids from ``silver_docs_chunked`` and ids that already have
    gold graph rows. Returns a sorted unique list. Those ids should be printed
    and should not get an HTML file.
    """
    gold = {str(doc_id).strip() for doc_id in gold_document_ids if str(doc_id).strip()}
    missing: list[str] = []
    seen: set[str] = set()
    for raw in chunked_document_ids:
        doc_id = str(raw).strip()
        if not doc_id or doc_id in seen:
            continue
        seen.add(doc_id)
        if doc_id not in gold:
            missing.append(doc_id)
    return sorted(missing)


def gold_document_ids_to_render(
    gold_document_ids: Sequence[str],
    document_id: str = "",
) -> list[str]:
    """Return document ids that should get one HTML graph file.

    A blank ``document_id`` means every id that has gold graph rows.
    A set ``document_id`` is returned only when that id has gold rows.
    """
    gold = sorted(
        {
            str(doc_id).strip()
            for doc_id in gold_document_ids
            if str(doc_id).strip()
        }
    )
    chosen = str(document_id or "").strip()
    if not chosen:
        return gold
    if chosen in set(gold):
        return [chosen]
    return []


def local_graph_html_path(repo_root: Path | str, document_id: str) -> Path:
    """Return ``.local_data/linkkg_graphs/{document_id}.html`` under the repo root."""
    doc_id = str(document_id).strip()
    if not doc_id or "/" in doc_id or "\\" in doc_id or doc_id in {".", ".."}:
        raise ValueError("document_id is required for a graph HTML file")
    return Path(repo_root) / LOCAL_GRAPH_HTML_DIR / f"{doc_id}.html"


def write_local_graph_html(html: str, repo_root: Path | str, document_id: str) -> Path:
    """Write one document graph HTML file under the repo.

    Creates ``.local_data/linkkg_graphs`` when it is missing.
    Overwrites an older file for the same document id.
    Returns the path written.
    """
    path = local_graph_html_path(repo_root, document_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    return path
