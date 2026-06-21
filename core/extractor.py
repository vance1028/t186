"""文本抽取：从 Excel / Word / PDF / 图片 抽取纯文本。

内存策略：
- Excel 用 openpyxl read_only + 数据生成器，避免一次性载入全部单元格对象；
- PDF 用 pdfplumber 逐页抽取并尽快释放；
- 图片走 OCR 引擎(占位/可替换)。
- 全部以纯文本字符串返回，不保留文件句柄，避免大批量时内存堆积。
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from core.ocr import get_ocr_engine
from utils.logger import get_logger
from utils.paths import is_image, split_ext

log = get_logger("extractor")

_MAX_PDF_PAGES = 50  # 防止超大 PDF 一次性抽取过多


def extract_text(path: Path | str) -> tuple[str, bool]:
    """抽取文本，返回 (text, ocr_used)。

    ocr_used=True 表示走了 OCR 占位/真实引擎(图片类)。
    """
    p = Path(path)
    if not p.exists() or p.is_dir():
        return "", False
    _, ext = split_ext(p.name)
    try:
        if ext in ("xlsx", "xls"):
            return _extract_excel(p), False
        if ext in ("docx", "doc"):
            return _extract_word(p), False
        if ext == "pdf":
            return _extract_pdf(p), False
        if ext in ("txt", "md", "csv"):
            return _extract_text_file(p), False
        if is_image(ext):
            return _extract_image(p), True
        return "", False
    except Exception as e:
        log.warning("抽取文本失败 %s: %s", p, e)
        return "", False


def _extract_excel(path: Path) -> str:
    """抽取 Excel 全部工作表文本。用 read_only 流式读取。"""
    try:
        from openpyxl import load_workbook
    except Exception as e:  # pragma: no cover
        log.warning("openpyxl 不可用: %s", e)
        return ""
    parts: list[str] = []
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        log.debug("read_only 打开失败，回退普通模式 %s: %s", path, e)
        wb = load_workbook(path, data_only=True)
    try:
        for ws in wb.worksheets:
            parts.append(f"[sheet:{ws.title}]")
            for row in ws.iter_rows(values_only=True):
                cells = ["" if c is None else str(c) for c in row]
                if any(c.strip() for c in cells):
                    parts.append("\t".join(cells))
    finally:
        wb.close()
    return "\n".join(parts)


def _extract_word(path: Path) -> str:
    """抽取 Word 段落与表格文本。"""
    try:
        import docx
    except Exception as e:  # pragma: no cover
        log.warning("python-docx 不可用: %s", e)
        return ""
    try:
        doc = docx.Document(str(path))
    except Exception as e:
        log.warning("打开 Word 失败 %s: %s", path, e)
        return ""
    parts: list[str] = []
    for para in doc.paragraphs:
        if para.text and para.text.strip():
            parts.append(para.text)
    for tbl in doc.tables:
        for row in tbl.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append("\t".join(cells))
    return "\n".join(parts)


def _extract_pdf(path: Path) -> str:
    """抽取 PDF 文本，逐页处理限制页数。"""
    try:
        import pdfplumber
    except Exception as e:  # pragma: no cover
        log.warning("pdfplumber 不可用: %s", e)
        return ""
    parts: list[str] = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for i, page in enumerate(pdf.pages):
                if i >= _MAX_PDF_PAGES:
                    log.debug("PDF 超过 %d 页，截断: %s", _MAX_PDF_PAGES, path)
                    break
                txt = page.extract_text() or ""
                if txt:
                    parts.append(txt)
    except Exception as e:
        log.warning("PDF 抽取失败 %s: %s", path, e)
        return ""
    return "\n".join(parts)


def _extract_image(path: Path) -> str:
    """图片文本走 OCR 引擎，返回纯文本字符串。"""
    engine = get_ocr_engine()
    return engine.image_to_text(path) or ""


def _extract_text_file(path: Path) -> str:
    """纯文本文件(txt/md/csv)按 UTF-8 读取，兼容 GBK。"""
    for enc in ("utf-8", "utf-8-sig", "gbk", "gb18030"):
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, OSError):
            continue
    return ""


def has_extractable_text(path: Path | str) -> bool:
    """判断文件是否能抽到非空文本(用于决定是否走 OCR 占位)。"""
    text, ocr_used = extract_text(path)
    return bool(text and text.strip()) and not ocr_used


def maybe_ocr_fallback(path: Path | str) -> tuple[str, bool]:
    """对文本为空的 PDF/图片，尝试 OCR 占位流程。

    返回 (text, ocr_used)。
    """
    p = Path(path)
    _, ext = split_ext(p.name)
    text, ocr_used = extract_text(p)
    if text.strip():
        return text, ocr_used
    # PDF 文本为空 -> 视为扫描件，转图片页后 OCR(此处简化为走占位)
    if ext == "pdf" and is_image_support_ocr():
        engine = get_ocr_engine()
        return engine.image_to_text(p), True
    if is_image(ext):
        engine = get_ocr_engine()
        return engine.image_to_text(p), True
    return text, ocr_used


def is_image_support_ocr() -> bool:
    return True
