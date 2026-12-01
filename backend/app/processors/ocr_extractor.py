"""
OCR Extractor using Tesseract and Pillow.
Handles optical character recognition for scanned PDFs and raster images (PNG, JPEG).
"""
import os
import shutil
import logging
from pathlib import Path
from typing import List, Union, Tuple
from PIL import Image, ImageOps, UnidentifiedImageError
import pytesseract

from app.core.config import get_settings
from app.core.exceptions import DocumentProcessingException

logger = logging.getLogger("idp.processors.ocr")
settings = get_settings()

# Enforce Pillow decompression-bomb guard aligned with configurable cap
Image.MAX_IMAGE_PIXELS = settings.MAX_IMAGE_PIXELS


def _prepare_image_for_ocr(image: Image.Image) -> Tuple[Image.Image, bool]:
    """
    Applies safe EXIF orientation normalization so rotated phone captures read upright.
    Returns `(prepared_image, created_copy)` so temporary copies are closed by caller.
    """
    try:
        transposed = ImageOps.exif_transpose(image)
        if transposed is not None and transposed is not image:
            return transposed, True
    except Exception:
        pass
    return image, False


class OCRExtractor:
    """
    Handles optical character recognition using Tesseract OCR.
    """

    def __init__(self):
        self._configure_tesseract()

    def _configure_tesseract(self) -> None:
        """
        Configures the Tesseract binary path if provided in settings, on system PATH,
        or in standard Windows install locations when running on Windows.
        """
        cfg = get_settings()
        if cfg.TESSERACT_CMD and os.path.exists(cfg.TESSERACT_CMD):
            pytesseract.pytesseract.tesseract_cmd = cfg.TESSERACT_CMD
            logger.info("Configured Tesseract binary from settings: %s", cfg.TESSERACT_CMD)
        elif shutil.which("tesseract"):
            logger.info("Found Tesseract binary on system PATH")
        elif os.name == "nt":
            # Check standard Windows install paths only when running on Windows and not on PATH
            common_paths = [
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
            ]
            for p in common_paths:
                if os.path.exists(p):
                    pytesseract.pytesseract.tesseract_cmd = p
                    logger.info("Discovered Tesseract binary at: %s", p)
                    break

    def is_available(self) -> bool:
        """
        Verifies if the Tesseract binary is accessible and executable.
        """
        cfg = get_settings()
        if not cfg.OCR_ENABLED:
            return False
        if cfg.TESSERACT_CMD and os.path.exists(cfg.TESSERACT_CMD):
            pytesseract.pytesseract.tesseract_cmd = cfg.TESSERACT_CMD
        try:
            version = pytesseract.get_tesseract_version()
            return bool(version)
        except Exception:
            return False

    def extract_text_from_image(self, image_or_path: Union[Path, Image.Image]) -> str:
        """
        Extracts raw text from a single Pillow Image or image file path,
        enforcing pixel-count decompression bomb limits, EXIF orientation,
        and bounded execution timeout.
        """
        cfg = get_settings()
        if not self.is_available():
            raise RuntimeError(
                "Tesseract OCR is not installed or not configured on the system. "
                "Please configure TESSERACT_CMD or install Tesseract OCR."
            )

        opened_locally = False
        if isinstance(image_or_path, (str, Path)):
            path = Path(image_or_path)
            if not path.exists():
                raise FileNotFoundError(f"Image file not found at: {path}")
            try:
                image = Image.open(str(path))
                opened_locally = True
            except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError) as exc:
                raise DocumentProcessingException(
                    message=f"Image '{path.name}' failed safety validation or is unreadable.",
                    stage="ocr_image_validation",
                    details={"filename": path.name, "reason": type(exc).__name__},
                ) from exc
        else:
            image = image_or_path

        prepared_image, prepared_copy = _prepare_image_for_ocr(image)
        timeout_sec = float(getattr(cfg, "OCR_TIMEOUT_SECONDS", 30.0))

        try:
            pixels = int(prepared_image.width) * int(prepared_image.height)
            if pixels > int(cfg.MAX_IMAGE_PIXELS):
                raise DocumentProcessingException(
                    message=f"Image dimensions ({prepared_image.width}x{prepared_image.height}) exceed safe limit ({cfg.MAX_IMAGE_PIXELS} pixels).",
                    stage="ocr_image_validation",
                    details={"pixels": pixels, "max_pixels": cfg.MAX_IMAGE_PIXELS},
                )
            text = pytesseract.image_to_string(
                prepared_image,
                lang=cfg.OCR_LANGUAGE,
                timeout=timeout_sec,
            )
            cleaned = (text or "").strip()
            # Bounded fallback ONLY when default segmentation returns empty on skewed/low-contrast scans
            if not cleaned:
                gray_img = None
                try:
                    gray_img = ImageOps.autocontrast(ImageOps.grayscale(prepared_image))
                    fallback_text = pytesseract.image_to_string(
                        gray_img,
                        lang=cfg.OCR_LANGUAGE,
                        config="--psm 6",
                        timeout=timeout_sec,
                    )
                    cleaned = (fallback_text or "").strip()
                finally:
                    if gray_img is not None:
                        try:
                            gray_img.close()
                        except Exception:
                            pass
            return cleaned
        except DocumentProcessingException:
            raise
        except RuntimeError as exc:
            if "timeout" in str(exc).lower():
                raise DocumentProcessingException(
                    message=f"OCR execution timed out after {timeout_sec:.1f}s.",
                    stage="ocr_timeout",
                    details={"timeout_seconds": timeout_sec},
                ) from exc
            logger.error("OCR runtime error: %s", exc, exc_info=True)
            raise DocumentProcessingException(
                message=f"OCR execution failed: {exc}",
                stage="ocr_execution",
                details={"reason": type(exc).__name__},
            ) from exc
        except pytesseract.TesseractError as exc:
            logger.error("Tesseract error: %s", exc, exc_info=True)
            raise DocumentProcessingException(
                message=f"Tesseract OCR engine error: {exc}",
                stage="ocr_execution",
                details={"reason": "TesseractError"},
            ) from exc
        except (Image.DecompressionBombError, OSError) as exc:
            raise DocumentProcessingException(
                message="Image pixel volume or format rejected by OCR decoder.",
                stage="ocr_image_validation",
                details={"reason": type(exc).__name__},
            ) from exc
        except Exception as exc:
            logger.error("OCR execution error: %s", exc, exc_info=True)
            raise exc
        finally:
            if prepared_copy:
                try:
                    prepared_image.close()
                except Exception:
                    pass
            if opened_locally:
                try:
                    image.close()
                except Exception:
                    pass

    def extract_text_from_images(self, images: List[Image.Image]) -> Tuple[str, int]:
        """
        Extracts and combines text from a bounded list of page images in order.
        """
        cfg = get_settings()
        if not self.is_available():
            raise RuntimeError(
                "Tesseract OCR is not installed or not configured on the system. "
                "Please configure TESSERACT_CMD or install Tesseract OCR."
            )

        total_pages = len(images)
        if total_pages > int(cfg.MAX_OCR_PAGES):
            raise DocumentProcessingException(
                message=f"Image batch size ({total_pages}) exceeds OCR page limit ({cfg.MAX_OCR_PAGES}).",
                stage="ocr_page_limit",
                details={"page_count": total_pages, "max_ocr_pages": cfg.MAX_OCR_PAGES},
            )

        page_texts = []
        for i, img in enumerate(images):
            page_text = self.extract_text_from_image(img)
            if total_pages > 1:
                page_texts.append(f"--- Page {i + 1} ---\n{page_text}" if page_text else f"--- Page {i + 1} ---")
            else:
                page_texts.append(page_text)

        combined_text = "\n\n".join(page_texts).strip()
        return combined_text, total_pages


# Singleton instance
ocr_extractor = OCRExtractor()
