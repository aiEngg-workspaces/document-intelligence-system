"""Ocr adapters: Tesseract on the laptop. Textract on AWS lives in aws.py."""

import io

import pytesseract
from PIL import Image


class TesseractOcr:
    def read(self, png: bytes) -> str:
        # psm 6 reads line by line, so a table row stays on one line instead of being split into columns.
        return pytesseract.image_to_string(Image.open(io.BytesIO(png)), config="--psm 6")
