"""Compose stage prompts with shared components.

Joins a stage prompt body with zero or more shared component files.
Use :func:`render_system_prompt` to build the final system prompt string.
"""

from __future__ import annotations


def render_system_prompt(stage_text: str, component_texts: list[str]) -> str:
    """Build one system prompt from a stage body and components.

    Takes ``stage_text`` as the main prompt body.
    Takes ``component_texts`` as a list of shared snippet strings.
    Skips empty component strings.
    Returns one string. Each component follows the stage body with a rule
    marker between them.
    """
    parts = [stage_text]
    for text in component_texts:
        if text:
            parts.append("\n\n---\n\n" + text)
    return "\n".join(parts)
