"""跨平台路径与文件名处理工具：兼容 Windows / Linux，安全处理中文、空格、括号、特殊符号。"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path, PurePath

# Windows 不允许的文件名字符
_WIN_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# 需要规整的连续空白/特殊分隔
_COLLAPSE = re.compile(r"\s+")


def safe_join(*parts: str) -> Path:
    """跨平台拼接路径并规范化，容忍反斜杠/正斜杠混用。"""
    raw = "/".join(str(p).replace("\\", "/") for p in parts if p)
    return Path(raw).resolve(strict=False) if raw else Path()


def sanitize_name(name: str, max_len: int = 120) -> str:
    """生成可安全作为文件/目录名的字符串：去非法字符、折叠空白、保留中文。"""
    if name is None:
        return ""
    name = unicodedata.normalize("NFC", str(name))
    name = name.strip()
    name = _WIN_ILLEGAL.sub("_", name)
    name = _COLLAPSE.sub(" ", name).strip()
    name = name.rstrip(".")  # 末尾点号在 Windows 上有问题
    if len(name) > max_len:
        stem, dot, ext = name.rpartition(".")
        if dot:
            name = stem[: max_len - len(ext) - 1] + "." + ext
        else:
            name = name[:max_len]
    return name or "unnamed"


def normalize_relpath(path: Path, base: Path) -> str:
    """返回以 / 为分隔的相对路径字符串(跨平台一致)。"""
    try:
        rel = Path(path).resolve(strict=False).relative_to(Path(base).resolve(strict=False))
    except ValueError:
        rel = Path(path)
    return rel.as_posix()


def split_ext(filename: str) -> tuple[str, str]:
    """拆分文件名与扩展名(扩展名小写、去前导点)。"""
    p = PurePath(filename)
    stem = p.stem
    ext = p.suffix.lower().lstrip(".")
    return stem, ext


def is_image(ext: str) -> bool:
    return ext.lower() in {"jpg", "jpeg", "png", "bmp", "tif", "tiff", "webp"}


def is_within(child: Path, parent: Path) -> bool:
    """判断 child 是否在 parent 之下(防越界)。"""
    try:
        child.resolve(strict=False).relative_to(parent.resolve(strict=False))
        return True
    except ValueError:
        return False
