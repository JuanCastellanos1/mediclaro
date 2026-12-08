from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TRUTH_DIR = ROOT / "eval" / "truth"
SPLIT_PATH = ROOT / "eval" / "split.json"
DEFAULT_SEED = "mediclaro-split-v1"


def _base_stem(truth_stem: str, truth_data: dict[str, Any]) -> str:
    source_image = truth_data.get("source_image")
    if isinstance(source_image, str) and source_image:
        return Path(source_image).stem
    if truth_stem.endswith("_blur"):
        return truth_stem[:-5]
    return truth_stem


def assign_split(base_stem: str, seed: str = DEFAULT_SEED) -> str:
    """Stable hash-based assignment: ~1/3 dev, ~2/3 test, independent of other files."""
    digest = hashlib.sha1(f"{seed}:{base_stem}".encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) % 3
    return "dev" if bucket == 0 else "test"


def build_split(
    truth_dir: Path = TRUTH_DIR,
    seed: str = DEFAULT_SEED,
) -> tuple[dict[str, list[str]], dict[str, dict[str, int]]]:
    groups: dict[str, dict[str, Any]] = {}

    if truth_dir.exists():
        for truth_path in sorted(truth_dir.glob("*.json")):
            data = json.loads(truth_path.read_text(encoding="utf-8"))
            stem = truth_path.stem
            base = _base_stem(stem, data)
            image_name = data.get("image") or f"{stem}.jpg"
            kind = str(data.get("kind") or "unknown")

            if base not in groups:
                groups[base] = {"kind": kind, "images": []}
            elif not stem.endswith("_blur"):
                # Prefer the source file's kind if both source and _blur exist
                groups[base]["kind"] = kind

            groups[base]["images"].append(image_name)

    split: dict[str, list[str]] = {"dev": [], "test": []}
    counts_by_kind: dict[str, dict[str, int]] = defaultdict(
        lambda: {"dev": 0, "test": 0}
    )

    for base in sorted(groups):
        group = groups[base]
        target = assign_split(base, seed=seed)
        member_images = sorted(group["images"])
        split[target].extend(member_images)
        counts_by_kind[group["kind"]][target] += len(member_images)

    split["dev"].sort()
    split["test"].sort()
    return split, dict(counts_by_kind)


def write_split(
    truth_dir: Path = TRUTH_DIR,
    output_path: Path = SPLIT_PATH,
    seed: str = DEFAULT_SEED,
) -> tuple[dict[str, list[str]], dict[str, dict[str, int]]]:
    split, counts_by_kind = build_split(truth_dir=truth_dir, seed=seed)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(split, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return split, counts_by_kind


def main() -> None:
    split, counts_by_kind = write_split()
    rel_out = SPLIT_PATH.relative_to(ROOT)
    print(f"Wrote {rel_out} (dev={len(split['dev'])}, test={len(split['test'])})")
    print("Counts per kind per set:")
    for kind in sorted(counts_by_kind):
        c = counts_by_kind[kind]
        print(f"  {kind:16s}  dev={c['dev']:3d}  test={c['test']:3d}")


if __name__ == "__main__":
    main()
