"""OCR 引擎：占位接口 + 可替换实现。

设计要点：
- 定义统一接口 OcrEngine.image_to_text(path) -> str
- 默认提供 PlaceholderOcrEngine：不调用任何外部 OCR，返回空串，并标记"需 OCR 但未提供实现"。
- 提供 TesseractOcrEngine：若环境装了 pytesseract + tesseract 可执行文件则可用(可替换实现)。
- 通过 set_ocr_engine() 注入自定义实现，便于后续接入真实 OCR 服务。
"""
from __future__ import annotations

import importlib
from abc import ABC, abstractmethod
from pathlib import Path

from utils.logger import get_logger

log = get_logger("ocr")

_active_engine: "OcrEngine | None" = None


class OcrEngine(ABC):
    """所有 OCR 实现的统一接口。"""

    name: str = "base"

    @abstractmethod
    def image_to_text(self, image_path: Path | str) -> str:
        """对单张图片做 OCR，返回纯文本(失败返回空串)。"""
        raise NotImplementedError

    def is_real(self) -> bool:
        """是否为真正可用的 OCR 实现(占位实现返回 False)。"""
        return True


class PlaceholderOcrEngine(OcrEngine):
    """占位 OCR：不识别任何文字，仅用于走通流程并标记"需人工 OCR"。

    真实接入时请用 set_ocr_engine() 替换为 TesseractOcrEngine 或自定义引擎。
    """

    name = "placeholder"

    def image_to_text(self, image_path: Path | str) -> str:
        return ""

    def is_real(self) -> bool:
        return False


class TesseractOcrEngine(OcrEngine):
    """可替换实现：基于 pytesseract。需本机安装 tesseract 可执行文件。"""

    name = "tesseract"

    def __init__(self, lang: str = "chi_sim+eng"):
        self._lang = lang
        try:
            self._pytesseract = importlib.import_module("pytesseract")
            self._available = True
        except Exception:
            self._pytesseract = None
            self._available = False
            log.warning("pytesseract 未安装，TesseractOcrEngine 将回退为空结果。")

    def image_to_text(self, image_path: Path | str) -> str:
        if not self._available:
            return ""
        try:
            from PIL import Image  # noqa
            return self._pytesseract.image_to_string(
                Image.open(str(image_path)), lang=self._lang
            )
        except Exception as e:  # pragma: no cover - 依赖外部环境
            log.debug("tesseract OCR 失败 %s: %s", image_path, e)
            return ""

    def is_real(self) -> bool:
        return self._available


def set_ocr_engine(engine: OcrEngine | None) -> None:
    """注入 OCR 引擎(全局)。传 None 则重置为占位引擎。"""
    global _active_engine
    _active_engine = engine
    if engine is not None:
        log.info("OCR 引擎已设置为: %s (真实可用=%s)", engine.name, engine.is_real())


def get_ocr_engine() -> OcrEngine:
    global _active_engine
    if _active_engine is None:
        _active_engine = PlaceholderOcrEngine()
    return _active_engine
