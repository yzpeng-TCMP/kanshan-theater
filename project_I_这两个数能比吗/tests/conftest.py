# -*- coding: utf-8 -*-
"""让 tests/ 能直接 import app 下的模块。"""

import os
import sys

APP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)
