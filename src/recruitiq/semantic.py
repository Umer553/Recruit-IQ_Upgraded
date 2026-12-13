"""
Optional embedding similarity (``pip install recruitiq[semantic]``).

Loading the model downloads it from the HuggingFace Hub the first time, so it
only runs when a caller opts in (Settings.use_semantic / --semantic).
"""

from __future__ import annotations

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
_model = None


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(MODEL_NAME)
    return _model


def chunk_text(text: str, max_words: int = 180, overlap: int = 30) -> list[str]:
    """Overlapping word windows covering the whole text (180 words fits MiniLM's
    256 word-piece limit for typical English)."""
    words = text.split()
    if not words:
        return []
    step = max(1, max_words - overlap)
    chunks = []
    for start in range(0, len(words), step):
        chunks.append(" ".join(words[start:start + max_words]))
        if start + max_words >= len(words):
            break
    return chunks


def compute_semantic_score(resume_text: str, jd_text: str, model=None, top_k: int = 3) -> float:
    """
    Mean cosine similarity of the top-k resume chunks against the JD (JD chunk
    embeddings averaged). Raw cosine clipped to 0..1; it is not calibrated, so
    treat it as a relative signal.
    """
    import numpy as np

    model = model or get_model()
    r_chunks, j_chunks = chunk_text(resume_text), chunk_text(jd_text)
    if not r_chunks or not j_chunks:
        return 0.0

    def unit(m):
        m = np.asarray(m, dtype=float)
        if m.ndim == 1:
            m = m[None, :]
        norms = np.linalg.norm(m, axis=1, keepdims=True)
        return m / np.where(norms == 0, 1, norms)

    r = unit(model.encode(r_chunks))
    j = unit(unit(model.encode(j_chunks)).mean(axis=0))[0]
    sims = np.sort(r @ j)[::-1][:top_k]
    return round(float(max(0.0, min(1.0, sims.mean()))), 4)
