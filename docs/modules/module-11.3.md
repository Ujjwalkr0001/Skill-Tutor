# Module 11.3 — Sarvam-Powered Multilingual Semantic Intelligence, GraphRAG Integration and Durable Persistence

> **Status:** `COMPLETED (LIVE-VERIFIED)` — Sarvam `embeddinggemma-2` (`768-dim`), Neon `pgvector 0.8.7` native SQL `<=>` retrieval, Neo4j AuraDB strict TLSv1.3 (`certifi` CA bundle), and 2-process end-to-end restart persistence all **PASS**.
> **Default Flags:** `SARVAM_EMBEDDINGS_ENABLED=false`, `SOURCE_GROUNDED_GRAPHRAG_ENABLED=false`, `DURABLE_CURRICULUM_PERSISTENCE_ENABLED=false`
> **Architecture Graph:** [graph-11.3.dot](../graphs/graph-11.3.dot) | [graph-11.3.png](../graphs/graph-11.3.png)

## 1. Neo4j TLS Root Cause & Secure Fix
- **Root Cause:** Python/OpenSSL on Windows had `DefaultVerifyPaths(cafile=None, capath=None)`, causing `[SSLCertVerificationError] self-signed certificate in certificate chain` on port `7687`.
- **Fix:** `_ensure_strict_ca_bundle()` sets `SSL_CERT_FILE = certifi.where()` **only** when unset, keeping **full strict TLSv1.3 certificate & hostname verification ON** (zero `TrustAll`, zero `CERT_NONE`).
- **Live Proof:** `NEO4J_LIVE_OK=1`, `CERTIFI_TLS_OK=True TLSv1.3`, `PROCESS_1_OK neo4j_edge=True`, `CLEANUP_OK deleted_neo4j_nodes=2`.

## 2. Final 12-Item Acceptance Gate

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Secure Neo4j TLS connectivity | **PASS** | `certifi` CA bundle, TLSv1.3 verified (`NEO4J_LIVE_OK=1`) |
| 2 | Actual Neo4j node & relationship persistence | **PASS** | `upsert_procedural_edge()` -> `PROCESS_1_OK neo4j_edge=True` |
| 3 | Actual bounded graph expansion | **PASS** | `graph_status=FULLY_GROUNDED`, `[threading_needle -[:PREREQUISITE_OF]-> running_stitch]` |
| 4 | Sarvam `embeddinggemma-2` embeddings | **PASS** | Live 768-dim vectors (`is_simulated=False`) |
| 5 | Multilingual cross-lingual similarity | **PASS** | Hindi `'कढ़ाई सीखना'` -> English embroidery `0.8609` |
| 6 | Native Neon `pgvector 0.8.7` integration | **PASS** | `m11_3_pgvectors` native `vector(768)` + `<=>` SQL search |
| 7 | End-to-end 2-process GraphRAG restart | **PASS** | `PROCESS_2_OK plan_ku=ku_m11_3_e2e vec_top=vec_m11_3_e2e:0.8609 graph_status=FULLY_GROUNDED` |
| 8 | Actual multimedia artifact resolution | **PASS** | Verified in M11.2 real PNG/WAV/MP4/text tests |
| 9 | Durable curriculum persistence | **PASS** | Live 2-process Neon PostgreSQL JSONB reload |
| 10 | Learner ownership & version isolation | **PASS** | `wrong_plan=None`, `WRONG_OWNER_COUNT=0`, `wrong_graph_rels=0` |
| 11 | Existing protected regression tests | **PASS** | **`35 passed in 2.01s`** (Ruff: `All checks passed!`) |
| 12 | Zero additional background Gemma requests | **PASS** | `0` Gemma calls |
