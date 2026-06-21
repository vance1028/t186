"""材料类型识别：依据 config/rules.yaml 的关键词与扩展名规则，
从文件名、抽取文本(含 OCR 结果)推断材料类型与身份证正反面。

识别逻辑不写死在主脚本，全部由 Rules 驱动，便于扩展与测试。
"""
from __future__ import annotations

from typing import Optional, Tuple

from core.config import Rules
from core.models import MaterialFile
from utils.paths import split_ext


def _norm(s: str) -> str:
    return (s or "").lower().replace(" ", "")


def recognize_type(
    filename: str,
    ext: str,
    text: str,
    rules: Rules,
) -> Tuple[Optional[str], float, str]:
    """纯函数：给定文件名/扩展名/文本/规则，返回 (材料类型, 置信度, 命中来源)。

    命中来源: filename / text / none
    """
    fname_norm = _norm(filename)
    text_norm = _norm(text)
    ext = ext.lower()

    best: Tuple[Optional[str], float, str] = (None, 0.0, "none")

    for mtype, cfg in rules.material_types.items():
        keywords = cfg.get("keywords", []) or []
        allowed_ext = [e.lower() for e in (cfg.get("extensions") or [])]
        priority = cfg.get("priority", 99)

        filename_hits = [k for k in keywords if _norm(k) and _norm(k) in fname_norm]
        text_hits = [k for k in keywords if _norm(k) and _norm(k) in text_norm]

        score = 0.0
        source = "none"
        ext_match = (not allowed_ext) or (ext in allowed_ext)
        if filename_hits:
            # 文件名命中 + 扩展名匹配 -> 高置信度；扩展名不匹配则降级
            base = 0.9 + 0.01 * len(filename_hits)
            score = base if ext_match else base * 0.55
            source = "filename"
        elif text_hits:
            base = 0.6 + 0.05 * len(text_hits)
            score = base if ext_match else base * 0.5
            source = "text" if ext_match else "content"
        else:
            continue  # 无关键词命中，不参与识别

        # 优先级越小越优先：作为微调加分(仅在已命中时)
        score += max(0.0, (10 - priority)) * 0.001

        if score > best[1]:
            best = (mtype, round(score, 3), source)

    return best


def detect_side(filename: str, text: str, rules: Rules) -> Optional[str]:
    """纯函数：识别身份证正反面(front/back)，返回 None 表示未识别。"""
    sides = rules.get("id_card_sides", default={}) or {}
    front_kw = [_norm(k) for k in sides.get("front_keywords", [])]
    back_kw = [_norm(k) for k in sides.get("back_keywords", [])]
    fname_norm = _norm(filename)
    text_norm = _norm(text)

    for k in front_kw:
        if k and (k in fname_norm or k in text_norm):
            return "front"
    for k in back_kw:
        if k and (k in fname_norm or k in text_norm):
            return "back"
    return None


class Recognizer:
    """封装识别流程：对单个 MaterialFile 完成类型与正反面识别(就地修改)。"""

    def __init__(self, rules: Rules):
        self.rules = rules

    def recognize(self, mf: MaterialFile) -> MaterialFile:
        mtype, confidence, source = recognize_type(
            mf.filename, mf.ext, mf.text, self.rules
        )
        mf.material_type = mtype
        mf.confidence = confidence
        mf.recognized_by = source if mtype else ""

        if mtype == "legal_person_id":
            mf.side = detect_side(mf.filename, mf.text, self.rules)

        # 低置信度但命中仍保留，由后续校验决定是否告警
        return mf

    def recognize_many(self, files) -> None:
        for mf in files:
            try:
                self.recognize(mf)
            except Exception as e:  # 单文件识别异常不阻断
                from utils.logger import get_logger
                get_logger("recognizer").warning("识别异常 %s: %s", getattr(mf, "filename", "?"), e)
