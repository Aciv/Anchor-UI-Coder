"""Run model-guided layout reconstruction from screenshots to standalone HTML."""

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from playwright.sync_api import Error as BrowserError

from .llm import CONFIG
from .common.files import _save_json
from .common.paths import PagePaths

PIPELINE_ERRORS = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    subprocess.CalledProcessError,
    BrowserError,
)


def _call(args, logfile):
    logfile.parent.mkdir(parents=True, exist_ok=True)
    with logfile.open("w") as log:
        subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, check=True)


# The sibling UI Detector project is used only for fresh screenshot exports.
DETECTOR_ROOT = Path(__file__).resolve().parents[3] / "uiDetector"
DEFAULT_CHECKPOINT = DETECTOR_ROOT / "checkpoints/rescore-detr.pt"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description=__doc__,
        epilog="Default: Rescore-DETR, fixed_width 0.25, leaf conflict review, compact HTML/CSS. Cached detections are reused.",
    )
    parser.add_argument(
        "manifest", type=Path, help="JSON object mapping page names to screenshots"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--detector-python",
        type=Path,
        help="Python environment with ui-detector installed (default: sibling uiDetector venv if present, else current interpreter)",
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        help="UI Detector release checkpoint (default: sibling uiDetector/checkpoints/rescore-detr.pt)",
    )
    parser.add_argument(
        "--port", type=int, help="Override base_url with the local gateway on this port"
    )
    parser.add_argument("--timeout", type=int, default=CONFIG.timeout)
    parser.add_argument("--html-max-tokens", type=int, default=CONFIG.html_max_tokens)
    parser.add_argument(
        "--tree-only",
        action="store_true",
        help="Stop after independent review, tree and crop export. No HTML request.",
    )
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args(argv)
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    for name in ("jobs", "html_max_tokens", "timeout"):
        if getattr(args, name) <= 0:
            parser.error(f"--{name.replace('_', '-')} must be positive")
    if args.detector_python is None:
        sibling = DETECTOR_ROOT / ".venv/bin/python"
        args.detector_python = sibling if sibling.is_file() else Path(sys.executable)
    args.checkpoint = args.checkpoint or DEFAULT_CHECKPOINT
    return args


def main():
    from .staged import run

    return run_batch(parse_args(), run)


def run_batch(args, worker, *, detect=True, check_cache=True):
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)

    # stage 1
    shots = json.loads(args.manifest.read_text())
    detections = {key: PagePaths(root, key).detection for key in shots}
    if detect and not all(path.is_file() for path in detections.values()):
        missing = [
            option
            for option, path in (
                ("--detector-python", args.detector_python),
                ("--checkpoint", args.checkpoint),
            )
            if not path or not path.is_file()
        ]
        if missing:
            raise SystemExit("Fresh detection requires " + " and ".join(missing))
        _call(
            [
                str(args.detector_python.absolute()),
                str(Path(__file__).parent / "pipeline/detection/detect_screenshots.py"),
                str(args.checkpoint.resolve()),
                str(args.manifest.resolve()),
                str(root / "detections"),
            ],
            root / "logs" / "detector.log",
        )
    elif detect and check_cache:
        for key in shots:
            cached = json.loads(detections[key].read_text())
            mode = (cached.get("resize") or cached.get("transform") or {}).get("mode")
            cutoff = cached.get("min_score", cached.get("threshold"))
            checkpoint = cached.get("checkpoint")
            if checkpoint and Path(checkpoint).resolve() != args.checkpoint.resolve():
                print(
                    f"{key}: reusing cached checkpoint {checkpoint}, requested {args.checkpoint}. Use a new output directory to regenerate.",
                    flush=True,
                )
            if mode != "fixed_width" or cutoff is None or cutoff > 0.25:
                print(
                    f"{key}: reusing cached detections (resize={mode}, cutoff={cutoff}). "
                    "Full fixed_width 0.25 coverage is unconfirmed. Use a new output "
                    "directory to regenerate.",
                    flush=True,
                )
    pages, errors = {}, {}
    with ThreadPoolExecutor(max_workers=args.jobs) as executor:
        tasks = {
            executor.submit(worker, key, image, root, args): key
            for key, image in shots.items()
        }
        for task in as_completed(tasks):
            key = tasks[task]
            try:
                pages[key] = task.result()
                print(
                    key, pages[key].get("fallback") or pages[key]["state"], flush=True
                )
            except PIPELINE_ERRORS as error:
                errors[key] = str(error)
                print(key, error, flush=True)
    _save_json(root / "status.json", {"pages": pages, "errors": errors})
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
