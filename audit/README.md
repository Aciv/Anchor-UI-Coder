# UI2Code Standalone Audit

[Run instructions](../README.md#run-generation) · [Shared path definitions](../common/paths.py)

## Running and reviewing

Run from the ui2code project root. If a new-style output directory already exists, run the second command directly.

```bash
.venv/bin/python -m anchorUICoder manifest.json --output runs/demo
.venv/bin/python -m anchorUICoder.audit runs/demo
```

Generation writes `final/<page>/index.html` and local assets first. By default it produces no overview page, audit page, or compiled page screenshot. The source-attribute stage may use Chromium for text fitting. The standalone audit reads generation status and stage artifacts; it needs no detector weights or online model. A full audit requires local Chromium.

| What you want to check | Where to look | How to interpret it |
|---|---|---|
| Whether pages were delivered | `status.json` | Check `pages[page].state` and `errors`. Count only `generated` as generated, and check `fallback` separately for tree degradation |
| Whether the audit completed | `audit/status.json` | `pages` lists pages audited in this run. `errors` includes both upstream failures and audit exceptions; compare it with the root-level `errors` first |
| Difference between reference and rendering | `audit/index.html` | Reference image on the left, rendered page on the right. `tree_only` pages show only the reference |
| When positional evidence changed | `audit/<page>/tree.html` | Switch between the detection forest and semantic tree; inspect original boxes, predictions, the tree, and actual DOM along each node |
| Missing content or ordering anomalies | `audit/<page>/content.html` | Compare sibling elements and line counts. Unmatched groups need manual verification |
| CSS reference frame or occlusion doubts | `audit/<page>/consistency.html` | Inspect box extents and positioned ancestors. Warnings are investigation hints only |
| Numeric metrics and model usage | `audit/<page>/measurements.json` | `quality` is the summary and `slots.s1.displacement` has details. `tokens` comes from response files and includes cache replays, so it is not the current run's bill |

Content warnings remain in the measurements. Audit exceptions do not change generation status, overwrite pages, or request model fixes. When reusing a directory, trust the current run status; older files may remain on disk. Historical flat directories lack the new status format and staged inputs; use the original report for those.

## Tracing the same node

All readers use [PagePaths](../common/paths.py) to locate per-page files. Inspect the following files under `stages/<page>/` in order.

| Stage | Files | Questions to check |
|---|---|---|
| 01-forest | `reference.png`, `visual-forest.json`, `primary-forest.json`, `supplement.json`, and numbered images | Trace `source_id` back to detection results and confirm cropped content and `b` numbering |
| 02-layout | `semantic-tree.json`, `parent-review.json`, `leaf-review.json`, `parent-guard.json`, `reviewed-tree.json` | Track `n` IDs via `node_id` and later `r` paths via `id`. Check whether review changed bindings or predicted positions |
| 03-grounding | `model-plan.json` | Inspect usable boxes, positional evidence, source attributes, and crop ownership |
| 04-generation | `flow-view.json`, `assets.json`, `asset-sheet-*.png` | Inspect the final geometry hints and asset inventory |
| llm | `context.json`, `responses/` | Compare inputs and raw model responses for the three requests, then inspect the statically validated HTML |

The audit adds geometry relations in memory and writes `audit/<page>/tree.json` and `anchor-audit.json`. The exact fields sent to the model are those captured in the generation-time `context.json`. `bindings.json` covers only nodes with `data-t`; `valid` means the ID exists and is unique, while semantics and boundaries still require verification.

## Additional views

```bash
.venv/bin/python -m anchorUICoder.audit.leaf_audit runs/demo
.venv/bin/python -m anchorUICoder.audit.tree_audit runs/demo
```

The first command reads generation records and writes `audit/leaves.html`. The second requires a completed standalone audit and writes `audit/overlays/index.html` plus box-overlay images. Both are optional. Tree-only batches support tree audits and omit full-page measurements.

[Single-page evaluation](../README.md#optional-single-page-evaluation) and [offline benchmark evaluation](../evaluation/benchmark/README.md) have their own input conventions. When reporting displacement, always report measurable coverage too; unmeasured pages cannot be counted as zero displacement.
