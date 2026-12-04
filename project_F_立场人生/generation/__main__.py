"""允许通过 `python -m generation` 启动本地联调入口。"""

from generation.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
