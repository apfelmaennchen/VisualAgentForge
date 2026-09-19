"""
Visual Agent Forge - Lightweight OCR Service
============================================
Provides lazy-loaded OCR capabilities using PyMuPDF and RapidOCR (ONNX Runtime).
"""

from pathlib import Path
from typing import Optional


class OCRService:
    def __init__(self, dpi: int = 150):
        self.dpi = dpi
        self._engine = None

    @property
    def engine(self):
        """Lazy initialization of the RapidOCR ONNX model."""
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR
            self._engine = RapidOCR()
        return self._engine

    # Add this method to your OCRService class in backend/services/ocr.py

    def extract_text_from_image(self, image_path: Path) -> str:
        """Extracts text from an image file (PNG, JPG, WEBP, etc.) via RapidOCR."""
        result, _ = self.engine(str(image_path))
        if not result:
            return ""

        return "\n".join([line[1] for line in result if len(line) > 1])

    def extract_text_from_pdf_page(self, pdf_path: Path, page_num: int) -> str:
        """Extracts text from a single PDF page (1-indexed) via OCR."""
        import fitz  # PyMuPDF

        doc = fitz.open(pdf_path)
        if page_num < 1 or page_num > len(doc):
            return ""

        page = doc.load_page(page_num - 1)
        pix = page.get_pixmap(dpi=self.dpi)
        img_bytes = pix.tobytes("png")

        result, _ = self.engine(img_bytes)
        if not result:
            return ""

        return "\n".join([line[1] for line in result if len(line) > 1])

    def extract_text_from_pdf(self, pdf_path: Path) -> str:
        """Extracts text from all pages of a PDF document using OCR."""
        import fitz

        doc = fitz.open(pdf_path)
        full_text = []

        for page_idx in range(len(doc)):
            page_text = self.extract_text_from_pdf_page(pdf_path, page_idx + 1)
            if page_text:
                full_text.append(f"--- Page {page_idx + 1} ---\n{page_text}")

        return "\n\n".join(full_text)


# Global singleton instance for easy reuse
ocr_service = OCRService()