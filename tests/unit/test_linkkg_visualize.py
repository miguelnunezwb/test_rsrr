"""Unit tests for LINK-KG visualization helpers and the 06e notebook."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import nbformat
import pytest

from rsrs.linkkg.visualize import (
    HARD_MAX_EDGES,
    append_graph_page_sections,
    build_isolates_table_html,
    build_legend_html,
    clamp_max_edges,
    collect_entity_ids,
    degree_sizes,
    edge_tooltip,
    empty_graph_message,
    enable_html_tooltips,
    group_color_map,
    node_group,
    node_label,
    node_tooltip,
    chunked_document_ids_without_gold,
    gold_document_ids_to_render,
    parse_save_html_flag,
    pyvis_options_json,
    show_graph_html,
    split_accepted_ids,
    split_connected_and_isolates,
    summarize_selection,
    write_local_graph_html,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK_PATH = (
    REPO_ROOT / "notebooks" / "40_linkkg" / "06e_visualize_knowledge_graph.ipynb"
)

FORBIDDEN_NOTEBOOK_PATTERNS = [
    r"\.write\b",
    r"saveAsTable\b",
    r"CREATE\s+TABLE",
    r"ALTER\s+TABLE",
    r"INSERT\s+INTO",
    r"MERGE\s+INTO",
    r"DELETE\s+FROM",
    r"DROP\s+TABLE",
    r"complete_json\b",
    r"run_ai_query_json_column\b",
    r"ServingCaller\s*\(",
]


def test_clamp_max_edges_respects_hard_max() -> None:
    value, note = clamp_max_edges("900")
    assert value == HARD_MAX_EDGES
    assert note is None


def test_clamp_max_edges_floors_at_one() -> None:
    value, note = clamp_max_edges("0")
    assert value == 1
    assert note is None


def test_clamp_max_edges_invalid_falls_back() -> None:
    value, note = clamp_max_edges("abc")
    assert value == 300
    assert note is not None
    assert "Invalid" in note


def test_split_accepted_without_status_column() -> None:
    rows = [
        {"subject_entity_id": "a", "object_entity_id": "b", "predicate": "funds"},
    ]
    accepted, excluded, present = split_accepted_ids(rows, columns=["predicate"])
    assert present is False
    assert accepted == rows
    assert excluded == []


def test_split_accepted_keeps_only_accepted() -> None:
    rows = [
        {"status": "accepted", "predicate": "funds"},
        {"status": "proposed", "predicate": "oversees"},
        {"status": None, "predicate": "owns"},
    ]
    columns = ["status", "predicate"]
    accepted, excluded, present = split_accepted_ids(rows, columns=columns)
    assert present is True
    assert [r["predicate"] for r in accepted] == ["funds"]
    assert [r["predicate"] for r in excluded] == ["oversees", "owns"]


def test_collect_entity_ids_sorted_unique() -> None:
    edges = [
        {"subject_entity_id": "b", "object_entity_id": "a"},
        {"subject_entity_id": "a", "object_entity_id": "c"},
        {"subject_entity_id": None, "object_entity_id": "  "},
    ]
    assert collect_entity_ids(edges) == ["a", "b", "c"]


def test_collect_entity_ids_empty() -> None:
    assert collect_entity_ids([]) == []


def test_degree_sizes_scale_with_degree() -> None:
    edges = [
        {"subject_entity_id": "a", "object_entity_id": "b"},
        {"subject_entity_id": "a", "object_entity_id": "c"},
    ]
    sizes = degree_sizes(edges, base_size=10, scale=4)
    assert sizes["a"] == 18
    assert sizes["b"] == 14
    assert sizes["c"] == 14


def test_node_group_prefers_schema_category() -> None:
    entity = {"schema_category": "1. Institutional Actors", "entity_type": "actor"}
    assert node_group(entity, columns=["schema_category", "entity_type"]) == (
        "1. Institutional Actors"
    )


def test_node_group_falls_back_to_entity_type() -> None:
    entity = {"entity_type": "location"}
    assert node_group(entity, columns=["entity_type"]) == "location"


def test_node_label_uses_canonical_name() -> None:
    assert node_label({"canonical_name": "Ministry", "entity_id": "e1"}) == "Ministry"


def test_tooltips_escape_html() -> None:
    entity = {
        "canonical_name": "<script>x</script>",
        "entity_id": "e1",
        "description": "A & B",
    }
    tip = node_tooltip(
        entity,
        columns=["canonical_name", "entity_id", "description"],
    )
    assert "<script>" not in tip
    assert "&lt;script&gt;" in tip
    assert "A &amp; B" in tip

    edge = {
        "predicate": "funds",
        "excerpt": '<img src=x onerror="alert(1)">',
        "confidence": 0.9,
    }
    edge_tip = edge_tooltip(
        edge,
        columns=["predicate", "excerpt", "confidence"],
    )
    assert "<img" not in edge_tip
    assert "&lt;img" in edge_tip
    assert "0.9" in edge_tip


def test_tooltips_skip_missing_columns() -> None:
    tip = node_tooltip(
        {"canonical_name": "X", "country": "FR"},
        columns=["canonical_name"],
    )
    assert "Name" in tip
    assert "Country" not in tip


def test_empty_graph_message_mentions_accepted_filter() -> None:
    msg = empty_graph_message(
        document_id="doc-1",
        seed_entity_id="",
        status_column_present=True,
        excluded_count=12,
    )
    assert "No relationships to render" in msg
    assert "doc-1" in msg
    assert "accepted" in msg
    assert "12" in msg


def test_summarize_selection_reports_limit() -> None:
    text = summarize_selection(
        document_id="",
        seed_entity_id="ent-1",
        node_count=4,
        edge_count=3,
        max_edges=300,
        edge_limit_reached=True,
        excluded_count=9,
        status_column_present=True,
    )
    assert "ent-1" in text
    assert "Rendered nodes   : 4" in text
    assert "Edge limit hit   : True" in text
    assert "Excluded (non-accepted) : 9" in text


def test_parse_save_html_flag() -> None:
    assert parse_save_html_flag("true") is True
    assert parse_save_html_flag("FALSE") is False
    assert parse_save_html_flag("") is False


def test_notebook_is_well_formed_and_safe() -> None:
    assert NOTEBOOK_PATH.is_file()
    nb = nbformat.read(NOTEBOOK_PATH, as_version=4)
    nbformat.validate(nb)

    sources: list[str] = []
    for cell in nb.cells:
        if cell.cell_type != "code":
            continue
        source = cell.source
        sources.append(source)
        # Skip Databricks magic lines for AST parsing.
        py_lines = [
            line
            for line in source.splitlines()
            if not line.lstrip().startswith("%")
        ]
        py_src = "\n".join(py_lines).strip()
        if not py_src:
            continue
        ast.parse(py_src)

    joined = "\n".join(sources)
    for pattern in FORBIDDEN_NOTEBOOK_PATTERNS:
        assert re.search(pattern, joined, flags=re.IGNORECASE) is None, pattern

    assert "pyvis==0.3.2" in joined
    assert "TABLE_GOLD_KG_ENTITIES" in joined
    assert "TABLE_GOLD_KG_RELATIONSHIPS" in joined
    assert "TABLE_SILVER_LINKKG_MEMORY" in joined
    assert "show_graph_html" in joined
    assert "memory_ids" in joined
    assert "split_connected_and_isolates" in joined
    assert "enable_html_tooltips" in joined
    assert "build_legend_html" in joined
    assert "build_isolates_table_html" in joined
    assert "max(1, min(" in joined or "clamp_max_edges" in joined
    assert "STEP1_AUTHORING_ONLY" in joined
    assert "STEP1_AUTHORING_ONLY: bool = False" in joined
    assert "status" in joined
    assert "accepted" in joined


def test_split_connected_and_isolates() -> None:
    nodes = [
        {"entity_id": "a", "canonical_name": "A"},
        {"entity_id": "b", "canonical_name": "B"},
        {"entity_id": "c", "canonical_name": "C"},
    ]
    edges = [{"subject_entity_id": "a", "object_entity_id": "b"}]
    connected, isolates = split_connected_and_isolates(nodes, edges)
    assert [n["entity_id"] for n in connected] == ["a", "b"]
    assert [n["entity_id"] for n in isolates] == ["c"]


def test_split_connected_all_isolates_when_no_edges() -> None:
    nodes = [{"entity_id": "x", "canonical_name": "X"}]
    connected, isolates = split_connected_and_isolates(nodes, [])
    assert connected == []
    assert [n["entity_id"] for n in isolates] == ["x"]


def test_group_color_map_stable_sorted() -> None:
    colors = group_color_map(["B", "A", "B"])
    assert list(colors) == ["A", "B"]
    colors_again = group_color_map(["B", "A"])
    assert colors == colors_again


def test_pyvis_options_json_includes_group_colors() -> None:
    options = pyvis_options_json({"Actors": "#4e79a7"})
    assert '"groups"' in options
    assert "#4e79a7" in options
    assert "Actors" in options


def test_build_legend_html_escapes_and_swatches() -> None:
    html = build_legend_html({"A <b>": "#4e79a7"})
    assert "Legend" in html
    assert "#4e79a7" in html
    assert "A &lt;b&gt;" in html
    assert build_legend_html({}) == ""


def test_build_isolates_table_html_sorted_and_escaped() -> None:
    rows = [
        {"canonical_name": "Zebra", "entity_id": "z"},
        {"canonical_name": "<img>", "entity_id": "i"},
    ]
    html = build_isolates_table_html(rows)
    assert "Nodes with no edges" in html
    assert "&lt;img&gt;" in html
    assert "<img>" not in html
    assert html.index("&lt;img&gt;") < html.index("Zebra")
    assert build_isolates_table_html([]) == ""


def test_enable_html_tooltips_wraps_datasets() -> None:
    raw = """
