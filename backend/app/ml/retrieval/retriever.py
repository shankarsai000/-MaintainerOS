"""Module D: Top-K cosine similarity duplicate retrieval & IR evaluation metrics."""

from __future__ import annotations

import time
from typing import Any

import numpy as np


def cosine_similarity_matrix(query_vec: np.ndarray, corpus_mat: np.ndarray) -> np.ndarray:
    """Compute exact cosine similarity between L2-normalized query vector and corpus matrix."""
    if corpus_mat.shape[0] == 0:
        return np.zeros((0,), dtype=np.float32)
    q = np.asarray(query_vec, dtype=np.float32)
    q_norm = np.linalg.norm(q)
    if q_norm > 1e-12:
        q = q / q_norm
    c = np.asarray(corpus_mat, dtype=np.float32)
    c_norms = np.linalg.norm(c, axis=1, keepdims=True)
    c_norms = np.where(c_norms > 1e-12, c_norms, 1.0)
    c = c / c_norms
    return c @ q


def rank_similar_issues(
    query_embedding: list[float],
    candidates: list[dict[str, Any]],
    *,
    top_k: int = 5,
    min_similarity: float = 0.15,
    exclude_issue_id: str | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """
    Rank candidate issues by cosine similarity, excluding self and candidates below threshold.
    Returns (ranked_candidates, retrieval_latency_ms).
    """
    t0 = time.perf_counter()
    filtered = [c for c in candidates if c["issue_id"] != exclude_issue_id and c.get("embedding")]
    if not filtered:
        return [], round((time.perf_counter() - t0) * 1000.0, 3)

    mat = np.array([c["embedding"] for c in filtered], dtype=np.float32)
    q = np.array(query_embedding, dtype=np.float32)
    sims = cosine_similarity_matrix(q, mat)

    order = np.argsort(-sims)
    results: list[dict[str, Any]] = []
    for idx in order:
        score = float(sims[idx])
        if score < min_similarity:
            continue
        item = dict(filtered[int(idx)])
        item.pop("embedding", None)
        item["similarity_score"] = round(max(0.0, min(1.0, score)), 4)
        results.append(item)
        if len(results) >= top_k:
            break

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return results, latency_ms


def evaluate_retrieval_quality(
    embeddings: np.ndarray,
    group_labels: list[str],
    *,
    k: int = 5,
) -> dict[str, float]:
    """
    Evaluate Precision@K, Recall@K, MRR, and mean retrieval latency using leave-one-out
    queries over labeled/duplicate-cluster issues.
    """
    n = len(group_labels)
    if n < 3:
        return {"precision_at_k": 0.0, "recall_at_k": 0.0, "mrr": 0.0, "mean_latency_ms": 0.0}

    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    normed = embeddings / np.where(norms > 1e-12, norms, 1.0)
    sim_matrix = normed @ normed.T

    precisions: list[float] = []
    recalls: list[float] = []
    mrrs: list[float] = []
    latencies: list[float] = []

    label_counts: dict[str, int] = {}
    for lbl in group_labels:
        label_counts[lbl] = label_counts.get(lbl, 0) + 1

    for i in range(n):
        relevant_total = label_counts[group_labels[i]] - 1
        if relevant_total <= 0:
            continue
        t0 = time.perf_counter()
        sims = sim_matrix[i].copy()
        sims[i] = -np.inf
        top_indices = np.argsort(-sims)[:k]
        latencies.append((time.perf_counter() - t0) * 1000.0)

        hits = 0
        first_rr = 0.0
        for rank, idx in enumerate(top_indices, start=1):
            if group_labels[int(idx)] == group_labels[i]:
                hits += 1
                if first_rr == 0.0:
                    first_rr = 1.0 / rank

        precisions.append(hits / float(k))
        recalls.append(hits / float(relevant_total))
        mrrs.append(first_rr)

    return {
        f"precision_at_{k}": round(float(np.mean(precisions)) if precisions else 0.0, 4),
        f"recall_at_{k}": round(float(np.mean(recalls)) if recalls else 0.0, 4),
        "mrr": round(float(np.mean(mrrs)) if mrrs else 0.0, 4),
        "mean_latency_ms": round(float(np.mean(latencies)) if latencies else 0.0, 4),
    }
