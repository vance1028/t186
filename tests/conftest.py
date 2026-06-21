"""测试共享 fixtures。"""
from __future__ import annotations

import sys
from argparse import Namespace
from pathlib import Path

import pytest

from core.config import load_rules


@pytest.fixture(scope="session")
def rules():
    return load_rules(force=True)


@pytest.fixture
def sample_input(tmp_path) -> Path:
    """在临时目录生成样例输入，返回 input 根目录。"""
    import generate_samples

    dest = tmp_path / "input"
    # 静默 build_samples 的 print
    import io, contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        generate_samples.build_samples(dest)
    return dest


def make_args(input_dir, output_dir, *, dry_run=False, date="20260621",
              community=None, company=None, overwrite=False, skip=False,
              log_level="ERROR", config=None, ocr_engine="placeholder") -> Namespace:
    return Namespace(
        input=str(input_dir),
        output=str(output_dir),
        date=date,
        dry_run=dry_run,
        community=community,
        company=company,
        overwrite=overwrite,
        skip=skip,
        log_level=log_level,
        config=config,
        ocr_engine=ocr_engine,
    )


@pytest.fixture
def run_pipeline():
    """返回一个可调用对象，执行 automate.run(args)。"""
    import automate

    def _run(args):
        return automate.run(args)

    return _run
