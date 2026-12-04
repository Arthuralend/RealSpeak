"""Split long text into speakable chunks with per-chunk language and pause info."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .normalize import detect_language, expand_abbreviations, normalize

# Sentence terminators. Armenian uses "։" (U+0589) as full stop; "՞" and "՜"
# are written *inside* words (over the stressed vowel) and do not end sentences.
_TERMINATOR = re.compile(r"([.!?։]+|\.\.\.)([\"»”')\]]*)(\s+|$)")
_SINGLE_INITIAL = re.compile(r"(?:^|\s)[A-ZА-ЯЁԱ-Ֆ]$")


@dataclass
class Chunk:
    text: str
    lang: str
    pause_after_ms: int  # silence inserted after this chunk
    paragraph_end: bool = False


def split_sentences(paragraph: str) -> list[str]:
    sentences: list[str] = []
    start = 0
    for m in _TERMINATOR.finditer(paragraph):
        end = m.end()
        candidate = paragraph[start : m.start()]
        # Do not split after single-letter initials like "A. Pushkin"
        if m.group(1) == "." and _SINGLE_INITIAL.search(candidate):
            continue
        piece = paragraph[start:end].strip()
        if piece:
            sentences.append(piece)
        start = end
    tail = paragraph[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def _split_long(sentence: str, max_chars: int) -> list[str]:
    if len(sentence) <= max_chars:
        return [sentence]
    # Prefer clause boundaries, then spaces.
    parts = re.split(r"(?<=[,;:—\-–])\s+", sentence)
    out: list[str] = []
    buf = ""
    for part in parts:
        if len(part) > max_chars:
            words = part.split()
            for w in words:
                if buf and len(buf) + 1 + len(w) > max_chars:
                    out.append(buf)
                    buf = w
                else:
                    buf = f"{buf} {w}".strip()
            continue
        if buf and len(buf) + 1 + len(part) > max_chars:
            out.append(buf)
            buf = part
        else:
            buf = f"{buf} {part}".strip()
    if buf:
        out.append(buf)
    return out


def segment(
    text: str,
    language: str = "auto",
    max_chars: int = 220,
    sentence_pause_ms: int = 250,
    paragraph_pause_ms: int = 650,
) -> list[Chunk]:
    """Normalize and split text into chunks no longer than ``max_chars``.

    With ``language="auto"`` every sentence gets its own detected language, so a
    document mixing Armenian, Russian and English is read correctly.
    """
    doc_lang = detect_language(text) if language == "auto" else language
    chunks: list[Chunk] = []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()]
    for paragraph in paragraphs:
        paragraph = expand_abbreviations(re.sub(r"\s*\n\s*", " ", paragraph))
        sentences = split_sentences(paragraph)
        pending: list[Chunk] = []
        for sentence in sentences:
            lang = detect_language(sentence, default=doc_lang) if language == "auto" else language
            spoken = normalize(sentence, lang)
            if not re.search(r"\w", spoken):
                continue
            for piece in _split_long(spoken, max_chars):
                pending.append(Chunk(piece, lang, sentence_pause_ms))
        # Merge short neighbouring sentences of the same language: models
        # sound more natural with a bit of context.
        merged: list[Chunk] = []
        for c in pending:
            if merged and merged[-1].lang == c.lang and len(merged[-1].text) + 1 + len(c.text) <= max_chars // 2:
                merged[-1].text = f"{merged[-1].text} {c.text}"
            else:
                merged.append(c)
        if merged:
            merged[-1].pause_after_ms = paragraph_pause_ms
            merged[-1].paragraph_end = True
        chunks.extend(merged)
    if chunks:
        chunks[-1].pause_after_ms = 0
    return chunks
