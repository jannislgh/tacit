"""Kleiner lokaler Webserver: liefert die Oberflaeche und die Kameravorschau (MJPEG)."""

import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from app.paths import WEB


def start_server(camera):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/camera.mjpg", "/mouth.mjpg"):
                return self._stream(path)
            rel = path.lstrip("/") or "index.html"
            f = (WEB / rel).resolve()
            if WEB not in f.parents or not f.is_file():
                self.send_error(404)
                return
            body = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _stream(self, path):
            user = f"preview-{id(self)}"
            # Die Vorschau im Hauptfenster haelt die Kamera an; das Overlay zeigt nur, was ohnehin laeuft.
            if path == "/camera.mjpg":
                camera.acquire(user)
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            def send(data):
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                 + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")

            try:
                last, idle = None, 0
                while True:
                    camera.wait_frame(0.5)
                    data = camera.jpeg if path == "/camera.mjpg" else camera.mouth_jpeg
                    if data is None or data is last:
                        idle += 1
                        if path == "/camera.mjpg" and camera.error and not camera.running:
                            break
                        if last is not None and idle % 4 == 0:
                            send(last)  # Lebenszeichen, damit ein geschlossenes Fenster bemerkt wird
                        continue
                    idle, last = 0, data
                    send(data)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                camera.release(user)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"
