import logging
import sys
from pathlib import Path

_CONFIGURED = False


def setup_logging(level: str = "INFO", log_file: str | None = None) -> logging.Logger:
    global _CONFIGURED
    logger = logging.getLogger("autoapply")
    if _CONFIGURED:
        set_level(logger, level)
        return logger

    level_num = getattr(logging, str(level).upper(), logging.INFO)
    logger.setLevel(level_num)
    logger.propagate = False

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    stream.setLevel(level_num)
    logger.addHandler(stream)

    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(fmt)
        fh.setLevel(level_num)
        logger.addHandler(fh)

    _CONFIGURED = True
    return logger


def set_level(logger: logging.Logger, level: str) -> None:
    level_num = getattr(logging, str(level).upper(), logging.INFO)
    logger.setLevel(level_num)
    for h in logger.handlers:
        h.setLevel(level_num)


def get_logger(name: str = "autoapply") -> logging.Logger:
    """所有模块日志统一挂在 autoapply 命名空间下，子日志向上传播到已配置的 handler。"""
    root = logging.getLogger("autoapply")
    if not root.handlers:
        setup_logging()
    if name in ("autoapply", ""):
        return root
    return logging.getLogger(f"autoapply.{name}")
