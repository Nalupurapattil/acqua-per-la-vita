"""Local web server for checking the site.

Python's own server cannot send part of a file, which browsers need to jump
inside a video. This one can, like the real host.

Usage:
    python3 video/serve.py [PORT]
"""
import os
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_PORT = 4173
CHUNK_BYTES = 256 * 1024


class RangeHandler(SimpleHTTPRequestHandler):
    """Serves files, whole or in part."""

    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        """Answers a request for part of a file; anything else as usual."""
        wanted = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        path = self.translate_path(self.path)
        if not wanted or not os.path.isfile(path):
            super().do_GET()
            return
        size = os.path.getsize(path)
        first = int(wanted[1])
        last = min(int(wanted[2] or size - 1), size - 1)
        if first > last:
            self.send_error(416)
            return
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(path))
        self.send_header('Content-Range', f'bytes {first}-{last}/{size}')
        self.send_header('Content-Length', str(last - first + 1))
        self.end_headers()
        with open(path, 'rb') as file:
            file.seek(first)
            left = last - first + 1
            while left > 0:
                data = file.read(min(CHUNK_BYTES, left))
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    return  # The browser jumped elsewhere and dropped this part.
                left -= len(data)

    def end_headers(self):
        """Tells the browser that parts can be asked for."""
        self.send_header('Accept-Ranges', 'bytes')
        super().end_headers()


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    ThreadingHTTPServer(('127.0.0.1', port), RangeHandler).serve_forever()
