from __future__ import annotations
import unicodedata
from collector.redact import redact

# The prompt in extractor.py asks the model for exactly these categories.
CATEGORIES = ("testing", "docs", "migration", "security", "style", "process", "ci", "other")
MAX_RULE_CHARS = 200
# A rule shorter than this after cleaning carries no usable text and is dropped.
MIN_RULE_CHARS = 3
# ASCII on purpose: NFKC maps "…" to "...", so a Unicode marker would not survive a second cleaning pass.
_ELLIPSIS = "..."

# Default_Ignorable_Code_Point ranges, from the Unicode DerivedCoreProperties.txt list (stable since Unicode 6.3).
# These render as nothing or change how neighbouring text is laid out, so the approver cannot see them.
_DEFAULT_IGNORABLE = (
    (0x00AD, 0x00AD),  # soft hyphen
    (0x034F, 0x034F),  # combining grapheme joiner
    (0x061C, 0x061C),  # arabic letter mark
    (0x115F, 0x1160),  # hangul choseong/jungseong fillers
    (0x17B4, 0x17B5),  # khmer inherent vowels
    (0x180B, 0x180F),  # mongolian free variation selectors and vowel separator
    (0x200B, 0x200F),  # zero width space/joiners, LRM, RLM
    (0x202A, 0x202E),  # bidi embeddings and overrides
    (0x2060, 0x206F),  # word joiner, invisible operators, bidi isolates, deprecated format characters
    (0x3164, 0x3164),  # hangul filler
    (0xFE00, 0xFE0F),  # variation selectors
    (0xFEFF, 0xFEFF),  # byte order mark / zero width no-break space
    (0xFFA0, 0xFFA0),  # halfwidth hangul filler
    (0xFFF0, 0xFFF8),  # reserved, default ignorable
    (0x1BCA0, 0x1BCA3),  # shorthand format controls
    (0x1D173, 0x1D17A),  # musical symbol format controls
    (0xE0000, 0xE0FFF),  # tags and variation selectors supplement
)


def is_default_ignorable(ch: str) -> bool:
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _DEFAULT_IGNORABLE)


def clean_rule_text(text: str) -> str:
    # Model-written text is untrusted and the approver must see exactly what is served, so cleaning is an
    # allowlist: NFKC first, then only letters, numbers, punctuation and symbols (categories L, N, P, S)
    # and the ASCII space survive. Everything else becomes a space: controls and format characters,
    # separators, every mark that NFKC could not compose with its base, and every default-ignorable
    # character (either test alone catches the invisible and bidi characters). Hebrew points and emoji ZWJ
    # sequences are therefore split into separate pieces; that is the accepted fail-closed behaviour.
    # Whitespace runs collapse, and the length is capped. A second pass changes nothing, so the hash over
    # the stored text is stable when the text is cleaned again.
    spaced = "".join(
        ch if ch == " " or (unicodedata.category(ch)[0] in "LNPS" and not is_default_ignorable(ch)) else " "
        for ch in unicodedata.normalize("NFKC", text)
    )
    out, _ = redact(" ".join(spaced.split()))
    if len(out) > MAX_RULE_CHARS:
        out = out[: MAX_RULE_CHARS - len(_ELLIPSIS)].rstrip() + _ELLIPSIS
    return out


def clean_category(value: object) -> str:
    if isinstance(value, str):
        name = clean_rule_text(value).lower()
        if name in CATEGORIES:
            return name
    return "other"


# Markdown/HTML escaping for rules.md only; rules.json keeps the cleaned text unescaped.
_MD_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;"}
_MD_BACKSLASH = set("\\`*_[]|#")


def escape_md(text: str) -> str:
    out = []
    for ch in text:
        if ch in _MD_ESCAPES:
            out.append(_MD_ESCAPES[ch])
        elif ch in _MD_BACKSLASH:
            out.append("\\" + ch)
        else:
            out.append(ch)
    escaped = "".join(out)
    # A leading list or quote marker cannot start a block on a line that begins with a label, but keep it inert.
    numbered = escaped[:1].isdigit() and escaped.lstrip("0123456789")[:1] in (".", ")")
    if escaped[:1] in ("-", "+") or numbered:
        escaped = "\\" + escaped
    return escaped
