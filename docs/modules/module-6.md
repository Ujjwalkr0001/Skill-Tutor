# Module 6 — Source-Grounded Procedural Knowledge Graph, Dynamic Schema & Expected State Generation

## 1. Module Objective

Module 6 transforms Module 5 `MultimodalKnowledgeUnit`s into a source-grounded, learner-goal-isolated procedural knowledge graph with validated dynamic domain schema extensions, NetworkX prerequisite DAG analysis, `ExpectedState`, `ActionSpecification`, `SuccessCriterion`, `CommonMistake`/`Correction`, and `GraphChangeSet` contracts.

## 2. Components

- `enums.py` — Stable core ontology (`CoreNodeType`, `CoreRelationshipType`, `StatePhase`, `PrerequisiteType`, `ToleranceStatus`, `ResolutionDecision`, `GraphValidationStatus`).
- `profiling/` — `build_context_profile()` and versioned `SchemaRegistry` (blocks unsafe/malicious type names).
- `resolution/` — `normalize_entity_name()` (preserves case-sensitive code symbols) and `resolve_entity_candidates()` (never merges `Animation`/`Transition` or incompatible node types).
- `graph/dependency_graph.py` — NetworkX `DiGraph` prerequisite builder, bounded `detect_prerequisite_cycles()`, `identify_foundational_concepts()`, `get_transitive_prerequisites()`.
- `verification/` — `build_expected_state_and_action_spec()` (never fabricates screenshots or quantitative tolerances).
- `graph/graph_builder.py` — `build_procedural_graph_snapshot()` assembling nodes, edges, expected states, action specs, mistakes/corrections, and `GraphChangeSet`.
- `graph/neo4j_repository.py` — Official async **Neo4j** driver repository using strictly parameterized batch `UNWIND` Cypher and allowlisted labels/relationships.
- `router.py` — `POST /api/v1/learners/me/goals/{goal_id}/graph/build`.

## 3. Actual Verification Results (2026-12-26)

- `pytest tests/unit/test_module_01.py ... test_module_06.py tests/contracts/test_docstrings.py -v` → **47 passed in 4.18s**
- `pytest tests/integration/test_module_06_neo4j.py -v -s` (live Neo4j AuraDB `787da71f`) → **1 passed in 15.09s**
- Workflow diagram: [graph-6.png](../graphs/graph-6.png) ([graph-6.dot](../graphs/graph-6.dot))

## 4. Module 7 Integration Requirements

Module 7 (**Personalized Curriculum and Learning Path Generation**) consumes `ProceduralGraphSnapshot` and `GraphChangeSet` alongside Module 2's `LearnerContext` to organize concepts, prerequisites, procedures, and steps into personalized Modules → Lessons → Practical Tasks.
