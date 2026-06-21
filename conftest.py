"""根级 conftest：确保项目根目录可被测试导入(core / utils / generate_samples)。"""
import os
import sys

os.environ.setdefault("PYTHONWARNINGS", "ignore::DeprecationWarning,ignore")
sys.path.insert(0, os.path.dirname(__file__))

import warnings  # noqa: E402

# 屏蔽 requests/urllib3/charset 版本不匹配的第三方警告，不影响本项目断言
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore")

# 提前触发 requests 导入，消耗其在 import 阶段的 stderr 警告
try:
    import requests  # noqa: F401
except Exception:
    pass
