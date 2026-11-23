"""PANDA names are HTML (plan field-fixes-6 §1, D572): Moodle's `format_string()` escapes `&`, `<` and `>` once."""

import html


def plain_text(value: str) -> str:
    """The text a browser shows for a name from `format_string()`: one level of character references decoded, never
    more, so a written `&lt;` stays `&lt;`. A name that would be whitespace only keeps its text (a title needs one)."""
    text = html.unescape(value)
    return text if text.strip() else value
