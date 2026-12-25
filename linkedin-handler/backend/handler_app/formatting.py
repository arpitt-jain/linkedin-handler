"""Utilities for converting Markdown-formatted AI drafts into clean LinkedIn plain text."""

from __future__ import annotations

import re

_URL_RE = re.compile(r"https?://[^\s<>()]+")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_HASHTAG_RE = re.compile(r"(?<!\w)#[A-Za-z0-9_]+")
_SENTINEL_RE = re.compile(r"\x00(?:URL|EMAIL|TAG)\d+\x00")

_FENCED_CODE_RE = re.compile(r"```[A-Za-z0-9_+-]*\n(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]+\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_HEADING_RE = re.compile(r"^[ \t]{0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)
_HR_RE = re.compile(r"^[ \t]*([-*_])(?:\s*\1){2,}[ \t]*$", re.MULTILINE)
_BLOCKQUOTE_RE = re.compile(r"^[ \t]*>[ \t]?", re.MULTILINE)
_BULLET_RE = re.compile(r"^([ \t]*)[-*+][ \t]+", re.MULTILINE)

_DOUBLE_STAR_RE = re.compile(r"\*\*([^\n*](?:.*?[^\n*])?)\*\*")
_DOUBLE_UNDER_RE = re.compile(r"(?<!\w)__([^\n_](?:.*?[^\n_])?)__(?!\w)")
_SINGLE_STAR_RE = re.compile(r"(?<![\w*])\*([^*\n]+?)\*(?![\w*])")
_SINGLE_UNDER_RE = re.compile(r"(?<!\w)_([^_\n]+?)_(?!\w)")
_STRIKE_RE = re.compile(r"~~([^~\n]+?)~~")


def _to_unicode_sans_bold(text: str) -> str:
    """Convert ASCII letters and digits to Mathematical Sans-Serif Bold, leaving all other Unicode untouched."""
    out: list[str] = []
    i = 0
    while i < len(text):
        # Preserve sentinel tokens verbatim so placeholders don't get altered
        if text[i] == "\x00":
            end = text.find("\x00", i + 1)
            if end != -1:
                out.append(text[i : end + 1])
                i = end + 1
                continue
        ch = text[i]
        code = ord(ch)
        if 0x41 <= code <= 0x5A:  # A-Z
            out.append(chr(0x1D5D4 + (code - 0x41)))
        elif 0x61 <= code <= 0x7A:  # a-z
            out.append(chr(0x1D5EE + (code - 0x61)))
        elif 0x30 <= code <= 0x39:  # 0-9
            out.append(chr(0x1D7EC + (code - 0x30)))
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _strip_inner_markdown_markers(text: str) -> str:
    """Strip bold/italic/code markers inside headings before bold conversion."""
    cleaned = _DOUBLE_STAR_RE.sub(r"\1", text)
    cleaned = _DOUBLE_UNDER_RE.sub(r"\1", cleaned)
    cleaned = _SINGLE_STAR_RE.sub(r"\1", cleaned)
    cleaned = _SINGLE_UNDER_RE.sub(r"\1", cleaned)
    cleaned = _STRIKE_RE.sub(r"\1", cleaned)
    return cleaned.replace("**", "").replace("__", "").strip()


def format_linkedin_post(text: str) -> str:
    """Convert Markdown text into LinkedIn-ready Unicode plain text without literal Markdown markers.

    - Protects URLs, email addresses, and hashtags before processing markers.
    - Converts Markdown headings and **bold** / __bold__ segments to Unicode Mathematical Sans-Serif Bold
      for supported ASCII alphanumeric characters while leaving non-English scripts untouched.
    - Converts bullet lists to clean '• ' items and formats links cleanly.
    - Preserves paragraph spacing and strips remaining literal '**' / '__' / '`' markers.
    """
    if not text:
        return ""

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")

    # Convert Markdown images and [label](url) links before masking raw URLs
    normalized = _MD_IMAGE_RE.sub(lambda m: m.group(1).strip(), normalized)

    def _replace_link(match: re.Match[str]) -> str:
        label = _strip_inner_markdown_markers(match.group(1).strip())
        url = match.group(2).strip()
        if not label or label == url or url in label:
            return url
        return f"{label} ({url})"

    normalized = _MD_LINK_RE.sub(_replace_link, normalized)

    # Mask URLs, emails, and hashtags so underscores/asterisks inside them are never altered
    tokens: dict[str, str] = {}
    counter = 0

    def _mask(kind: str, value: str) -> str:
        nonlocal counter
        key = f"\x00{kind}{counter}\x00"
        counter += 1
        tokens[key] = value
        return key

    normalized = _URL_RE.sub(lambda m: _mask("URL", m.group(0)), normalized)
    normalized = _EMAIL_RE.sub(lambda m: _mask("EMAIL", m.group(0)), normalized)
    normalized = _HASHTAG_RE.sub(lambda m: _mask("TAG", m.group(0)), normalized)

    # Remove fenced code block delimiters and inline backticks
    normalized = _FENCED_CODE_RE.sub(lambda m: m.group(1).strip("\n"), normalized)
    normalized = _INLINE_CODE_RE.sub(r"\1", normalized)

    # Remove horizontal rules and blockquote prefixes
    normalized = _HR_RE.sub("", normalized)
    normalized = _BLOCKQUOTE_RE.sub("", normalized)

    # Convert Markdown headings (e.g. '## **Overview**') to Unicode bold text
    def _replace_heading(match: re.Match[str]) -> str:
        inner = _strip_inner_markdown_markers(match.group(2))
        return _to_unicode_sans_bold(inner)

    normalized = _HEADING_RE.sub(_replace_heading, normalized)

    # Convert unordered list bullets before single-asterisk italic handling
    normalized = _BULLET_RE.sub(r"\1• ", normalized)

    # Convert **bold** and __bold__ segments to Unicode Mathematical Sans-Serif Bold
    normalized = _DOUBLE_STAR_RE.sub(lambda m: _to_unicode_sans_bold(m.group(1)), normalized)
    normalized = _DOUBLE_UNDER_RE.sub(lambda m: _to_unicode_sans_bold(m.group(1)), normalized)

    # Unwrap italic and strikethrough markers cleanly
    normalized = _SINGLE_STAR_RE.sub(r"\1", normalized)
    normalized = _SINGLE_UNDER_RE.sub(r"\1", normalized)
    normalized = _STRIKE_RE.sub(r"\1", normalized)

    # Remove any leftover literal Markdown markers outside protected tokens
    normalized = normalized.replace("**", "").replace("`", "")
    normalized = re.sub(r"(?<!\w)__(?!\w)", "", normalized)

    # Restore URLs, emails, and hashtags verbatim
    def _restore(match: re.Match[str]) -> str:
        return tokens.get(match.group(0), match.group(0))

    normalized = _SENTINEL_RE.sub(_restore, normalized)

    # Clean trailing spaces on lines and limit excessive blank lines
    lines = [line.rstrip() for line in normalized.splitlines()]
    result = "\n".join(lines)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()
