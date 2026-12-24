# Offline Screenshot Evaluation

[Mathematical principles, sources, and a worked example for webpage displacement evaluation](DISPLACEMENT.md)

Run from the ui2code project root. Input directories are organized as `<page>/reference.png` and `<page>/<method>/render.png`. Crop the same viewport from the reference image using its top-left corner and width/height; do not scale oversized output back into the viewport. Smaller images must first be re-rendered at the original viewport size. No generation model is needed.

When using new-style UI2Code output, first run the [standalone audit](../../audit/README.md). Select only pages whose root `status.json` has `state == "generated"` and whose audit succeeded in this run. Take the reference image from `stages/<page>/01-forest/reference.png` and the generated image from `audit/<page>/compiled.png`. Organize inputs in the layout above, keep the failure list, and report success rate separately. Auditing does not automatically prepare multi-method evaluation sets.

## Reproducing the ten pages

The local OCR step uses a separate `.venv-uied` environment (Python 3.11, PaddleOCR 2.8.1, paddlepaddle 2.6.2). Its model directory contains `ch_PP-OCRv4_det_infer`, `ch_PP-OCRv4_rec_infer`, and `ch_ppocr_mobile_v2.0_cls_infer`. Scoring uses the project `.venv` (Python 3.14) plus an existing Python 3.14 environment with CPU `torch`, `torchvision`, and `pkg_resources` (in the original workspace this was `layer_detr/.venv`; set `TORCH_ENV` to any environment that provides these packages). For a new environment, install the packages from `requirements.txt` separately. The first CLIP run requires a cached OpenAI ViT-B/32 model. Aggregating existing matches does not require Torch or OCR.

```bash
set -e
R=runs/references-full38/compare
Z=runs/anchor-uicoder/metrics-ten
M=(ours design2code dcgen screen-full layout-full)
B=anchorUICoder.evaluation.benchmark
TORCH_ENV=/path/to/torch-environment
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv-uied/bin/python -m "$B.ocr" "$R" "$Z/ocr" --models runs/references-full38/ocr --methods "${M[@]}"
PYTHONPATH="$(realpath "$TORCH_ENV/lib/python3.14/site-packages")" OPENBLAS_NUM_THREADS=1 .venv/bin/python -m "$B.measure" "$R" "$Z" --methods "${M[@]}"
.venv/bin/python -m "$B.report" "$Z" --regions "$Z/regions.json"
.venv/bin/python -m "$B.view" "$R" "$Z" --regions "$Z/regions.json"
.venv/bin/python -m unittest "$B.test_metrics"
```

Use a new output directory when changing OCR models, page lists, or methods. For new data, omit `--regions` to run the automatic part of `report`, which outputs the five metrics, text content recall, text IoU, and text localization scores. With region annotations, additional layout and localization-by-category scores are reported. `view` requires a region file. An example region file is `runs/anchor-uicoder/metrics-ten/regions.json`; `width` is the proportional annotation canvas width, and `pages` maps each page to `reference` and each method, with `image` and `control` lists of `xyxy` rectangles. The ten-page boxes were estimated visually; approximate annotations and the generation script `annotations.py` are preserved, and must not be reused for newly generated pages.

## Definitions

- Migrated [Design2Code](https://github.com/NoviScl/Design2Code/blob/main/Design2Code/metrics/visual_score.py) scoring. Reference and prediction both use OCR on the same screenshot, with a long-edge detection limit of 1920. Text color is selected as the median RGB foreground using Otsu thresholding and edge-background polarity. This replaces the official DOM color extraction, HTML preprocessing, and re-rendering; resulting scores must be labeled as the screenshot/OCR variant.
- `Block` is the two-sided area ratio of successfully matched text boxes. Adjacent lines are attempted for merging; one-to-one matching uses character-sequence similarity, nearby context, and linear sum assignment, keeping pairs with similarity >= 0.5. `Text`, `Position`, and `Color` are, for matched pairs, the SequenceMatcher ratio, 1 minus the maximum normalized center difference over the two axes, and max(0, 1 - CIEDE2000 / 100), respectively. If there are no pairs, all four are zero. CLIP first inpaints the original OCR text regions with Telea, resizes the image to a square short side, and computes normalized feature cosine similarity with ViT-B/32. `Overall` is the mean of the five metrics.
- Content recall uses unmerged OCR lines with NFKC normalization, case folding, and whitespace removal, with a similarity threshold of >= 0.8. It first maximizes the number of matches and then maximizes similarity. Text lines include text inside images and do not imply editable text.
- [Sketch2Code](https://arxiv.org/abs/2410.16232)-style layout score. For OCR lines, primary media regions, and selected controls, take the union of rectangles in each category, compute mask IoU per category, and weight by the sum of the union areas on both sides. Primary media includes photos, main banners, thumbnails, and visible placeholders; ignores textures, general logos, and decorative icons. Controls include only main search fields, filter inputs, and prominent action buttons. Controls and images are both non-blind approximate boxes, not full component ground truth.
- Localization recall uses same-class one-to-one matching with IoU >= 0.5; text additionally requires content similarity >= 0.8. Images are evaluated only by position and size. The component denominator is the sum of instances across the three categories, which may include both controls and the text inside them; it is not equivalent to card or semantic-group recall. When the reference lacks a category, recall is empty; when both sides are empty, that category's IoU is empty. `pages.csv` uses raw ratios; `summary.csv` averages defined pages with equal weight and multiplies by 100; count columns are totals. `matches` records text boxes before and after scoring; `assignments.json` records pair indices of unmerged boxes (reference, generated).

## Position-weighted text F1 (separate experiment)

Run after `measure`:

```bash
.venv/bin/python -m anchorUICoder.evaluation.benchmark.spatial runs/anchor-uicoder/metrics-ten
```

This does not change the original five metrics or Layout IoU. It outputs `spatial-pages.csv` (ratios), `spatial-summary.csv` (per-page macro average, percentage scale), and `spatial-pairs.json` (`ref` and `pred` are zero-based indices into `gt` and `lines` in the `matches` files; `dx` and `dy` are pixel differences between generated and reference box centers).

Only unmerged OCR lines are used. Let N be the number of reference lines and M the number of generated lines. It uses the same normalization and 0.8 similarity threshold as content recall. First maximize the number of one-to-one pairs K, then maximize the position-weight sum S. Each pair has weight `max(0, 1 - max(|dx|, |dy|) / (tau * reference width))`. Both axes are scaled by width, avoiding overly lenient vertical tolerance on long pages. The main experiment uses tau=10%, with 5% and 15% reported separately. The score is 2S/(N+M), decomposing into 1 minus (N-K)/(N+M), (M-K)/(N+M), and 2(K-S)/(N+M). The three terms correspond to unmatched reference lines, unmatched generated lines, and displacement penalties. If neither side has any text, the metric is undefined and must not be treated as a perfect score; the batch runner explicitly reports an error in that case. This experimental metric does not measure image content, box dimensions, or DOM editability, and OCR misreads, line breaks, and text inside screenshots also affect the score. It is not an official ScreenCoder metric.
