# anchorUICoder

Convert webpage screenshots into standalone web pages implemented in HTML/CSS by constructing a semantic layout tree from the screenshot and detection boxes.

Core workflow:

1. Build a visual containment forest from the detection boxes, separating high-confidence primary boxes from lower-scoring supplementary boxes.
2. The model reads the full-page screenshot and numbered crops to produce an initial semantic tree; an independent review stage checks suspicious bindings and fills in missing positions.
3. The program measures colors, text, artwork crops, and other attributes from the source image, and assembles a layout tree with geometric and appearance evidence.
4. The model outputs the complete HTML and inline CSS in one pass; the program performs static validation and organizes local assets.
5. Optionally render pages offline for auditing and screenshot-metric evaluation.

## Requirements

- **Python >= 3.10**
- **Python packages**: see [requirements.txt](requirements.txt)
  - `PyYAML`, `openai`, `httpx`: configuration loading and OpenAI-compatible API calls;
  - `Pillow`: screenshot loading, crop export, and asset sheets;
  - `playwright`: local browser rendering and DOM measurements;
  - `numpy`: text pixel measurements and screenshot metrics;
  - `opencv-python-headless`: offline auditing and screenshot metrics.
- **Browser**: a local `chromium` or `google-chrome` executable is required. Alternatively, run `playwright install chromium` to use Playwright's bundled Chromium. Both text fitting during generation and auditing require a browser.
- **Fonts**: common fonts such as DejaVu Sans and Noto Sans are recommended. Asset sheets and text fitting fall back to available fonts.
- **Detector (only needed for fresh detection)**: this repository does not depend on `torch` and does not include detector model code or weights. Before generation, either provide existing detection results or install UI Detector (distribution name `ui-detector`, import name `detector`, source directory `uiDetector`) with its release weights `checkpoints/rescore-detr.pt` (default, with Rescore enabled) or `checkpoints/rf-detr.pt`. UI Detector includes image preprocessing, model execution, and dependencies such as `torch`/`torchvision`. The detection adapter `pipeline/detection/detect_screenshots.py` only calls the public `detector.Predictor` API and passes screenshot paths to the detector; the detector can be installed in the current environment or in a separate environment selected with `--detector-python`.
- **Model API**: an OpenAI-compatible Chat Completions endpoint that supports multimodal image inputs and non-streaming responses.

## Installation

