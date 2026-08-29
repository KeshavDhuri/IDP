"""
OCR Extractor using Tesseract and Pillow.
Handles optical character recognition for scanned PDFs and raster images (PNG, JPEG).
"""
import os
import shutil
import logging
from pathlib import Path
from typing import List, Union, Tuple
from PIL import Image
import pytesseract

from app.core.config import get_settings

logger = logging.getLogger("idp.processors.ocr")
settings = get_settings()


class OCRExtractor:
    """
    Handles optical character recognition using Tesseract OCR.
    """

    def __init__(self):
        self._configure_tesseract()

    def _configure_tesseract(self) -> None:
        """
        Configures the Tesseract binary path if provided in settings or common locations.
        """
        if settings.TESSERACT_CMD and os.path.exists(settings.TESSERACT_CMD):
            pytesseract.pytesseract.tesseract_cmd = settings.TESSERACT_CMD
            logger.info("Configured Tesseract binary from settings: %s", settings.TESSERACT_CMD)
        elif shutil.which("tesseract"):
            logger.info("Found Tesseract binary on system PATH")
        else:
            # Check common Windows paths as a convenience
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
        if not settings.OCR_ENABLED:
            return False
        try:
            version = pytesseract.get_tesseract_version()
            return bool(version)
        except Exception:
            return False

    def extract_text_from_image(self, image_or_path: Union[Path, Image.Image]) -> str:
        """
        Extracts raw text from a single Pillow Image or image file path.
        """
        if not self.is_available():
            raise RuntimeError(
                "Tesseract OCR is not installed or not configured on the system. "
                "Please configure TESSERACT_CMD or install Tesseract OCR."
            )

        if isinstance(image_or_path, (str, Path)):
            path = Path(image_or_path)
            if not path.exists():
                raise FileNotFoundError(f"Image file not found at: {path}")
            image = Image.open(str(path))
        else:
            image = image_or_path

        try:
            text = pytesseract.image_to_string(image, lang=settings.OCR_LANGUAGE)
            return text.strip()
        except Exception as exc:
            logger.error("OCR execution error: %s", exc, exc_info=True)
            raise exc

    def extract_text_from_images(self, images: List[Image.Image]) -> Tuple[str, int]:
        """
        Extracts and combines text from a list of page images in order.
        """
        if not self.is_available():
            raise RuntimeError(
                "Tesseract OCR is not installed or not configured on the system. "
                "Please configure TESSERACT_CMD or install Tesseract OCR."
            )

        page_texts = []
        total_pages = len(images)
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
