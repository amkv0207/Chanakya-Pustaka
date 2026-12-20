import re
import time
from functools import lru_cache
from deep_translator import GoogleTranslator

INDIAN_LANGUAGES: dict[str, dict[str, str]] = {
    "en": {"name": "English", "native": "English"},
    "hi": {"name": "Hindi", "native": "हिन्दी"},
    "kn": {"name": "Kannada", "native": "ಕನ್ನಡ"},
    "ta": {"name": "Tamil", "native": "தமிழ்"},
    "te": {"name": "Telugu", "native": "తెలుగు"},
    "ml": {"name": "Malayalam", "native": "മലയാളം"},
    "mr": {"name": "Marathi", "native": "मराठी"},
    "bn": {"name": "Bengali", "native": "বাংলা"},
    "gu": {"name": "Gujarati", "native": "ગુજરાતી"},
    "pa": {"name": "Punjabi", "native": "ਪੰਜਾਬੀ"},
}


def _normalize_text(text: str) -> str:
    """Cleans broken line wraps and PDF artifacts so Indian grammar stays natural."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", cleaned)
    cleaned = cleaned.replace("\uf0b7", "- ").replace("\u2022", "- ")
    cleaned = re.sub(r"-\s*\n\s*", "", cleaned)

    # Keep blank-line paragraph breaks, merge accidental single line wraps inside paragraphs
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
    merged = [re.sub(r"\s*\n\s*", " ", p) for p in paragraphs]
    merged = [re.sub(r"\s{2,}", " ", p).strip() for p in merged]
    return "\n\n".join(merged)


def _split_into_chunks(text: str, max_chars: int = 2800) -> list[str]:
    """Splits text cleanly at paragraph or sentence boundaries."""
    chunks: list[str] = []
    current = ""

    for paragraph in text.split("\n\n"):
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            chunks.append(current)
            current = ""

        if len(paragraph) <= max_chars:
            current = paragraph
        else:
            # Split very long paragraphs by sentence endings
            sentences = re.split(r"(?<=[.!?।])\s+", paragraph)
            for sent in sentences:
                if len(current) + len(sent) + 1 <= max_chars:
                    current = f"{current} {sent}".strip()
                else:
                    if current:
                        chunks.append(current)
                    current = sent[:max_chars]

    if current:
        chunks.append(current)

    return chunks


@lru_cache(maxsize=512)
def _translate_chunk_cached(chunk: str, target_lang: str) -> str:
    """Translates one chunk with retry handling and caches result in RAM."""
    last_error = None
    for attempt in range(2):
        try:
            result = GoogleTranslator(source="auto", target=target_lang).translate(chunk)
            if result:
                return result
        except Exception as exc:
            last_error = exc
            time.sleep(0.4 * (attempt + 1))

    if last_error:
        raise last_error
    return chunk


def translate_text(text: str, target_lang: str) -> str:
    """Normalizes and translates full page text into any of the 10 Indian languages."""
    if target_lang not in INDIAN_LANGUAGES:
        raise ValueError(f"Unsupported language code: {target_lang}")

    normalized = _normalize_text(text)
    if not normalized:
        return ""

    chunks = _split_into_chunks(normalized)
    translated_parts = [_translate_chunk_cached(chunk, target_lang) for chunk in chunks]
    return "\n\n".join(translated_parts)