```bash
git clone <your-repository-url> anchorUICoder
cd anchorUICoder
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

If Chrome/Chromium is not installed on the system:

```bash
playwright install chromium
```

Offline benchmark evaluation has additional dependencies; see [evaluation/benchmark/requirements.txt](evaluation/benchmark/requirements.txt) and the [offline evaluation guide](evaluation/benchmark/README.md). They are not required for the basic generation workflow.

> The Python package name is `anchorUICoder`. Clone or keep the repository directory named `anchorUICoder` so that `python -m anchorUICoder` resolves correctly, or pass the parent directory through `PYTHONPATH` as shown below.

## Configure the model API

The bundled [llm/config.yaml](llm/config.yaml) points to a local gateway by default:

```yaml
base_url: http://127.0.0.1:8787/v1
model: ui2code
html_model: ui2code-html
api_key: local
```

`api_key: local` is only a non-empty placeholder. To connect directly to a real service, provide a real API key and actual model names. Environment variables are recommended; do not edit or commit real secrets:

```bash
export UI2CODE_LLM_BASE_URL="https://api.example.com/v1"
export UI2CODE_LLM_API_KEY="your-real-api-key"
export UI2CODE_LLM_MODEL="your-model-name"
export UI2CODE_LLM_HTML_MODEL="your-html-model-name"   # optional
```

You can also use a personal YAML file (`config.local.yaml` is ignored by `.gitignore`):

```yaml
# anchorUICoder/config.local.yaml
base_url: https://api.example.com/v1
api_key: your-real-api-key
model: your-model
html_model: your-html-model
```

```bash
export UI2CODE_LLM_CONFIG=/absolute/path/to/anchorUICoder/config.local.yaml
```

Notes:

- Configuration precedence: command-line options (`--port`, `--timeout`, `--html-max-tokens`) > `UI2CODE_LLM_*` environment variables > personal YAML from `UI2CODE_LLM_CONFIG` > bundled `llm/config.yaml`.
- When only `model` is overridden and `html_model` is not specified, all stages use `model`.
- `base_url` must be an HTTP(S) base URL without username/password, query string, or fragment; the SDK appends `/chat/completions` automatically.
- For all supported environment variables and cache rules, see [llm/config.py](llm/config.py).

## Prepare inputs

### 1. manifest.json

Create a JSON object mapping page IDs to screenshot paths. Relative paths are resolved from the current working directory:

```json
{
  "sample": "data/example.png"
}
```

Keeping test screenshots under `data/` is recommended; this directory is ignored by `.gitignore`.

### 2. Detection results

By default, the pipeline expects one detection file per page at `<output>/detections/<page-id>.json`, for example `runs/demo/detections/sample.json`. Format:

```json
{
  "width": 1440,
  "height": 1200,
  "detections": [
    {
      "id": "0",
      "kind": "block",
      "bbox": [120, 80, 420, 160],
      "score": 0.91
    }
  ]
}
```

- `width` and `height` must match the screenshot dimensions;
- `bbox` uses source-image pixel coordinates `[left, top, right, bottom]`;
- the pipeline uses candidates with `score >= 0.25`, treats `score >= 0.30` as primary boxes, and keeps scores below 0.30 as supplementary candidates for the review stage;
- if every page already has a detection file, the detector is skipped and the cache is reused.

When no detection results are precomputed, the program generates detection files through `detector.Predictor`. If `ui-detector` is installed in the current environment:

```bash
python -m anchorUICoder manifest.json --output runs/demo \
  --checkpoint /path/to/uiDetector/checkpoints/rescore-detr.pt \
  --jobs 4
```

If `ui-detector` is installed in a separate environment:

```bash
python -m anchorUICoder manifest.json --output runs/demo \
  --detector-python /path/to/python-with-ui-detector \
  --checkpoint /path/to/uiDetector/checkpoints/rescore-detr.pt \
  --jobs 4
```

`--checkpoint` must be a UI Detector release checkpoint (`rescore-detr.pt` or `rf-detr.pt`); older detector weights and raw training checkpoints are incompatible. In the original workspace layout, the default weights are the sibling `uiDetector/checkpoints/rescore-detr.pt` checkout, and the default detector interpreter is `uiDetector/.venv/bin/python` if it exists; otherwise the current interpreter is used. For other installations, pass `--detector-python` and `--checkpoint` explicitly. The detector always uses fixed-width buckets and selects the patch size automatically from the image width by default (Rescore-DETR uses Patch12 when width > 960 and Patch16 otherwise; RF-DETR uses Patch16). Results are written to `<output>/detections/<page-id>.json`.

The detection environment needs a CPU- or CUDA-matched `torch` and `torchvision` installation before installing UI Detector:

```bash
python -m pip install -e /path/to/uiDetector
```

The installed Python import name is `detector`. Checkpoint files are not included in the repository; place them under `uiDetector/checkpoints/` or pass their paths with `--checkpoint`.

## Run generation

This package's import name is `anchorUICoder`, so Python must be able to find it from the **parent directory of the repository**. Assuming the repository directory is named `anchorUICoder` and the virtual environment is active:

```bash
# Run from the parent directory containing anchorUICoder/
cd /path/to
python -m anchorUICoder anchorUICoder/manifest.json \
  --output anchorUICoder/runs/demo \
  --jobs 4
```

You can also stay in the repository root and add the parent directory to `PYTHONPATH`:

```bash
cd /path/to/anchorUICoder
PYTHONPATH="$(dirname "$PWD")" python -m anchorUICoder \
  manifest.json --output runs/demo --jobs 4
