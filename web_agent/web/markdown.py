"""Sanitized Markdown rendering extracted from chat_ui.py."""

import html
import re
import secrets

import bleach
import mistune


TAGS = frozenset({"a", "blockquote", "br", "code", "del", "em", "h1", "h2", "h3", "h4", "h5", "h6",
                  "hr", "li", "ol", "p", "pre", "strong", "table", "tbody", "td", "th", "thead", "tr", "ul"})


def render_markdown(source: str) -> str:
    # Protect whole expressions so Markdown cannot consume TeX backslashes,
    # subscripts, alignment rows, or asterisks. Code samples stay as code.
    nonce = secrets.token_hex(12)
    expressions = {}
    pattern = re.compile(r"(?P<code>```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`)|"
                         r"(?P<math>\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$(?!\s)[^$\n]*?\S\$)")
    def protect(match):
        if match.group("code") is not None:
            return match.group()
        value = match.group("math")
        marker = f"TEX{nonce}{len(expressions)}END"
        expressions[marker] = html.escape(value, quote=False)
        return f"\n\n{marker}\n\n" if value.startswith(("$$", r"\[")) else marker
    source = pattern.sub(protect, source)
    markdown = mistune.create_markdown(escape=True, plugins=["table", "strikethrough", "url"])
    rendered = bleach.clean(markdown(source), tags=TAGS,
                            attributes={"a": ["href", "title"], "th": ["align"], "td": ["align"]},
                            protocols=["http", "https", "mailto"], strip=True)
    for marker, expression in expressions.items():
        rendered = rendered.replace(marker, expression)
    return rendered
