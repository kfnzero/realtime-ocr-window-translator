"""EasyOCR 封裝"""

from dataclasses import dataclass

import numpy as np
from PIL import Image

import config


@dataclass
class OcrResult:
    """OCR 辨識結果"""
    bbox: list[list[int]]  # 四角座標 [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
    text: str
    confidence: float

    @property
    def top_left(self) -> tuple[int, int]:
        xs = [p[0] for p in self.bbox]
        ys = [p[1] for p in self.bbox]
        return (min(xs), min(ys))

    @property
    def width(self) -> int:
        xs = [p[0] for p in self.bbox]
        return max(xs) - min(xs)

    @property
    def height(self) -> int:
        ys = [p[1] for p in self.bbox]
        return max(ys) - min(ys)


class OcrEngine:
    """EasyOCR 引擎，模型只載入一次。"""

    def __init__(self):
        self._reader = None

    def _ensure_reader(self):
        if self._reader is None:
            import easyocr
            self._reader = easyocr.Reader(
                config.OCR_LANGUAGES,
                gpu=True,
            )

    def recognize(self, image: Image.Image) -> list[OcrResult]:
        """辨識圖片中的文字，回傳 OcrResult 清單。"""
        self._ensure_reader()
        img_array = np.array(image)
        raw_results = self._reader.readtext(img_array)

        results = []
        for bbox, text, conf in raw_results:
            if conf < config.OCR_CONFIDENCE_THRESHOLD:
                continue
            # bbox 座標轉 int
            bbox_int = [[int(round(x)), int(round(y))] for x, y in bbox]
            results.append(OcrResult(bbox=bbox_int, text=text, confidence=conf))

        return results
