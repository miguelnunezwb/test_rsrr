"""
make_diagrams.py

Generates three PNG diagrams for the Quarto/Reveal.js presentation.
Outputs go to the images/ subfolder.
"""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch

# ── Color palette ────────────────────────────────────────────────────────────
PROCESS_COLOR  = "#107895"
DATA_COLOR     = "#d0e9f0"
PROCESS_TEXT   = "white"
DATA_TEXT      = "#131516"
ARROW_COLOR    = "#131516"
SUBGRAPH_FILL  = "#eef6f9"
SUBGRAPH_BORDER = "#107895"
FONT_FAMILY    = "DejaVu Sans"

OUT_DIR = os.path.join(os.path.dirname(__file__), "images")
os.makedirs(OUT_DIR, exist_ok=True)


# ── Helpers ───────────────────────────────────────────────────────────────────

def draw_box(ax, cx, cy, w, h, color, text_color, label, fontsize=9, zorder=3):
    """Draw a rounded rectangle centered at (cx, cy) with text."""
    x0 = cx - w / 2
    y0 = cy - h / 2
    box = FancyBboxPatch(
        (x0, y0), w, h,
        boxstyle="round,pad=0,rounding_size=0.12",
        linewidth=1.2,
        edgecolor=SUBGRAPH_BORDER,
        facecolor=color,
        zorder=zorder,
    )
    ax.add_patch(box)
    ax.text(
        cx, cy, label,
        ha="center", va="center",
        color=text_color,
        fontsize=fontsize,
        fontfamily=FONT_FAMILY,
        fontweight="bold",
        multialignment="center",
        zorder=zorder + 1,
    )


def arrow(ax, x1, y1, x2, y2, lw=1.5, mutation_scale=14):
    """Single-segment arrow from (x1,y1) to (x2,y2)."""
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops=dict(
            arrowstyle="->",
            color=ARROW_COLOR,
            lw=lw,
            mutation_scale=mutation_scale,
        ),
        zorder=2,
    )


