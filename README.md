# Anchor-UI-Coder

Anchor-UI-Coder reconstructs a webpage from a screenshot as a standalone HTML file with inline CSS and local assets. It uses bounding boxes from [UI Detector](https://github.com/Aciv/UI-Detector) as spatial anchors, so the vision-language model can refer to elements by ID instead of estimating their coordinates.

The [layout displacement metric](#layout-displacement) measures how far local content shifts between the input screenshot and the rendered page, without requiring the original DOM.

<!-- Demo: capture the generated page at the same viewport as the input. Remove the comment markers to show the comparison.

| Input screenshot | Rendered HTML/CSS |
| :---: | :---: |
| ![Original webpage](docs/images/input.png) | ![Generated page rendered in Chromium](docs/images/rendered.png) |

-->

## Architecture

<!-- ![Anchor-UI-Coder pipeline](docs/images/architecture.png) -->

The pipeline groups nested boxes into a layout tree. The model matches numbered crops to elements in the full screenshot, then a separate review pass checks ambiguous matches and fills in missing positions.

The pipeline measures colors and text dimensions, extracts image assets, and attaches them to the corresponding nodes. The model then generates the complete HTML and CSS in one pass.

## Layout displacement

A page can reproduce the right text, colors, and images while placing an entire section too low. To measure this shift, we sample textured areas of the reference screenshot and estimate local translations using phase correlation. We check each estimate against neighboring samples and the rendered image.

| Metric | Interpretation |
| --- | --- |
| Normalized displacement ↓ | Mean shift magnitude over valid samples, normalized by the nominal window half-diagonal and clipped per sample at 1. |
| Offset coverage ↑ | Fraction of textured reference samples with a valid displacement estimate. |

Read both values together. If a section is missing, its samples may fail validation and lower coverage without increasing the displacement score.

The **cumulative displacement curve** shows how much each part of a long page contributes to the final score. Its endpoint equals the mean normalized displacement. A steep segment can reflect larger shifts, more valid samples, or both.

<!-- ![Local displacement vectors and cumulative displacement by page depth](docs/images/displacement.png) -->

[Metric definition](evaluation/benchmark/DISPLACEMENT.md) · [Calculation steps](evaluation/benchmark/DISPLACEMENT_FLOW.md) · [Implementation](evaluation/benchmark/displacement.py)

## Quick start

Use Python 3.10+ for generation, or Python 3.11+ if running UI Detector in the same environment.

```bash
git clone https://github.com/Aciv/Anchor-UI-Coder.git anchorUICoder
cd anchorUICoder
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
playwright install chromium
```

### Configure the model API

The bundled [llm/config.yaml](llm/config.yaml) points to a local gateway by default:

```yaml
base_url: http://127.0.0.1:8787/v1
model: ui2code
html_model: ui2code-html
api_key: local
```

`api_key: local` is a placeholder. To use an OpenAI-compatible API with image support, set your provider’s base URL, API key and model IDs. Environment variables are recommended. Never commit real credentials.

```bash
export UI2CODE_LLM_BASE_URL="https://api.example.com/v1"
export UI2CODE_LLM_API_KEY="your-real-api-key"
export UI2CODE_LLM_MODEL="your-model-name"
export UI2CODE_LLM_HTML_MODEL="your-html-model-name"   # optional
```

Alternatively, use a personal YAML file (`config.local.yaml` is ignored by Git):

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

### Install UI Detector

[UI Detector](https://github.com/Aciv/UI-Detector) supplies the bounding boxes used as layout anchors. Skip this step if you already have cached detections for every input screenshot.

From the `anchorUICoder/` directory, with the Python 3.11+ environment activated, install the detector and download the Rescore-DETR weights from [Hugging Face](https://huggingface.co/Aciv/UI-Detector):

```bash
git clone https://github.com/Aciv/UI-Detector.git ./uiDetector
python -m pip install torch torchvision
python -m pip install -e ./uiDetector
hf download Aciv/UI-Detector rescore-detr.pt --local-dir ./uiDetector/checkpoints
```

For CUDA, use the [PyTorch installation selector](https://pytorch.org/get-started/locally/) for the `torch` and `torchvision` command. To use the RF-DETR baseline, replace `rescore-detr.pt` with `rf-detr.pt` in both the download and generation commands.

### Generate a page

Save a screenshot as `screenshot.png` in `anchorUICoder/`. The pipeline runs detection automatically before generating HTML.

```bash
printf '%s\n' '{"sample":"screenshot.png"}' > manifest.json
PYTHONPATH="$(dirname "$PWD")" python -m anchorUICoder manifest.json \
  --output runs/demo --checkpoint ../uiDetector/checkpoints/rescore-detr.pt
```

If UI Detector is installed in a separate environment, add `--detector-python /path/to/detector-env/bin/python` to the generation command.

Open `runs/demo/final/sample/index.html` in a browser. Keep the adjacent `assets/` directory with the HTML file.

The pipeline reuses `runs/demo/detections/sample.json` when present. For the same screenshot, you can omit `--checkpoint` on subsequent runs. Use a new output directory when changing the screenshot or detector weights.

[Rendering audit](audit/README.md) · [Evaluation](evaluation/benchmark/README.md) · [MIT License](LICENSE)