```

Common options:

| Option | Description |
|---|---|
| `--output` | Required; output directory |
| `--jobs` | Number of pages processed concurrently; default 4 |
| `--tree-only` | Stop after semantic tree generation, asset export, and generation-input preview; do not request final HTML |
| `--detector-python` | Python interpreter for an external detector environment |
| `--checkpoint` | Detector checkpoint path |
| `--port` | Override `base_url` with the local gateway on the given port |
| `--timeout` | Timeout in seconds for a single model request |
| `--html-max-tokens` | Output token limit for the final HTML request |

Results are written under `--output`. Reusing an output directory reuses cached detections and validated model responses; if screenshots, models, or detection settings change, use a new output directory to avoid stale cache entries.

### Output layout

```text
runs/demo/
├── status.json                         Page status and failure reasons
├── detections/sample.json              Detection cache
├── logs/detector.log                   Written when fresh detection runs
├── stages/sample/
│   ├── 01-forest/                      Source image, visual forest, numbered crops
│   ├── 02-layout/                      Semantic tree, review input, reviewed tree
│   ├── 03-grounding/model-plan.json    Full layout tree and measurements
│   ├── 04-generation/                  Asset inventory, asset sheets, generation input
│   └── llm/                            context.json and responses/ raw responses
├── final/sample/                       index.html and assets/
└── audit/                              Created only when auditing is run
```

`status.json` records per-page states (`generated` or `tree_only`) under `pages` and failed pages under `errors`. The default command does not compile page screenshots or run audits automatically.

## Optional: standalone audit

After generation, you can run a read-only check on an existing output directory. It does not call models, re-run detection, or modify generation state:

```bash
python -m anchorUICoder.audit runs/demo
python -m anchorUICoder.audit.leaf_audit runs/demo
python -m anchorUICoder.audit.tree_audit runs/demo
```

Auditing requires local Chromium/Chrome. A full audit produces `audit/index.html`, page screenshots `compiled.png`, `measurements.json`, content checks, DOM bindings, and consistency reports. See [audit/README.md](audit/README.md).

## Optional: single-page evaluation

Without a detector, gateway, or model requests, compare a reference image against local HTML/PNG:

```bash
python -m anchorUICoder.evaluation reference.png final/sample/index.html --output runs/eval/html
python -m anchorUICoder.evaluation reference.png candidate.png --output runs/eval/image
```

Outputs `render.png` and `metrics.json`, rendering local HTML in a viewport matching the reference image size with external requests disabled. See the metric definitions in [evaluation/benchmark/README.md](evaluation/benchmark/README.md).

## Tests

Run the core offline tests from the repository root:

```bash
PYTHONPATH="$(dirname "$PWD")" python -m unittest \
  anchorUICoder.test_workflow \
  anchorUICoder.llm.test_client \
  anchorUICoder.llm.test_config \
  anchorUICoder.pipeline.generation.test_document \
  anchorUICoder.pipeline.generation.test_coverage \
  anchorUICoder.pipeline.layout.test_grounding \
  anchorUICoder.pipeline.detection.test_detect_screenshots
```

Offline benchmark tests require installing the dependencies in `evaluation/benchmark/requirements.txt`, then run:

```bash
PYTHONPATH="$(dirname "$PWD")" python -m unittest \
  anchorUICoder.evaluation.benchmark.test_metrics
```

## Further documentation

- [audit/README.md](audit/README.md): how to read the standalone audit report
- [evaluation/benchmark/README.md](evaluation/benchmark/README.md): offline screenshot benchmark evaluation
- [evaluation/benchmark/DISPLACEMENT.md](evaluation/benchmark/DISPLACEMENT.md): displacement metric definition and edge cases
- [evaluation/benchmark/PHASE_CORRELATION.md](evaluation/benchmark/PHASE_CORRELATION.md): math derivation for phase correlation

Research notes and experiment artifacts from the original development workspace (such as `AGENT.md`, `explore.md`, `runs/`, and internal design docs) are not included in this repository. Basic usage is documented in this README.

## License

This project is released under the MIT License. See [LICENSE](LICENSE).
