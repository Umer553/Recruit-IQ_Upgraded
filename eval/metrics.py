"""Small, dependency-free metrics used by the evaluation harness."""

from __future__ import annotations

import random
from collections.abc import Sequence


def roc_auc(labels: Sequence[int], scores: Sequence[float]) -> float:
    """ROC-AUC via the Mann-Whitney U statistic (ties count half)."""
    pairs = sorted(zip(scores, labels))
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        raise ValueError("AUC needs both classes")
    rank_sum, i = 0.0, 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + 1 + j) / 2          # 1-based average rank of the tie block
        rank_sum += avg_rank * sum(lab for _, lab in pairs[i:j])
        i = j
    return (rank_sum - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)


def bootstrap_ci(labels, scores, metric=roc_auc, n: int = 1000, seed: int = 0,
                 alpha: float = 0.05) -> tuple[float, float]:
    """Percentile bootstrap confidence interval for a paired metric."""
    rng = random.Random(seed)
    idx = list(range(len(labels)))
    stats = []
    for _ in range(n):
        sample = [rng.choice(idx) for _ in idx]
        ys = [labels[k] for k in sample]
        if 0 < sum(ys) < len(ys):
            stats.append(metric(ys, [scores[k] for k in sample]))
    stats.sort()
    return stats[int(alpha / 2 * len(stats))], stats[int((1 - alpha / 2) * len(stats)) - 1]


def precision_at_k(labels: Sequence[int], scores: Sequence[float], k: int) -> float:
    ranked = sorted(zip(scores, labels), key=lambda t: -t[0])[:k]
    return sum(lab for _, lab in ranked) / max(len(ranked), 1)


def prf(predicted: set, truth: set) -> tuple[float, float, float]:
    tp = len(predicted & truth)
    p = tp / len(predicted) if predicted else 1.0
    r = tp / len(truth) if truth else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def micro_prf(pairs) -> tuple[float, float, float]:
    """Micro-averaged precision/recall/F1 over (predicted_set, truth_set) pairs."""
    tp = fp = fn = 0
    for pred, truth in pairs:
        tp += len(pred & truth)
        fp += len(pred - truth)
        fn += len(truth - pred)
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def cohen_kappa(a: Sequence, b: Sequence) -> float:
    cats = sorted(set(a) | set(b), key=str)
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((list(a).count(c) / n) * (list(b).count(c) / n) for c in cats)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)
