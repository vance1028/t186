"""输入扫描：遍历 input/ 收集所有文件为 MaterialFile(不含文本，文本按需抽取)。

- 自动跳过 output 目录、隐藏文件、临时文件。
- 社区取自顶层目录；不一次性读取二进制内容，仅记录元信息。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator, List

from core.models import MaterialFile
from utils.logger import get_logger
from utils.paths import normalize_relpath, split_ext

log = get_logger("scanner")

_SKIP_NAMES = {"unknown", "needs_review", "__pycache__", ".DS_Store", "Thumbs.db"}


def scan_input(input_root: str | Path) -> List[MaterialFile]:
    root = Path(input_root).resolve(strict=False)
    if not root.exists():
        log.warning("输入目录不存在: %s", root)
        return []
    files: List[MaterialFile] = []
    for dirpath, dirnames, filenames in os.walk(root):
        # 跳过 output 目录(若其位于 input 内)
        dirnames[:] = [d for d in dirnames if d not in _SKIP_NAMES and not d.startswith(".")]
        # 计算相对根的顶层目录(社区)
        for fn in filenames:
            if fn.startswith(".") or fn.startswith("~$"):  # 跳过隐藏/Office临时锁文件
                continue
            full = Path(dirpath) / fn
            try:
                rel = normalize_relpath(full, root)
            except Exception:
                rel = full.as_posix()
            stem, ext = split_ext(fn)
            try:
                size = full.stat().st_size
            except OSError:
                size = 0
            parts = [p for p in rel.replace("\\", "/").split("/") if p]
            community = parts[0] if parts else ""
            mf = MaterialFile(
                path=str(full),
                rel_path=rel,
                filename=fn,
                stem=stem,
                ext=ext,
                size=size,
                community=community,
            )
            files.append(mf)
    log.info("扫描到 %d 个文件", len(files))
    return files
