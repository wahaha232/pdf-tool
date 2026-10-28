"""程式進入點：python -m pdftool。"""

import argparse
import os

from .config import load_config
from .ui import PdfToolApp, create_root, project_root


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="pdftool", description="PDF 壓縮與解除複製限制工具"
    )
    parser.add_argument("--config", default=None, help="設定檔路徑（預設為專案根目錄的 config.json）")
    parser.add_argument(
        "--self-check", action="store_true", help="建立視窗後立即關閉，用於驗證環境"
    )
    args = parser.parse_args(argv)
    config_path = args.config or os.path.join(project_root(), "config.json")
    config = load_config(config_path)
    root = create_root()
    if args.self_check:
        root.withdraw()
    PdfToolApp(root, config)
    if args.self_check:
        root.update_idletasks()
        print(f"自我檢查通過；Ghostscript 可用：{config['ghostscript_available']}")
        root.destroy()
        return 0
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
