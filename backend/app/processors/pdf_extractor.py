"""
PDF Text Extractor and Page Renderer.
Uses PyMuPDF (fitz) for native page-by-page text extraction and high-resolution rendering.
"""
import io
import logging
from pathlib import Path
from typing import List, Optional, Tuple
import fitz  # PyMuPDF
from PIL import Image

from app.core.config import get_settings
from app.core.exceptions import DocumentProcessingException

logger = logging.getLogger("idp.processors.pdf")
settings = get_settings()


class PDFExtractor:
    """
    Handles native text extraction and image rendering from PDF documents
    with bounded page and pixel safeguards against malformed/giant PDFs.
    """

    def _open_pdf(self, file_path: Path) -> fitz.Document:
        if not file_path.exists():
            raise FileNotFoundError(f"PDF file not found at: {file_path}")
        try:
            doc = fitz.open(str(file_path))
        except Exception as exc:
            raise DocumentProcessingException(
                message=f"Invalid or corrupted PDF document '{file_path.name}'.",
                stage="pdf_open",
                details={"filename": file_path.name},
            ) from exc

        if getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", False):
            doc.close()
            raise DocumentProcessingException(
                message=f"Encrypted or password-protected PDF '{file_path.name}' cannot be processed automatically.",
                stage="pdf_open",
                details={"filename": file_path.name, "reason": "ENCRYPTED_PDF"},
            )
        return doc

    def extract_native_text(self, file_path: Path) -> Tuple[str, int, bool]:
        """
        Extracts native text from a PDF file page by page.
        Returns:
            (combined_text, total_pages, is_meaningful)
        """
        cfg = get_settings()
        doc = self._open_pdf(file_path)
        try:
            total_pages = len(doc)
            if total_pages == 0:
                return "", 0, False

            if total_pages > cfg.MAX_PDF_PAGES:
                raise DocumentProcessingException(
                    message=f"PDF page count ({total_pages}) exceeds maximum allowed limit ({cfg.MAX_PDF_PAGES}).",
                    stage="pdf_page_limit",
                    details={"page_count": total_pages, "max_pages": cfg.MAX_PDF_PAGES},
                )

            page_texts = []
            for page_num in range(total_pages):
                page = doc.load_page(page_num)
                text = page.get_text("text").strip()
                if total_pages > 1:
                    page_texts.append(f"--- Page {page_num + 1} ---\n{text}" if text else f"--- Page {page_num + 1} ---")
                else:
                    page_texts.append(text)

            combined_text = "\n\n".join(page_texts).strip()
            # Calculate non-whitespace length to determine if extraction is meaningful
            clean_char_count = len("".join(combined_text.split()))
            is_meaningful = clean_char_count >= cfg.MIN_NATIVE_TEXT_LENGTH

            logger.info(
                "PDF native extraction: path='%s', pages=%d, total_chars=%d, is_meaningful=%s",
                file_path.name,
                total_pages,
                len(combined_text),
                is_meaningful,
            )
            return combined_text, total_pages, is_meaningful

        except DocumentProcessingException:
            raise
        except Exception as exc:
            logger.error("PyMuPDF extraction failed for '%s': %s", file_path.name, exc, exc_info=True)
            raise DocumentProcessingException(
                message=f"Failed to read PDF text from '{file_path.name}'.",
                stage="pdf_extraction",
                details={"filename": file_path.name},
            ) from exc
        finally:
            doc.close()

    def render_pdf_pages_to_images(
        self,
        file_path: Path,
        scale: float = 2.0,
    ) -> List[Image.Image]:
        """
        Renders each page of a PDF into a high-DPI Pillow Image for OCR processing,
        enforcing configurable OCR page limits and maximum decoded pixel bounds.
        """
        cfg = get_settings()
        page_limit = min(int(cfg.MAX_PDF_PAGES), int(cfg.MAX_OCR_PAGES))
        max_pixels = int(cfg.MAX_IMAGE_PIXELS)

        images: List[Image.Image] = []
        doc = self._open_pdf(file_path)
        try:
            total_pages = len(doc)
            if total_pages > page_limit:
                raise DocumentProcessingException(
                    message=f"PDF page count ({total_pages}) exceeds OCR page limit ({page_limit}).",
                    stage="ocr_page_limit",
                    details={"page_count": total_pages, "max_ocr_pages": page_limit},
                )

            matrix = fitz.Matrix(scale, scale)
            for page_num in range(total_pages):
                page = doc.load_page(page_num)
                pix = page.get_pixmap(matrix=matrix)
                if (int(pix.width) * int(pix.height)) > max_pixels:
                    raise DocumentProcessingException(
                        message=f"Rendered page {page_num + 1} pixel count ({pix.width}x{pix.height}) exceeds safe limit.",
                        stage="ocr_image_limit",
                        details={"page": page_num + 1, "pixels": pix.width * pix.height, "max_pixels": max_pixels},
                    )
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                images.append(img)
            return images
        except DocumentProcessingException:
            for im in images:
                im.close()
            raise
        except Exception as exc:
            for im in images:
                im.close()
            raise DocumentProcessingException(
                message=f"Failed to render PDF pages for OCR: '{file_path.name}'.",
                stage="pdf_render",
                details={"filename": file_path.name},
            ) from exc
        finally:
            doc.close()


# Singleton instance
pdf_extractor = PDFExtractor()
