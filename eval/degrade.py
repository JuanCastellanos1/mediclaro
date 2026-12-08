from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import random
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
IMAGES_DIR = ROOT / "eval" / "images"
TRUTH_DIR = ROOT / "eval" / "truth"

ALL_OPS = (
    "gaussian_blur",
    "motion_blur",
    "rotate",
    "low_light",
    "jpeg_q20",
    "crop",
)

MOTION_KERNEL_5X5 = [
    0, 0, 0, 0, 0,
    0, 0, 0, 0, 0,
    1, 1, 1, 1, 1,
    0, 0, 0, 0, 0,
    0, 0, 0, 0, 0,
]


def _stem_rng(stem: str) -> random.Random:
    digest = hashlib.sha1(stem.encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _apply_op(
    img: Image.Image, op: str, rng: random.Random
) -> tuple[Image.Image, str]:
    if op == "gaussian_blur":
        radius = round(rng.uniform(2.5, 4.0), 2)
        return img.filter(ImageFilter.GaussianBlur(radius=radius)), f"gaussian_blur(r={radius})"

    if op == "motion_blur":
        kernel = ImageFilter.Kernel((5, 5), MOTION_KERNEL_5X5, scale=5)
        return img.filter(kernel), "motion_blur(5x5_h)"

    if op == "rotate":
        angle = round(rng.uniform(10.0, 25.0), 1)
        if rng.choice([True, False]):
            angle = -angle
        rotated = img.rotate(
            angle,
            resample=Image.Resampling.BICUBIC,
            expand=True,
            fillcolor=(180, 180, 180),
        )
        return rotated, f"rotate(deg={angle})"

    if op == "low_light":
        brightness = round(rng.uniform(0.45, 0.60), 2)
        contrast = 0.60
        out = ImageEnhance.Brightness(img).enhance(brightness)
        out = ImageEnhance.Contrast(out).enhance(contrast)
        return out, f"low_light(b={brightness},c={contrast})"

    if op == "jpeg_q20":
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=20)
        buf.seek(0)
        reloaded = Image.open(buf).convert("RGB")
        reloaded.load()
        return reloaded, "jpeg_reencode(q=20)"

    if op == "crop":
        frac = round(rng.uniform(0.08, 0.15), 3)
        side = rng.choice(["left", "right", "top", "bottom"])
        w, h = img.size
        left, top, right, bottom = 0, 0, w, h
        if side == "left":
            left = min(w - 1, int(w * frac))
        elif side == "right":
            right = max(1, w - int(w * frac))
        elif side == "top":
            top = min(h - 1, int(h * frac))
        else:
            bottom = max(1, h - int(h * frac))
        return img.crop((left, top, right, bottom)), f"crop({side},{round(frac * 100, 1)}%)"

    raise ValueError(f"Unknown degradation op: {op}")


def degrade_image(
    img: Image.Image, stem: str
) -> tuple[Image.Image, list[str], int]:
    rng = _stem_rng(stem)
    chosen_ops = rng.sample(ALL_OPS, 2)
    out = img.convert("RGB")
    applied_desc: list[str] = []
    save_quality = 85
    for op in chosen_ops:
        out, desc = _apply_op(out, op, rng)
        applied_desc.append(desc)
        if op == "jpeg_q20":
            save_quality = 20
    return out, applied_desc, save_quality


def degrade_one(
    image_path: Path,
    truth_path: Path,
    images_dir: Path,
    truth_dir: Path,
    force: bool = False,
) -> tuple[Path, Path] | None:
    stem = image_path.stem
    blur_img_path = images_dir / f"{stem}_blur.jpg"
    blur_truth_path = truth_dir / f"{stem}_blur.json"

    if not force and blur_img_path.exists() and blur_truth_path.exists():
        return None

    with Image.open(image_path) as src_img:
        degraded_img, ops_desc, save_quality = degrade_image(src_img, stem)

    degraded_img.save(blur_img_path, format="JPEG", quality=save_quality)

    orig_truth = json.loads(truth_path.read_text(encoding="utf-8"))
    blur_truth = copy.deepcopy(orig_truth)
    orig_image_name = orig_truth.get("image") or image_path.name
    blur_truth["image"] = blur_img_path.name
    blur_truth["source_image"] = orig_image_name
    blur_truth["tier"] = "blurred"

    ops_note = f"degraded: {', '.join(ops_desc)}"
    existing_notes = blur_truth.get("notes")
    if existing_notes:
        blur_truth["notes"] = f"{existing_notes}; {ops_note}"
    else:
        blur_truth["notes"] = ops_note

    blur_truth_path.write_text(
        json.dumps(blur_truth, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return blur_img_path, blur_truth_path


def degrade_all(
    images_dir: Path = IMAGES_DIR,
    truth_dir: Path = TRUTH_DIR,
    force: bool = False,
) -> tuple[list[tuple[Path, Path]], list[str]]:
    created: list[tuple[Path, Path]] = []
    skipped: list[str] = []

    if not images_dir.exists():
        return created, skipped

    for image_path in sorted(images_dir.glob("*.jpg")):
        stem = image_path.stem
        if stem.endswith("_blur"):
            continue
        truth_path = truth_dir / f"{stem}.json"
        if not truth_path.exists():
            continue
        result = degrade_one(
            image_path=image_path,
            truth_path=truth_path,
            images_dir=images_dir,
            truth_dir=truth_dir,
            force=force,
        )
        if result is None:
            skipped.append(stem)
        else:
            created.append(result)
    return created, skipped


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create deterministic degraded (_blur) copies of eval images and truth."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing _blur images and truth files.",
    )
    args = parser.parse_args()

    created, skipped = degrade_all(force=args.force)
    print(f"Degraded {len(created)} image(s); skipped {len(skipped)} existing.")
    for img_path, truth_path in created:
        rel_img = img_path.relative_to(ROOT)
        rel_truth = truth_path.relative_to(ROOT)
        print(f"  {rel_img}  ->  {rel_truth}")


if __name__ == "__main__":
    main()
