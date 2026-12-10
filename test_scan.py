"""Smoke check for the scan page without a printer: python3 test_scan.py"""
import base64
import json
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer

import scan

# a real 16 x 8 px JPEG, so the PDF wrapping is checked too
FAKE_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAASABIAAD/4QCARXhpZgAATU0AKgAAAAgABAEaAAUAAAABAAAAPgEbAAUAAAABAAAARgEoAAMAAAABAAIAAIdpAAQAAAABAAAATgAAAAAAAABIAAAAAQAAAEgAAAABAAOgAQADAAAAAQABAACgAgAEAAAAAQAAABCgAwAEAAAAAQAAAAgAAAAA/+0AOFBob3Rvc2hvcCAzLjAAOEJJTQQEAAAAAAAAOEJJTQQlAAAAAAAQ1B2M2Y8AsgTpgAmY7PhCfv/AABEIAAgAEAMBIgACEQEDEQH/xAAfAAABBQEBAQEBAQAAAAAAAAAAAQIDBAUGBwgJCgv/xAC1EAACAQMDAgQDBQUEBAAAAX0BAgMABBEFEiExQQYTUWEHInEUMoGRoQgjQrHBFVLR8CQzYnKCCQoWFxgZGiUmJygpKjQ1Njc4OTpDREVGR0hJSlNUVVZXWFlaY2RlZmdoaWpzdHV2d3h5eoOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4eLj5OXm5+jp6vHy8/T19vf4+fr/xAAfAQADAQEBAQEBAQEBAAAAAAAAAQIDBAUGBwgJCgv/xAC1EQACAQIEBAMEBwUEBAABAncAAQIDEQQFITEGEkFRB2FxEyIygQgUQpGhscEJIzNS8BVictEKFiQ04SXxFxgZGiYnKCkqNTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqCg4SFhoeIiYqSk5SVlpeYmZqio6Slpqeoqaqys7S1tre4ubrCw8TFxsfIycrS09TV1tfY2dri4+Tl5ufo6ery8/T19vf4+fr/2wBDAAYGBgYGBgoGBgoOCgoKDhIODg4OEhcSEhISEhccFxcXFxcXHBwcHBwcHBwiIiIiIiInJycnJywsLCwsLCwsLCz/2wBDAQcHBwsKCxMKChMuHxofLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi4uLi7/3QAEAAH/2gAMAwEAAhEDEQA/AMuGtSGsuGtSGjhX7J+g1z//2Q=="
)
scan.PRINTER_IP = "127.0.0.1"
scan.scan = lambda dpi: FAKE_JPEG  # no printer needed
scan.SAVE_DIR = Path(tempfile.mkdtemp(), "scans")  # keep test scans out of the real folder

server = ThreadingHTTPServer(("127.0.0.1", 0), scan.Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"


def fetch(path, method="GET"):
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, method=method)) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


assert fetch("/")[0] == 200
assert fetch("/scan?dpi=999", "POST")[0] == 400  # only 150/300/600 reach the printer
assert fetch("/file/unknown.pdf")[0] == 404

status, body, _ = fetch("/scan?dpi=300", "POST")
scan_id = json.loads(body)["id"]
assert status == 200
assert fetch(f"/file/{scan_id}.jpg")[1] == FAKE_JPEG
status, body, headers = fetch(f"/file/{scan_id}.pdf")
assert body.startswith(b"%PDF-") and FAKE_JPEG in body and headers["Content-Disposition"].endswith('.pdf"')
assert b"/Width 16 /Height 8" in body and b"/MediaBox [0 0 3.84 1.92]" in body  # 16 x 8 px at 300 dpi

saved = list(scan.SAVE_DIR.glob("scan-*.jpg"))  # the printer's JPEG stays on the server computer
assert saved and saved[0].read_bytes() == FAKE_JPEG

for _ in range(6):  # only the last 5 scans are kept
    fetch("/scan?dpi=150", "POST")
assert fetch(f"/file/{scan_id}.jpg")[0] == 404

server.shutdown()
print("ok")
