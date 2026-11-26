"""Cooperative cancellation with transport-level interruption."""
from contextvars import ContextVar
import threading
current_token=ContextVar('generation_cancel',default=None)
class TaskCancelled(Exception): pass
class CancellationToken:
    def __init__(self):self.event=threading.Event();self.lock=threading.RLock();self.callbacks=[]
    def check(self):
        if self.event.is_set():raise TaskCancelled('stopped')
    def register(self,callback):
        with self.lock:
            self.callbacks.append(callback)
            if self.event.is_set():callback()
        def remove():
            with self.lock:
                if callback in self.callbacks:self.callbacks.remove(callback)
        return remove
    def cancel(self):
        with self.lock:
            self.event.set()
            for callback in list(self.callbacks):
                try:callback()
                except OSError:pass
