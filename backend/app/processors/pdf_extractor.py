"""
PDF Text Extractor and Page Renderer.
Uses PyMuPDF (fitz) for native page-by-page text extraction and high-resolution rendering.
"""
import io
import logging
from pathlib import Path
from typing import List, Tuple
import fitz  # PyMuPDF
from PIL import Image

from app.core.config import get_settings

logger = logging.getLogger("idp.processors.pdf")
settings = get_settings()


class PDFExtractor:
    """
    Handles native text extraction and image rendering from PDF documents.
    """

    def extract_native_text(self, file_path: Path) -> Tuple[str, int, bool]:
        """
        Extracts native text from a PDF file page by page.
        Returns:
            (combined_text, total_pages, is_meaningful)
        """
        if not file_path.exists():
            raise FileNotFoundError(f"PDF file not found at: {file_path}")

        try:
            doc = fitz.open(str(file_path))
            total_pages = len(doc)
            if total_pages == 0:
                doc.close()
                return "", 0, False

            page_texts = []
            for page_num in range(total_pages):
                page = doc.load_page(page_num)
                text = page.get_text("text").strip()
                if total_pages > 1:
                    page_texts.append(f"--- Page {page_num + 1} ---\n{text}" if text else f"--- Page {page_num + 1} ---")
                else:
                    page_texts.append(text)

            doc.close()

            combined_text = "\n\n".join(page_texts).strip()
            # Calculate non-whitespace length to determine if extraction is meaningful
            clean_char_count = len("".join(combined_text.split()))
            is_meaningful = clean_char_count >= settings.MIN_NATIVE_TEXT_LENGTH

            logger.info(
                "PDF native extraction: path='%s', pages=%d, total_chars=%d, is_meaningful=%s",
                file_path.name,
                total_pages,
                len(combined_text),
                is_meaningful,
            )
            return combined_text, total_pages, is_meaningful

        except Exception as exc:
            logger.error("PyMuPDF extraction failed for '%s': %s", file_path.name, exc, exc_info=True)
            raise exc

    def render_pdf_pages_to_images(self, file_path: Path, scale: float = 2.0) -> List[Image.Image]:
        """
        Renders each page of a PDF into a high-DPI Pillow Image for OCR processing.
        """
        if not file_path.exists():
            raise FileNotFoundError(f"PDF file not found at: {file_path}")

        images: List[Image.Image] = []
        doc = fitz.open(str(file_path))
        try:
            matrix = fitz.Matrix(scale, scale)
            for page_num in range(len(doc)):
                page = doc.load_page(page_num)
                pix = page.get_pixmap(matrix=matrix)
                # Convert MuPDF Pixmap bytes into PIL Image
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                images.append(img)
            return images
        finally:
            doc.close()


# Singleton instance
pdf_extractor = PDFExtractor()
