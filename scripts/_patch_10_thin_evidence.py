#!/usr/bin/env python3
"""Patch notebook 10 coverage report to include Thin Evidence Paragraphs."""

from __future__ import annotations

import json
from pathlib import Path

NB_PATH = Path(__file__).resolve().parents[1] / "notebooks" / "10_assemble_markdown.ipynb"


def set_source(cell: dict, text: str) -> None:
    if not text.endswith("\n"):
        text += "\n"
    cell["source"] = text.splitlines(keepends=True)


def main() -> None:
    nb = json.loads(NB_PATH.read_text(encoding="utf-8"))
    cells = nb["cells"]

    # Cell 4: assemble_coverage_markdown
    c4 = "".join(cells[4]["source"])

    # Ensure signature accepts write_art (or writing) if needed.
    # Current signature from earlier inspection: assemble_coverage_markdown(..., actor_reg=...)
    if "Thin Evidence Paragraphs" not in c4:
        old = """    gaps = list((actor_reg or {}).get('identity_gaps') or [])
    parts.extend(['', '## Actor Identity Gaps', ''])
"""
        new = """    # Thin-evidence paragraphs from the writing artifact.
    thin_rows: list[tuple[str, int, int, str]] = []
    for _ss in (write_art or {}).get('sub_sections') or []:
        for _p in _ss.get('paragraphs') or []:
            _fc = _p.get('_fact_count')
            _wc = _p.get('_word_count')
            _gap = bool(_p.get('_evidence_gap'))
            if _fc is None:
                continue
            if _gap or (isinstance(_fc, int) and _fc < 2):
                thin_rows.append((
                    str(_p.get('paragraph_id') or ''),
                    int(_fc),
                    int(_wc or 0),
                    'yes' if _gap else 'no',
                ))
    parts.extend(['', '## Thin Evidence Paragraphs', ''])
    if not thin_rows:
        parts.append('No thin-evidence paragraphs recorded.')
    else:
        parts.extend([
            '| Paragraph ID | Fact count | Word count | Evidence gap |',
            '| --- | ---: | ---: | --- |',
        ])
        for pid, fc, wc, gap in thin_rows:
            parts.append(f'| `{pid}` | {fc} | {wc} | {gap} |')

    gaps = list((actor_reg or {}).get('identity_gaps') or [])
    parts.extend(['', '## Actor Identity Gaps', ''])
"""
        if old not in c4:
            raise RuntimeError("Could not find Actor Identity Gaps block in cell 4")
        c4 = c4.replace(old, new)
        print("inserted Thin Evidence Paragraphs section")

    # Update function signature if write_art is not already a parameter.
    old_sig = """def assemble_coverage_markdown(
    spec: dict,
    coverage_art: dict,
    country_code: str,
    country_name: str,
    actor_reg: dict | None = None,
) -> str:"""
    new_sig = """def assemble_coverage_markdown(
    spec: dict,
    coverage_art: dict,
    country_code: str,
    country_name: str,
    actor_reg: dict | None = None,
    write_art: dict | None = None,
) -> str:"""
    if old_sig in c4:
        c4 = c4.replace(old_sig, new_sig, 1)
        print("added write_art parameter to assemble_coverage_markdown")
    elif "write_art: dict | None = None" in c4:
        print("write_art parameter already present")
    else:
        print("WARNING: could not update assemble_coverage_markdown signature")

    set_source(cells[4], c4)

    # Cell 9: pass write_art into assemble_coverage_markdown
    c9 = "".join(cells[9]["source"])
    if "assemble_coverage_markdown(" in c9 and "write_art=" not in c9:
        # Common pattern: assemble_coverage_markdown(..., actor_reg=...)
        import re
        def repl(match: re.Match) -> str:
            call = match.group(0)
            if "write_art=" in call:
                return call
            if call.endswith(")"):
                return call[:-1] + ", write_art=_write_art)"
            return call

        # Try simpler replacements
        if "actor_reg=_arts.get('actors')," in c9:
            c9 = c9.replace(
                "actor_reg=_arts.get('actors'),\n                )",
                "actor_reg=_arts.get('actors'),\n"
                "                    write_art=_arts.get('writing'),\n"
                "                )",
            )
            print("patched cell 9 call with write_art=_arts.get('writing')")
        elif "actor_reg=_actor_reg)" in c9:
            c9 = c9.replace(
                "actor_reg=_actor_reg)",
                "actor_reg=_actor_reg, write_art=_write_art)",
            )
            print("patched cell 9 call with write_art=_write_art")
        else:
            idx = c9.find("assemble_coverage_markdown(")
            print("WARNING: could not auto-patch call site:")
            print(c9[idx:idx+400])
    set_source(cells[9], c9)

    # Ensure cell 8/9 loads writing artifact as _write_art
    c8 = "".join(cells[8]["source"])
    if "WRITING_DIR" in c8 or "write.json" in c8 or "writing" in c8.lower():
        print("cell 8 already references writing artifacts")
    else:
        print("WARNING: cell 8 may not load writing artifacts; checking cell 9")

    NB_PATH.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {NB_PATH}")


if __name__ == "__main__":
    main()
