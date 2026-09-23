"""
Visual Agent Forge - Lightweight OCR Service
============================================
Local OCR with RapidOCR (ONNX Runtime); PDF pages are rendered with
PyMuPDF first. The OCR model is loaded on first use.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any


class OCRService:
    def __init__(self, dpi: int = 150):
        self.dpi = dpi
        self._engine: Any = None
        self._lock = threading.Lock()

    @property
    def engine(self) -> Any:
        """The RapidOCR model, created once (tools run in worker threads)."""
        if self._engine is None:
            with self._lock:
                if self._engine is None:
                    from rapidocr_onnxruntime import RapidOCR

                    self._engine = RapidOCR()
        return self._engine

    @staticmethod
    def _lines(result: Any) -> str:
        return "\n".join(line[1] for line in result or [] if len(line) > 1)

    def extract_text_from_image(self, image_path: Path) -> str:
        """Text of an image file (PNG, JPG, WEBP, ...)."""
        result, _ = self.engine(str(image_path))
        return self._lines(result)

    def extract_text_from_pdf_page(self, pdf_path: Path, page_num: int) -> str:
        """Text of one PDF page (1-based) via OCR; "" for pages out of range."""
        import pymupdf

        with pymupdf.open(pdf_path) as doc:
            if page_num < 1 or page_num > len(doc):
                return ""
            image = doc.load_page(page_num - 1).get_pixmap(dpi=self.dpi).tobytes("png")
        result, _ = self.engine(image)
        return self._lines(result)

    def extract_text_from_pdf(self, pdf_path: Path) -> str:
        """Text of all pages of a PDF via OCR."""
        import pymupdf

        with pymupdf.open(pdf_path) as doc:
            page_count = len(doc)
        pages = []
        for number in range(1, page_count + 1):
            text = self.extract_text_from_pdf_page(pdf_path, number)
            if text:
                pages.append(f"--- Page {number} ---\n{text}")
        return "\n\n".join(pages)


# Shared instance (the OCR model is expensive to load)
ocr_service = OCRService()
