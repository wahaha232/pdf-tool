"""PyInstaller 的進入點（pdftool/__main__.py 使用相對匯入，不能直接當成腳本）。"""

from pdftool.__main__ import main

raise SystemExit(main())
