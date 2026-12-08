from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from app.extract import ExtractionError, ImageInput, extract, guess_mime


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.try_extract",
        description="Run MediClaro prescription/box extraction on local images.",
    )
    parser.add_argument(
        "images",
        nargs="+",
        type=Path,
        metavar="IMG",
        help="Path(s) to prescription or medicine box images (1 to 10).",
    )
    parser.add_argument(
        "--model",
        dest="model",
        default=None,
        metavar="ID",
        help="Optional Gemini model ID to use first.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    args = parse_args(argv)
    image_inputs = [
        ImageInput(data=path.read_bytes(), mime_type=guess_mime(path))
        for path in args.images
    ]

    started = time.perf_counter()
    try:
        result, model_used = extract(image_inputs, model=args.model)
    except ExtractionError as exc:
        print(exc.user_message, file=sys.stderr)
        print(f"reason: {exc.reason}", file=sys.stderr)
        return 2

    elapsed = time.perf_counter() - started
    print(f"model: {model_used}")
    print(f"elapsed: {elapsed:.2f}s")
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