def elbow_arrow(ax, segments, lw=1.5, mutation_scale=14):
    """
    Draw a multi-segment path with an arrowhead on the last segment.
    segments: list of (x, y) points; the arrow head lands on the last point.
    """
    xs = [p[0] for p in segments]
    ys = [p[1] for p in segments]
    # Draw all segments as a line
    ax.plot(xs, ys, color=ARROW_COLOR, lw=lw, zorder=2, solid_capstyle="round")
    # Arrowhead on the final segment
    ax.annotate(
        "",
        xy=(xs[-1], ys[-1]),
        xytext=(xs[-2], ys[-2]),
        arrowprops=dict(
            arrowstyle="->",
            color=ARROW_COLOR,
            lw=lw,
            mutation_scale=mutation_scale,
        ),
        zorder=2,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Diagram 1 – architecture_overview.png
# ─────────────────────────────────────────────────────────────────────────────

def make_architecture_overview():
    fig, ax = plt.subplots(figsize=(18, 12))
    ax.set_xlim(0, 18)
    ax.set_ylim(0, 12)
    ax.axis("off")
    fig.patch.set_facecolor("white")

    PW, PH = 2.7, 0.90   # process box (wider + taller for larger font)
    DW, DH = 2.7, 0.80   # data box

    # ── Vertical section ─────────────────────────────────────────────────────
    draw_box(ax, 9, 11.4, PW, PH, PROCESS_COLOR, PROCESS_TEXT,
             "Source Docs\n(PDF / DOCX / XLSX)", fontsize=12)
    draw_box(ax, 9, 10.0, PW, PH, PROCESS_COLOR, PROCESS_TEXT,
             "Ingestion\n(parse + metadata)", fontsize=12)
    draw_box(ax, 9, 8.6, PW, PH, PROCESS_COLOR, PROCESS_TEXT,
             "Chunking\n(page_window_v1)", fontsize=12)

    # Source → Ingestion → Chunking
    arrow(ax, 9, 11.4 - PH/2, 9, 10.0 + PH/2)
    arrow(ax, 9, 10.0 - PH/2, 9, 8.6  + PH/2)

    # ── Branches ─────────────────────────────────────────────────────────────
    draw_box(ax, 4.7, 7.1, PW, PH, PROCESS_COLOR, PROCESS_TEXT,
             "LINK-KG\n(Stages A / B / C / Graph)", fontsize=11)
    draw_box(ax, 13.3, 7.1, PW, PH, PROCESS_COLOR, PROCESS_TEXT,
             "Vector Index\n(embedding)", fontsize=12)

    # Chunking → LINK-KG
    arrow(ax, 9 - PW/2, 8.6 - PH/2, 4.7 + PW/2, 7.1 + PH/2)
    # Chunking → Vector Index
    arrow(ax, 9 + PW/2, 8.6 - PH/2, 13.3 - PW/2, 7.1 + PH/2)

    # ── Graph Expansion ───────────────────────────────────────────────────────
    draw_box(ax, 4.7, 5.6, PW, PH, PROCESS_COLOR, PROCESS_TEXT,
             "Graph Expansion", fontsize=12)
    arrow(ax, 4.7, 7.1 - PH/2, 4.7, 5.6 + PH/2)

    # ── Retrieval ─────────────────────────────────────────────────────────────
    draw_box(ax, 9.0, 4.5, PW, PH, PROCESS_COLOR, PROCESS_TEXT,
             "Retrieval\n(vector search)", fontsize=12)

    # Graph Expansion → Retrieval
    arrow(ax, 4.7 + PW/2, 5.6 - PH/2, 9.0 - PW/2, 4.5 + PH/2)
    # Vector Index → Retrieval
    arrow(ax, 13.3 - PW/2, 7.1 - PH/2, 9.0 + PW/2, 4.5 + PH/2)

    # ── Reporting subgraph ───────────────────────────────────────────────────
    RW, RH = 2.3, 0.88
    sg_y0, sg_h = 2.65, 1.10
    sg = FancyBboxPatch(
        (0.4, sg_y0), 17.2, sg_h,
        boxstyle="round,pad=0,rounding_size=0.18",
        linewidth=1.5,
        edgecolor=SUBGRAPH_BORDER,
        facecolor=SUBGRAPH_FILL,
        alpha=0.5,
        zorder=1,
    )
    ax.add_patch(sg)
    ax.text(0.7, sg_y0 + sg_h - 0.08, "Reporting", color=PROCESS_COLOR,
            fontsize=11, fontfamily=FONT_FAMILY, fontweight="bold",
            va="top", zorder=4)

    ROW_Y = sg_y0 + sg_h / 2   # vertical center of container = 3.20
    reporting_nodes = [
        (1.4,   "Extract"),
        (3.93,  "Citation\nRegistry"),
        (6.46,  "Actor\nRegistry"),
        (9.0,   "Coverage"),
        (11.53, "Table"),
        (14.06, "Write"),
        (16.6,  "Edit"),
    ]
    for x, label in reporting_nodes:
        draw_box(ax, x, ROW_Y, RW, RH, PROCESS_COLOR, PROCESS_TEXT,
                 label, fontsize=11)

    # Arrows between adjacent reporting boxes
    for i in range(len(reporting_nodes) - 1):
        x1 = reporting_nodes[i][0]   + RW / 2
        x2 = reporting_nodes[i+1][0] - RW / 2
        arrow(ax, x1, ROW_Y, x2, ROW_Y)

    # ── Retrieval → Extract (elbow) ───────────────────────────────────────────
    retrieval_bottom_y = 4.5 - PH / 2          # 4.055
    elbow_mid_y        = sg_y0 + sg_h + 0.10   # just above the subgraph top
    extract_top_y      = ROW_Y + RH / 2
    elbow_arrow(ax, [
        (9.0, retrieval_bottom_y),
        (9.0, elbow_mid_y),
        (1.4, elbow_mid_y),
        (1.4, extract_top_y),
    ])

    # ── Post-reporting ────────────────────────────────────────────────────────
    draw_box(ax, 9.0, 1.72, PW, PH, PROCESS_COLOR, PROCESS_TEXT,
             "Publishing\n(Markdown)", fontsize=12)
    draw_box(ax, 9.0, 0.62, DW, DH, DATA_COLOR, DATA_TEXT,
             "DOCX Output", fontsize=12)

    # Edit → Publishing (elbow: right side down then sweep left)
    edit_bottom_y      = ROW_Y - RH / 2
    publishing_right_x = 9.0 + PW / 2
    publishing_y       = 1.72
    elbow_arrow(ax, [
        (16.6, edit_bottom_y),
        (16.6, publishing_y),
        (publishing_right_x, publishing_y),
    ])

    # Publishing → DOCX
    arrow(ax, 9.0, 1.72 - PH/2, 9.0, 0.62 + DH/2)

    plt.tight_layout()
    out = os.path.join(OUT_DIR, "architecture_overview.png")
    fig.savefig(out, dpi=100, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved {out}  ({os.path.getsize(out):,} bytes)")


# ─────────────────────────────────────────────────────────────────────────────
# Diagram 2 – linkkg_stages.png
# ─────────────────────────────────────────────────────────────────────────────

def make_linkkg_stages():
    fig, ax = plt.subplots(figsize=(8, 11))
    ax.set_xlim(0, 8)
    ax.set_ylim(0, 11)
    ax.axis("off")
    fig.patch.set_facecolor("white")

    PW, PH = 3.5, 0.82   # process box  – bigger for larger font
    DW, DH = 3.8, 0.72   # data box (main vertical)
    SW, SH = 3.4, 0.72   # side/branch data box (slightly narrower to stay in bounds)

    def proc(cx, cy, label, fs=13):
        draw_box(ax, cx, cy, PW, PH, PROCESS_COLOR, PROCESS_TEXT, label, fontsize=fs)

    def data_main(cx, cy, label, fs=13):
        draw_box(ax, cx, cy, DW, DH, DATA_COLOR, DATA_TEXT, label, fontsize=fs)

    def data_side(cx, cy, label, fs=11.5):
        draw_box(ax, cx, cy, SW, SH, DATA_COLOR, DATA_TEXT, label, fontsize=fs)

    # ── Nodes ─────────────────────────────────────────────────────────────────
    data_main(4, 10.5, "silver_docs_chunked")
    proc(4,  9.5, "Stage A\nNER")
    data_main(4,  8.5, "silver_linkkg_mentions")
    proc(4,  7.5, "Stage B\nEntity Mapping")
    data_side(2.0, 6.35, "silver_linkkg_\nmappings")
    data_side(6.0, 6.35, "silver_linkkg_\nmemory")
    proc(4,  5.25, "Stage C\nResolution")
    data_main(4,  4.25, "silver_linkkg_resolved")
    proc(4,  3.25, "Graph Extraction")
    data_side(2.0, 2.1, "gold_kg_entities")
    data_side(6.0, 2.1, "gold_kg_relationships")

    # ── Arrows ────────────────────────────────────────────────────────────────
    # Straight vertical passes
    pairs_straight = [
        (4, 10.5 - DH/2, 4, 9.5  + PH/2),   # silver_docs_chunked → Stage A
        (4,  9.5 - PH/2, 4, 8.5  + DH/2),   # Stage A → mentions
        (4,  8.5 - DH/2, 4, 7.5  + PH/2),   # mentions → Stage B
        (4,  5.25 - PH/2, 4, 4.25 + DH/2),  # Stage C → resolved
        (4,  4.25 - DH/2, 4, 3.25 + PH/2),  # resolved → Graph Extraction
    ]
    for x1, y1, x2, y2 in pairs_straight:
        arrow(ax, x1, y1, x2, y2)

    # Stage B → two side data nodes
    arrow(ax, 4, 7.5 - PH/2, 2.0, 6.35 + SH/2)
    arrow(ax, 4, 7.5 - PH/2, 6.0, 6.35 + SH/2)

    # Two side data nodes → Stage C
    arrow(ax, 2.0, 6.35 - SH/2, 4, 5.25 + PH/2)
    arrow(ax, 6.0, 6.35 - SH/2, 4, 5.25 + PH/2)

    # Graph Extraction → two gold nodes
    arrow(ax, 4, 3.25 - PH/2, 2.0, 2.1 + SH/2)
    arrow(ax, 4, 3.25 - PH/2, 6.0, 2.1 + SH/2)

    plt.tight_layout()
    out = os.path.join(OUT_DIR, "linkkg_stages.png")
    fig.savefig(out, dpi=120, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved {out}  ({os.path.getsize(out):,} bytes)")


# ─────────────────────────────────────────────────────────────────────────────
# Diagram 3 – reporting_pipeline.png
# ─────────────────────────────────────────────────────────────────────────────

def make_reporting_pipeline():
    fig, ax = plt.subplots(figsize=(22, 4))
    ax.set_xlim(0, 22)
    ax.set_ylim(0, 4)
    ax.axis("off")
    fig.patch.set_facecolor("white")

    PW, PH = 2.0, 0.90   # process box – taller for larger font
    DW, DH = 2.2, 0.90   # data box

    CITATION_COLOR = "#5a9eb5"

    # Model names removed from all labels
    nodes = [
        # (cx, label, color, text_color, w, h)
        (1.5,  "Retrieval\nJSON",          DATA_COLOR,     DATA_TEXT,    DW, DH),
        (3.7,  "Extract",                  PROCESS_COLOR,  PROCESS_TEXT, PW, PH),
        (5.9,  "Citation\nRegistry\n(code only)", CITATION_COLOR, PROCESS_TEXT, PW, PH),
        (8.1,  "Actor\nRegistry",          PROCESS_COLOR,  PROCESS_TEXT, PW, PH),
        (10.3, "Coverage",                 PROCESS_COLOR,  PROCESS_TEXT, PW, PH),
        (12.5, "Table",                    PROCESS_COLOR,  PROCESS_TEXT, PW, PH),
        (14.7, "Write",                    PROCESS_COLOR,  PROCESS_TEXT, PW, PH),
        (16.9, "Edit",                     PROCESS_COLOR,  PROCESS_TEXT, PW, PH),
        (19.1, "Gold\nMarkdown",           DATA_COLOR,     DATA_TEXT,    DW, DH),
    ]

    for cx, label, fc, tc, w, h in nodes:
        draw_box(ax, cx, 2.0, w, h, fc, tc, label, fontsize=12)

    # Arrows between adjacent nodes
    for i in range(len(nodes) - 1):
        cx1, _, _, _, w1, _ = nodes[i]
        cx2, _, _, _, w2, _ = nodes[i + 1]
        arrow(ax, cx1 + w1 / 2, 2.0, cx2 - w2 / 2, 2.0)

    plt.tight_layout()
    out = os.path.join(OUT_DIR, "reporting_pipeline.png")
    fig.savefig(out, dpi=100, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved {out}  ({os.path.getsize(out):,} bytes)")


# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Generating diagrams …")
    make_architecture_overview()
    make_linkkg_stages()
    make_reporting_pipeline()
    print("Done.")
