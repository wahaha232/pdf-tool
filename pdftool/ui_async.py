"""在背景執行緒做耗時的工作（合併、拆分、頁面整理存檔），不讓視窗卡住。

結果、錯誤，以及必須在主執行緒做的事（例如跳出密碼對話框）都經由佇列回到主執行緒處理；
tkinter 只能在主執行緒操作。
"""

import queue
import threading


class BackgroundTask:
    def __init__(self, widget, poll_ms=50):
        self.widget = widget
        self.poll_ms = poll_ms
        self.busy = False
        self._queue = queue.Queue()
        self._main = threading.get_ident()
        self._callbacks = None

    def start(self, work, on_done, on_error):
        """在背景執行 work()；完成後在主執行緒呼叫 on_done(結果) 或 on_error(例外)。忙碌中回傳 False。"""
        if self.busy:
            return False
        self.busy = True
        self._callbacks = (on_done, on_error)

        def target():
            try:
                result = work()
            except BaseException as exc:  # 包括 MemoryError：都交回主執行緒顯示
                self._queue.put(("error", exc))
            else:
                self._queue.put(("done", result))

        threading.Thread(target=target, daemon=True).start()
        self.widget.after(self.poll_ms, self._poll)
        return True

    def call_in_main(self, fn, *args):
        """從背景執行緒呼叫：在主執行緒執行 fn(*args) 並等待結果（例如詢問密碼）。"""
        if threading.get_ident() == self._main:
            return fn(*args)
        holder = {}
        event = threading.Event()
        self._queue.put(("call", fn, args, holder, event))
        event.wait()
        if "error" in holder:
            raise holder["error"]
        return holder.get("result")

    def _poll(self):
        finished = None
        try:
            while True:
                try:
                    message = self._queue.get_nowait()
                except queue.Empty:
                    break
                if message[0] == "call":
                    _, fn, args, holder, event = message
                    try:
                        holder["result"] = fn(*args)
                    except Exception as exc:
                        holder["error"] = exc
                    finally:
                        event.set()
                else:
                    finished = message
                    break
        finally:
            if finished is None:
                self.widget.after(self.poll_ms, self._poll)
        if finished is not None:
            self.busy = False
            on_done, on_error = self._callbacks
            self._callbacks = None
            if finished[0] == "done":
                on_done(finished[1])
            else:
                on_error(finished[1])
