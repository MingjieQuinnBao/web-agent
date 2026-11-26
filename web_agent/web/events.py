"""NDJSON transport adapted from chat_stream.EventWriter."""

import json


class EventWriter:
    def __init__(self, handler):
        self.handler, self.started, self.connected = handler, False, True

    def send(self, kind, **payload):
        if not self.connected:
            return False
        if not self.started:
            self.handler.send_response(200)
            self.handler.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.handler.send_header("Cache-Control", "no-cache, no-transform")
            self.handler.send_header("X-Accel-Buffering", "no")
            self.handler.send_header("Connection", "close")
            self.handler.end_headers()
            self.handler.close_connection = True
            self.started = True
        try:
            self.handler.wfile.write((json.dumps({"type": kind, **payload}, ensure_ascii=False) + "\n").encode("utf-8"))
            self.handler.wfile.flush()
            return True
        except OSError:
            self.connected = False
            return False
