"""根级 conftest：确保项目根目录可被测试导入(core / utils / generate_samples)。"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
