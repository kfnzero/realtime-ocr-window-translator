"""CRAFT 文字偵測 + MangaOCR 日文辨識"""

import logging
from dataclasses import dataclass

import numpy as np
from PIL import Image

import config

log = logging.getLogger("translator")


def _patch_craft_compat():
    """修補 craft-text-detector 與新版 torchvision / NumPy 2.x 的相容性問題。"""
    # 1. torchvision 移除了 model_urls
    import torchvision.models.vgg as _vgg_module
    if not hasattr(_vgg_module, "model_urls"):
        _vgg_module.model_urls = {
            "vgg16_bn": "https://download.pytorch.org/models/vgg16_bn-6c64b313.pth",
        }

    # 2. NumPy 2.x 不允許 ragged array，patch craft_utils.adjustResultCoordinates
    import craft_text_detector.craft_utils as _craft_utils
    _orig_adjust = _craft_utils.adjustResultCoordinates

    def _patched_adjust(polys, ratio_w, ratio_h, ratio_net=2):
        if polys:
            # 確保每個 poly 都是相同 shape 的 ndarray
            fixed = []
            for p in polys:
                arr = np.array(p, dtype=np.float64)
                if arr.ndim == 2 and arr.shape[1] == 2:
                    fixed.append(arr)
            if fixed:
                polys_arr = np.array(fixed)
                polys_arr[:, :, 0] *= ratio_w * ratio_net
                polys_arr[:, :, 1] *= ratio_h * ratio_net
                return list(polys_arr)
        return polys

    _craft_utils.adjustResultCoordinates = _patched_adjust


@dataclass
class OcrResult:
    """OCR 辨識結果"""
    x: int
    y: int
    w: int
    h: int
    text: str


class OcrEngine:
    """CRAFT (文字區域偵測) + MangaOCR (日文辨識)，模型只載入一次。"""

    def __init__(self):
        self._craft = None
        self._manga_ocr = None

    def _ensure_models(self):
        if self._craft is None:
            log.info("載入 CRAFT 文字偵測模型...")
            _patch_craft_compat()
            from craft_text_detector import Craft
            self._craft = Craft(
                output_dir=None,
                crop_type="box",
                cuda=True,
                text_threshold=config.CRAFT_TEXT_THRESHOLD,
                link_threshold=config.CRAFT_LINK_THRESHOLD,
                low_text=config.CRAFT_LOW_TEXT,
            )
            log.info("CRAFT 模型載入完成")

        if self._manga_ocr is None:
            log.info("載入 MangaOCR 模型...")
            from manga_ocr import MangaOcr
            self._manga_ocr = MangaOcr()
            log.info("MangaOCR 模型載入完成")

    def recognize(self, image: Image.Image) -> list[OcrResult]:
        """偵測圖片中的文字區域並辨識，回傳 OcrResult 清單。"""
        self._ensure_models()
        img_array = np.array(image)

        # 1. CRAFT 偵測文字區域
        log.info("CRAFT 偵測中...")
        prediction = self._craft.detect_text(img_array)
        boxes = prediction["boxes"]

        if len(boxes) == 0:
            log.warning("CRAFT 未偵測到任何文字區域")
            return []

        log.info("CRAFT 偵測到 %d 個文字區域", len(boxes))

        # 2. 對每個區域用 MangaOCR 辨識
        results = []
        for i, box in enumerate(boxes):
            box = np.array(box, dtype=int)
            x_min = max(0, box[:, 0].min())
            y_min = max(0, box[:, 1].min())
            x_max = min(image.width, box[:, 0].max())
            y_max = min(image.height, box[:, 1].max())

            w = x_max - x_min
            h = y_max - y_min
            if w < config.MIN_BOX_SIZE or h < config.MIN_BOX_SIZE:
                continue

            # 裁切文字區域
            crop = image.crop((x_min, y_min, x_max, y_max))

            # MangaOCR 辨識
            text = self._manga_ocr(crop)
            if not text or len(text.strip()) == 0:
                continue

            log.debug("  [%d] (%d,%d %dx%d) → %s", i, x_min, y_min, w, h, text)
            results.append(OcrResult(x=x_min, y=y_min, w=w, h=h, text=text))

        return results

    def cleanup(self):
        """釋放模型資源。"""
        if self._craft is not None:
            self._craft.unload_craftnet_model()
            self._craft.unload_refinenet_model()
