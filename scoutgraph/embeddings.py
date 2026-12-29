"""Deterministic 384-dim embeddings, token counting, chunking, and text matching."""

from __future__ import annotations

import hashlib
import math
import re

from scoutgraph.config import DEFAULT_EMBEDDING_DIM

TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*|[^\w\s]")
WORD_RE = re.compile(r"[a-z0-9]+(?:[.'-][a-z0-9]+)*")
NUMBER_RE = re.compile(
    r"(?:\$|€|£)?\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:%|ms|s|sec|GB|MB|KB|TB|k|K|M|x|mo|yr|yrs|days|hours|hr|hrs|d|QPS|rps|IOPS))?",
    re.IGNORECASE,
)

STOPWORDS = {
    "a", "about", "above", "across", "after", "again", "against", "all", "also", "am", "an", "and",
    "any", "are", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both",
    "but", "by", "can", "could", "did", "do", "does", "doing", "down", "during", "each", "few", "for",
    "from", "further", "had", "has", "have", "having", "he", "her", "here", "hers", "him", "his", "how",
    "if", "in", "into", "is", "it", "its", "just", "may", "me", "might", "more", "most", "must", "my",
    "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or", "other", "our", "ours", "out",
    "over", "own", "per", "same", "should", "so", "some", "such", "than", "that", "the", "their", "them",
    "then", "there", "these", "they", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "we", "were", "what", "when", "where", "which", "while", "who", "whom", "why", "will",
    "with", "would", "you", "your", "using", "used", "based", "within", "without", "including",
}


def estimate_tokens(text: str) -> int:
    """Deterministic approximate token count (words + punctuation, adjusted for subwords)."""
    if not text:
        return 0
    parts = TOKEN_RE.findall(text)
    subword_extra = sum(1 for part in parts if len(part) >= 9 and part.isalnum())
    return len(parts) + subword_extra


def compute_quarantine_ratio(raw_tokens: int, handoff_tokens: int) -> float:
    """Real token savings ratio: 1 - (handoff_tokens / raw_tokens)."""
    if raw_tokens <= 0:
        return 0.0
    ratio = 1.0 - (handoff_tokens / raw_tokens)
    return round(max(0.0, min(1.0, ratio)), 4)


def _signed_hash_index(feature: str, dim: int) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    val = int.from_bytes(digest[:4], "little")
    sign = 1.0 if (digest[4] & 1) == 0 else -1.0
    return val % dim, sign


def embed_text(text: str, dim: int = DEFAULT_EMBEDDING_DIM) -> list[float]:
    """Deterministic L2-normalized 384-dim feature-hashing vector embedding."""
    vec = [0.0] * dim
    cleaned = text.lower().strip()
    if not cleaned:
        return vec

    words = [w for w in WORD_RE.findall(cleaned) if len(w) > 1]
    filtered = [w for w in words if w not in STOPWORDS]
    active_words = filtered if filtered else words

    for word in active_words:
        idx, sign = _signed_hash_index(f"u:{word}", dim)
        vec[idx] += sign * 1.4
        # Character 3-grams give mild morphological recall (e.g., encrypt/encryption)
        if len(word) >= 4:
            padded = f"<{word}>"
            for i in range(len(padded) - 2):
                tri = padded[i : i + 3]
                t_idx, t_sign = _signed_hash_index(f"c:{tri}", dim)
                vec[t_idx] += t_sign * 0.25

    for i in range(len(active_words) - 1):
        bigram = f"{active_words[i]}_{active_words[i + 1]}"
        idx, sign = _signed_hash_index(f"b:{bigram}", dim)
        vec[idx] += sign * 0.85

    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [round(v / norm, 6) for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def vector_to_pg_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


def _stem_lite(word: str) -> str:
    w = word.lower().strip(".'-")
    for suffix in ("ings", "ing", "tion", "sion", "ment", "ness", "ities", "ity", "ied", "ies", "ers", "ed", "es", "s"):
        if len(w) > len(suffix) + 3 and w.endswith(suffix):
            return w[: -len(suffix)]
    return w


def extract_keywords(text: str) -> set[str]:
    words = WORD_RE.findall(text.lower())
    out: set[str] = set()
    for word in words:
        if len(word) <= 1 or word in STOPWORDS:
            continue
        out.add(_stem_lite(word))
    return out


def normalize_number(raw: str) -> str:
    cleaned = re.sub(r"\s+", "", raw.lower()).replace(",", "")
    return cleaned


def extract_numbers(text: str) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for match in NUMBER_RE.findall(text):
        norm = normalize_number(match)
        # Skip plain single-digit section markers unless paired with currency/unit
        if norm.isdigit() and len(norm) == 1:
            continue
        if norm and norm not in seen:
            seen.add(norm)
            result.append(match.strip())
    return result


def numeric_token_in_text(number_token: str, haystack: str) -> bool:
    norm_num = normalize_number(number_token)
    norm_hay = re.sub(r"\s+", "", haystack.lower()).replace(",", "")
    if norm_num in norm_hay:
        return True
    # Also check bare numeric core (e.g., "18ms" vs "18 ms" already handled; check currency symbols)
    core = re.sub(r"[^0-9.]", "", norm_num)
    if core and len(core) >= 2:
        return bool(re.search(rf"(?<![0-9]){re.escape(core)}(?![0-9])", norm_hay))
    return False


def chunk_text(text: str, target_chars: int = 920, overlap_chars: int = 120) -> list[str]:
    """Split a source dossier into readable paragraph-aligned chunks."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    if not paragraphs:
        return []

    chunks: list[str] = []
    buffer: list[str] = []
    length = 0

    for para in paragraphs:
        para_len = len(para)
        if buffer and length + para_len + 2 > target_chars:
            joined = "\n\n".join(buffer)
            chunks.append(joined)
            tail = joined[-overlap_chars:].strip() if overlap_chars > 0 and len(joined) > overlap_chars else ""
            buffer = [tail, para] if tail else [para]
            length = len(tail) + para_len + (2 if tail else 0)
        else:
            buffer.append(para)
            length += para_len + (2 if len(buffer) > 1 else 0)

    if buffer:
        chunks.append("\n\n".join(buffer))
    return chunks


def split_sentences(text: str) -> list[str]:
    """Split brief prose into sentences while keeping decimals and abbreviations intact."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", cleaned)
    return [p.strip() for p in parts if len(p.strip()) >= 12]