<html><head></head><body>
<script>
function drawGraph() {
  nodes = new vis.DataSet([{"id": 1, "title": "<b>Name</b>: A"}]);
  edges = new vis.DataSet([{"from": 1, "to": 2, "title": "<b>P</b>: funds"}]);
  network = new vis.Network(container, data, options);
}
</script>
</body></html>
"""
    patched = enable_html_tooltips(raw)
    assert "function htmlTitle(" in patched
    assert "withHtmlTitles(" in patched
    assert "nodes = new vis.DataSet(withHtmlTitles(" in patched
    assert "edges = new vis.DataSet(withHtmlTitles(" in patched
    assert ".vis-tooltip" in patched
    # Idempotent.
    twice = enable_html_tooltips(patched)
    assert twice.count("function htmlTitle(") == 1
    assert twice.count("withHtmlTitles(") == patched.count("withHtmlTitles(")


def test_append_graph_page_sections_before_body_end() -> None:
    html = "<html><body><div id='mynetwork'></div></body></html>"
    out = append_graph_page_sections(
        html,
        legend_html="<div class='rsrs-graph-legend'>L</div>",
        isolates_html="<div class='rsrs-graph-isolates'>I</div>",
    )
    assert "rsrs-graph-below" in out
    assert "clear:both" in out
    assert out.index("rsrs-graph-legend") < out.index("rsrs-graph-isolates")
    assert out.index("rsrs-graph-below") < out.lower().index("</body>")
    assert append_graph_page_sections(html) == html


def test_show_graph_html_writes_preview_and_uses_display_html(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABRICKS_RUNTIME_VERSION", "15.4")
    seen: list[str] = []
    preview = tmp_path / "graph.html"
    renderer = show_graph_html(
        "<html><body>graph</body></html>",
        preview_path=preview,
        display_html_fn=seen.append,
    )
    assert renderer == "displayHTML"
    assert preview.read_text(encoding="utf-8") == "<html><body>graph</body></html>"
    assert seen == ["<html><body>graph</body></html>"]


def test_show_graph_html_falls_back_when_ipython_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABRICKS_RUNTIME_VERSION", raising=False)
    import builtins

    real_import = builtins.__import__

    def _block_ipython(name: str, *args: object, **kwargs: object):
        if name == "IPython" or name.startswith("IPython."):
            raise ImportError("blocked")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_ipython)
    seen: list[str] = []
    preview = tmp_path / "local_graph.html"
    renderer = show_graph_html(
        "<html><body>local</body></html>",
        preview_path=preview,
        display_html_fn=seen.append,
    )
    assert renderer == "displayHTML"
    assert preview.is_file()
    assert seen == ["<html><body>local</body></html>"]


def test_chunked_document_ids_without_gold_are_sorted() -> None:
    missing = chunked_document_ids_without_gold(["c", "a", "b", "a"], ["b", "d"])
    assert missing == ["a", "c"]


def test_gold_document_ids_to_render_blank_means_every_gold_id() -> None:
    assert gold_document_ids_to_render(["b", "a", "b"], "") == ["a", "b"]


def test_gold_document_ids_to_render_skips_id_without_rows() -> None:
    assert gold_document_ids_to_render(["a"], "missing") == []
    assert gold_document_ids_to_render(["a", "b"], "b") == ["b"]


def test_write_local_graph_html_creates_and_overwrites(tmp_path: Path) -> None:
    first = write_local_graph_html("<html>one</html>", tmp_path, "doc1")
    assert first == tmp_path / ".local_data/linkkg_graphs/doc1.html"
    assert first.read_text(encoding="utf-8") == "<html>one</html>"
    second = write_local_graph_html("<html>two</html>", tmp_path, "doc1")
    assert second == first
    assert second.read_text(encoding="utf-8") == "<html>two</html>"


def test_notebook_mentions_bounded_read_only_purpose() -> None:
    nb = nbformat.read(NOTEBOOK_PATH, as_version=4)
    markdown = "\n".join(
        cell.source for cell in nb.cells if cell.cell_type == "markdown"
    )
    assert "read-only" in markdown.lower() or "inspection" in markdown.lower()
    assert "MAX_EDGES" in markdown
    sources = "\n".join(cell.source for cell in nb.cells)
    assert ".local_data/linkkg_graphs" in sources
    code = "\n".join(
        cell.source for cell in nb.cells if cell.cell_type == "code"
    )
    assert "knowledge_graph.html" not in code
