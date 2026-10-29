"""右下角通知區域（系統匣）圖示，使用 pystray。

pystray 的選單回呼在它自己的執行緒執行，不能直接操作 tkinter，所以這裡只呼叫外部給的
on_show／on_quit，由介面把要做的事排進主執行緒的佇列。
"""

import threading


class TrayIcon:
    def __init__(self, image_path, title, on_show, on_quit):
        self.image_path = image_path
        self.title = title
        self.on_show = on_show
        self.on_quit = on_quit
        self._icon = None
        self._lock = threading.Lock()

    @property
    def visible(self):
        return self._icon is not None

    def _build(self):
        import pystray
        from PIL import Image

        image = Image.open(self.image_path)
        menu = pystray.Menu(
            pystray.MenuItem("開啟 PDF 工具", lambda icon, item: self.on_show(), default=True),
            pystray.MenuItem("結束", lambda icon, item: self.on_quit()),
        )
        return pystray.Icon("PDFTool", image, self.title, menu)

    def show(self):
        with self._lock:
            if self._icon is None:
                self._icon = self._build()
                self._icon.run_detached()

    def hide(self):
        with self._lock:
            icon, self._icon = self._icon, None
        if icon is not None:
            icon.stop()

    def notify(self, message, title="PDF 工具"):
        icon = self._icon
        if icon is not None:
            try:
                icon.notify(message, title)
            except Exception:
                pass
