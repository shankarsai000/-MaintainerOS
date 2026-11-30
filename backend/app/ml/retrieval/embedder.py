"""Module D: Normalized issue embedding pipeline (SentenceTransformer optional + TF-IDF SVD LSA)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import Normalizer

from app.ml.data.preprocessor import build_model_text


@dataclass
class IssueEmbedderBundle:
    model_type: str
    embedding_dim: int
    pipeline: Pipeline
    metrics: dict[str, Any]
    hyperparameters: dict[str, Any]

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.embedding_dim), dtype=np.float32)
        vecs = self.pipeline.transform(texts)
        arr = np.asarray(vecs, dtype=np.float32)
        # Guarantee strict L2 unit normalization
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms = np.where(norms > 1e-12, norms, 1.0)
        arr = arr / norms
        # Pad or slice to fixed embedding_dim for pgvector schema stability
        if arr.shape[1] < self.embedding_dim:
            pad = np.zeros((arr.shape[0], self.embedding_dim - arr.shape[1]), dtype=np.float32)
            arr = np.hstack([arr, pad])
        elif arr.shape[1] > self.embedding_dim:
            arr = arr[:, : self.embedding_dim]
        return arr

    def encode_issue(self, title: str, body: str) -> list[float]:
        text = build_model_text(title, body, labels=None)
        vec = self.encode([text])[0]
        return [float(x) for x in vec.tolist()]


def train_lsa_embedder(
    texts: list[str],
    *,
    embedding_dim: int = 384,
    random_seed: int = 42,
) -> IssueEmbedderBundle:
    """Train a dense L2-normalized TF-IDF + TruncatedSVD semantic embedding space."""
    vectorizer = TfidfVectorizer(
        ngram_range=(1, 2),
        max_features=16000,
        sublinear_tf=True,
        min_df=1,
    )
    tfidf_mat = vectorizer.fit_transform(texts)
    max_components = max(2, min(embedding_dim, tfidf_mat.shape[0] - 1, tfidf_mat.shape[1] - 1))
    svd = TruncatedSVD(n_components=max_components, random_state=random_seed)
    normalizer = Normalizer(copy=False)

    pipe = Pipeline([("tfidf", vectorizer), ("svd", svd), ("norm", normalizer)])
    pipe.fit(texts)
    explained_var = float(np.sum(pipe.named_steps["svd"].explained_variance_ratio_))

    return IssueEmbedderBundle(
        model_type="tfidf_svd_normalized",
        embedding_dim=embedding_dim,
        pipeline=pipe,
        metrics={"explained_variance_ratio": round(explained_var, 4), "effective_dim": int(max_components)},
        hyperparameters={"requested_dim": embedding_dim, "effective_dim": int(max_components), "ngram_range": "(1, 2)"},
    )
