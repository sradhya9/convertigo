"""Image conversion, compression, resizing, cropping, PDF export, and OCR engine."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageOps

from convertigo.config.constants import FileCategory
from convertigo.core.dependency_checker import find_tesseract_executable
from convertigo.core.file_detector import classify_extension
from convertigo.engines.base import (
    BaseEngine,
    ConversionError,
    ConversionRequest,
    ConversionResult,
    run_cancellable_subprocess,
)
from convertigo.utils.paths import build_safe_output_path


_TARGET_FORMAT_MAP = {
    "image_to_jpg": ("JPEG", ".jpg"),
    "image_to_png": ("PNG", ".png"),
    "image_to_webp": ("WEBP", ".webp"),
    "image_to_bmp": ("BMP", ".bmp"),
    "image_to_tiff": ("TIFF", ".tiff"),
}


def _flatten_to_rgb(img: Image.Image) -> Image.Image:
    """Convert any image mode (including alpha/palette) to opaque RGB on a white background."""
    if img.mode == "RGB":
        return img
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    return img.convert("RGB")


def _prepare_for_format(img: Image.Image, pil_format: str) -> Image.Image:
    if pil_format in ("JPEG", "BMP"):
        return _flatten_to_rgb(img)
    if img.mode == "P":
        return img.convert("RGBA")
    return img


class ImageEngine(BaseEngine):
    """Handles format conversions, compression, resizing, cropping, PDF export, and OCR."""

    supported_operations = (
        "images_to_pdf",
        "image_to_jpg",
        "image_to_png",
        "image_to_webp",
        "image_to_bmp",
        "image_to_tiff",
        "image_compress",
        "image_resize",
        "image_crop",
        "image_ocr",
    )

    def execute(self, request: ConversionRequest) -> ConversionResult:
        images = [p for p in request.input_files if classify_extension(p) == FileCategory.IMAGE]
        if not images:
            raise ConversionError("No supported image files found.")

        if request.operation_id == "images_to_pdf":
            return self._images_to_pdf(images, request)
        if request.operation_id in _TARGET_FORMAT_MAP:
            pil_fmt, ext = _TARGET_FORMAT_MAP[request.operation_id]
            quality = int(request.options.get("image_quality", 90))
            return self._convert_format(images, request, pil_fmt, ext, quality)
        if request.operation_id == "image_compress":
            return self._compress_images(images, request)
        if request.operation_id == "image_resize":
            return self._resize_images(images, request)
        if request.operation_id == "image_crop":
            return self._crop_images(images, request)
        if request.operation_id == "image_ocr":
            return self._ocr_images(images, request)

        raise ConversionError(f"Unsupported image operation: {request.operation_id}")

    def _images_to_pdf(self, images: list[Path], request: ConversionRequest) -> ConversionResult:
        rgb_pages: list[Image.Image] = []
        try:
            for idx, img_path in enumerate(images, start=1):
                request.check_cancelled()
                request.report_progress(int(((idx - 1) / len(images)) * 85), f"Loading {img_path.name}...")
                with Image.open(img_path) as opened:
                    transposed = ImageOps.exif_transpose(opened)
                    rgb_pages.append(_flatten_to_rgb(transposed).copy())

            if not rgb_pages:
                raise ConversionError("No readable images to convert to PDF.")

            suffix_tag = "_images" if len(rgb_pages) > 1 else ""
            output_path = build_safe_output_path(
                request.output_dir, stem=images[0].stem, extension=".pdf", suffix_tag=suffix_tag
            )
            first, rest = rgb_pages[0], rgb_pages[1:]
            first.save(
                output_path,
                "PDF",
                resolution=150.0,
                save_all=bool(rest),
                append_images=rest,
            )
        finally:
            for page in rgb_pages:
                page.close()

        request.report_progress(100, "Done")
        return ConversionResult(
            True, [output_path], f"Combined {len(images)} image(s) into {output_path.name}"
        )

    def _convert_format(
        self,
        images: list[Path],
        request: ConversionRequest,
        pil_format: str,
        extension: str,
        quality: int,
    ) -> ConversionResult:
        output_files: list[Path] = []
        clamped_quality = max(1, min(100, quality))

        for idx, img_path in enumerate(images, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(images)) * 90), f"Converting {img_path.name} to {pil_format}..."
            )
            with Image.open(img_path) as opened:
                transposed = ImageOps.exif_transpose(opened)
                prepared = _prepare_for_format(transposed, pil_format)

                same_dir = img_path.parent.resolve() == request.output_dir.resolve()
                same_ext = img_path.suffix.lower() == extension.lower()
                suffix_tag = "_converted" if (same_dir and same_ext) else ""
                out_path = build_safe_output_path(
                    request.output_dir, stem=img_path.stem, extension=extension, suffix_tag=suffix_tag
                )

                save_kwargs: dict[str, object] = {}
                if pil_format in ("JPEG", "WEBP"):
                    save_kwargs["quality"] = clamped_quality
                if pil_format == "JPEG":
                    save_kwargs["optimize"] = True

                prepared.save(out_path, pil_format, **save_kwargs)
                output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Converted {len(output_files)} image(s) to {pil_format}."
        )

    def _compress_images(self, images: list[Path], request: ConversionRequest) -> ConversionResult:
        quality = max(10, min(95, int(request.options.get("quality", 65))))
        output_files: list[Path] = []

        for idx, img_path in enumerate(images, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(images)) * 90), f"Compressing {img_path.name}..."
            )
            with Image.open(img_path) as opened:
                transposed = ImageOps.exif_transpose(opened)
                ext = img_path.suffix.lower()
                if ext in (".jpg", ".jpeg"):
                    pil_fmt, out_ext = "JPEG", ".jpg"
                    prepared = _flatten_to_rgb(transposed)
                    save_kwargs: dict[str, object] = {"quality": quality, "optimize": True}
                elif ext == ".webp":
                    pil_fmt, out_ext = "WEBP", ".webp"
                    prepared = _prepare_for_format(transposed, pil_fmt)
                    save_kwargs = {"quality": quality, "method": 6}
                elif ext == ".png":
                    pil_fmt, out_ext = "PNG", ".png"
                    # Quantize palette subtly at lower qualities for tangible PNG compression
                    if quality <= 70 and transposed.mode in ("RGB", "RGBA"):
                        colors = 256 if quality >= 45 else 128
                        prepared = transposed.quantize(colors=colors, method=Image.Quantize.FASTOCTREE)
                    else:
                        prepared = transposed
                    save_kwargs = {"optimize": True, "compress_level": 9}
                else:
                    # BMP/TIFF compress cleanly into WEBP or optimized TIFF
                    pil_fmt, out_ext = "WEBP", ".webp"
                    prepared = _prepare_for_format(transposed, pil_fmt)
                    save_kwargs = {"quality": quality}

                out_path = build_safe_output_path(
                    request.output_dir, img_path.stem, out_ext, suffix_tag="_compressed"
                )
                prepared.save(out_path, pil_fmt, **save_kwargs)
                output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Compressed {len(output_files)} image(s) (quality {quality}%)."
        )

    def _resize_images(self, images: list[Path], request: ConversionRequest) -> ConversionResult:
        mode = str(request.options.get("resize_mode", "percent"))
        percent = max(5, min(400, int(request.options.get("percent", 50))))
        target_w = int(request.options.get("width", 0))
        target_h = int(request.options.get("height", 0))
        keep_aspect = bool(request.options.get("keep_aspect", True))
        output_files: list[Path] = []

        for idx, img_path in enumerate(images, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(images)) * 90), f"Resizing {img_path.name}..."
            )
            with Image.open(img_path) as opened:
                transposed = ImageOps.exif_transpose(opened)
                orig_w, orig_h = transposed.size
                if mode == "dimensions" and (target_w > 0 or target_h > 0):
                    if keep_aspect:
                        if target_w > 0 and target_h > 0:
                            ratio = min(target_w / orig_w, target_h / orig_h)
                            new_w = max(1, int(round(orig_w * ratio)))
                            new_h = max(1, int(round(orig_h * ratio)))
                        elif target_w > 0:
                            new_w = target_w
                            new_h = max(1, int(round(orig_h * (target_w / orig_w))))
                        else:
                            new_h = target_h
                            new_w = max(1, int(round(orig_w * (target_h / orig_h))))
                    else:
                        new_w = target_w if target_w > 0 else orig_w
                        new_h = target_h if target_h > 0 else orig_h
                else:
                    scale = percent / 100.0
                    new_w = max(1, int(round(orig_w * scale)))
                    new_h = max(1, int(round(orig_h * scale)))

                resized = transposed.resize((new_w, new_h), Image.Resampling.LANCZOS)
                out_ext = img_path.suffix.lower() or ".png"
                out_path = build_safe_output_path(
                    request.output_dir, img_path.stem, out_ext, suffix_tag=f"_{new_w}x{new_h}"
                )
                resized.save(out_path)
                output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Resized {len(output_files)} image(s).")

    def _crop_images(self, images: list[Path], request: ConversionRequest) -> ConversionResult:
        crop_mode = str(request.options.get("crop_mode", "aspect"))
        aspect = str(request.options.get("aspect", "1:1"))
        margin_pct = max(0, min(45, int(request.options.get("margin_percent", 10))))
        output_files: list[Path] = []

        for idx, img_path in enumerate(images, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(images)) * 90), f"Cropping {img_path.name}..."
            )
            with Image.open(img_path) as opened:
                transposed = ImageOps.exif_transpose(opened)
                w, h = transposed.size
                if crop_mode == "margins":
                    dx = int(w * (margin_pct / 100.0))
                    dy = int(h * (margin_pct / 100.0))
                    box = (dx, dy, max(dx + 1, w - dx), max(dy + 1, h - dy))
                else:
                    ratios = {"1:1": 1.0, "16:9": 16.0 / 9.0, "4:3": 4.0 / 3.0, "3:2": 3.0 / 2.0}
                    target_ratio = ratios.get(aspect, 1.0)
                    current_ratio = w / max(1, h)
                    if current_ratio > target_ratio:
                        new_w = max(1, int(round(h * target_ratio)))
                        left = (w - new_w) // 2
                        box = (left, 0, left + new_w, h)
                    else:
                        new_h = max(1, int(round(w / target_ratio)))
                        top = (h - new_h) // 2
                        box = (0, top, w, top + new_h)

                cropped = transposed.crop(box)
                out_ext = img_path.suffix.lower() or ".png"
                out_path = build_safe_output_path(
                    request.output_dir, img_path.stem, out_ext, suffix_tag="_cropped"
                )
                cropped.save(out_path)
                output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Cropped {len(output_files)} image(s).")

    def _ocr_images(self, images: list[Path], request: ConversionRequest) -> ConversionResult:
        tesseract = find_tesseract_executable()
        if not tesseract:
            raise ConversionError(
                "Image OCR requires Tesseract OCR installed locally (tesseract.exe not found on PATH or Program Files)."
            )

        lang = str(request.options.get("ocr_lang", "eng")).strip() or "eng"
        output_files: list[Path] = []
        for idx, img_path in enumerate(images, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(images)) * 90), f"Running OCR on {img_path.name}..."
            )
            proc = run_cancellable_subprocess(
                [tesseract, str(img_path), "stdout", "-l", lang],
                request,
            )
            if proc.returncode != 0:
                raise ConversionError(f"Tesseract OCR failed on {img_path.name}: {proc.stderr.strip()}")
            out_txt = build_safe_output_path(
                request.output_dir, img_path.stem, ".txt", suffix_tag="_ocr"
            )
            out_txt.write_text(proc.stdout.strip(), encoding="utf-8")
            output_files.append(out_txt)

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Extracted OCR text from {len(output_files)} image(s)."
        )
