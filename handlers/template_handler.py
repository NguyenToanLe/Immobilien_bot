"""Jinja2 rendering for Bewerbung cover letters."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from config import COVER_LETTER_TEMPLATE, TEMPLATES_DIR


def _env(templates_dir: Path | None = None) -> Environment:
    directory = templates_dir or TEMPLATES_DIR
    return Environment(
        loader=FileSystemLoader(str(directory)),
        autoescape=select_autoescape(enabled_extensions=()),
        trim_blocks=True,
        lstrip_blocks=True,
    )


def render_cover_letter(
    *,
    adresse_objekt: str,
    ansprechpartner: str,
    einzugsdatum: str,
    templates_dir: Path | None = None,
    template_name: str = COVER_LETTER_TEMPLATE,
) -> str:
    """Render the cover letter template into plain text."""
    template = _env(templates_dir).get_template(template_name)
    return template.render(
        adresse_objekt=adresse_objekt,
        ansprechpartner=ansprechpartner,
        einzugsdatum=einzugsdatum,
    ).strip() + "\n"


def split_subject_and_body(rendered: str) -> tuple[str, str]:
    """
    Split rendered template into email subject (first line) and body (rest).

    The template's first line is the subject:
    'Interesse an der Wohnung in ... - Wohnungsbewerbung'
    """
    lines = rendered.strip().splitlines()
    if not lines:
        return "Wohnungsbewerbung", ""
    subject = lines[0].strip()
    body = "\n".join(lines[1:]).lstrip("\n")
    return subject, body
