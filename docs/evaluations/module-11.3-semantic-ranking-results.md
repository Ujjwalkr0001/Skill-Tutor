# Module 11.3 — Live Multilingual Semantic Retrieval Evaluation

- **Dataset:** 4 multilingual queries x 4 candidates (`16` items, `2` relevant + `2` hard/unrelated negatives per query, including Hindi `'कढ़ाई सीखना'` -> English embroidery).
- **Model:** Live **Sarvam `embeddinggemma-2`** (`768-dim`, `is_simulated=False`).
- **Batch Latency:** `958.8 ms` for 16 texts.

| Method | Precision@2 | Recall@2 | MRR | False Rejection Rate@2 |
|---|---|---|---|---|
| `char_3gram` | `0.625` | `0.625` | `1.000` | `0.375` |
| `token_overlap` | `0.750` | `0.750` | `1.000` | `0.250` |
| `hybrid_semantic` (`0.65*emb + 0.20*3gram + 0.15*tok`) | `0.750` | `0.750` | `1.000` | `0.250` |
| **`sarvam_embed` (`embeddinggemma-2`)** | **`0.875`** | **`0.875`** | **`1.000`** | **`0.125`** |

## Key Finding
- **Pure `sarvam_embed` outperformed all baselines** (`P@2=0.875`, `FRR@2=0.125`, cutting false rejections in half vs `token_overlap` and by 3x vs `char_3gram`).
- Adding heavy lexical/3-gram weights (`0.35`) hurt on hard lexical negatives (e.g., `"Embroidery machine factory maintenance"`, `"Origami-inspired satellite solar arrays"`).
- Small evaluation sample (`n=4` queries); results are directional evidence, not statistically significant benchmarks.
