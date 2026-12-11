"""历史研究（PRD 第 6 章）：纯函数、不依赖数据库与 LLM。"""

from aicrypto.domain.research.similarity import (
    DEFAULT_MIN_SIMILARITY,
    DEFAULT_WINDOW_BARS,
    FORMULA_VERSION,
    MAX_WINDOW_BARS,
    MIN_WINDOW_BARS,
    REGIME_LABELS,
    WEIGHTS,
    ResearchBar,
    SimilaritySearch,
    SimilarWindow,
    WindowFeatures,
    classify_regime,
    compare,
    extract_features,
    find_similar_windows,
)

__all__ = [
    "DEFAULT_MIN_SIMILARITY",
    "DEFAULT_WINDOW_BARS",
    "FORMULA_VERSION",
    "MAX_WINDOW_BARS",
    "MIN_WINDOW_BARS",
    "REGIME_LABELS",
    "WEIGHTS",
    "ResearchBar",
    "SimilarWindow",
    "SimilaritySearch",
    "WindowFeatures",
    "classify_regime",
    "compare",
    "extract_features",
    "find_similar_windows",
]
