"""Smoke check for the scan page without a printer: python3 test_scan.py"""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import scan

FAKE_JPEG = b"\xff\xd8fake\xff\xd9"
scan.PRINTER_IP = "127.0.0.1"
scan.scan = lambda dpi: FAKE_JPEG  # no printer needed
scan.to_pdf = lambda jpeg: b"%PDF-fake"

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
assert body == b"%PDF-fake" and headers["Content-Disposition"].endswith('.pdf"')

for _ in range(6):  # only the last 5 scans are kept
    fetch("/scan?dpi=150", "POST")
assert fetch(f"/file/{scan_id}.jpg")[0] == 404

server.shutdown()
print("ok")
