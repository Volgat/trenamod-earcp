import http.server
import os
import socketserver
import threading
import time

from playwright.sync_api import sync_playwright

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DIST_DIR = os.path.join(ROOT, "frontend", "dist")
OUT_DIR = os.path.join(ROOT, "docs", "screenshots")

os.makedirs(OUT_DIR, exist_ok=True)

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        return

def run():
    os.chdir(DIST_DIR)
    httpd = socketserver.TCPServer(("127.0.0.1", 5173), QuietHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    time.sleep(2)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto("http://127.0.0.1:5173/", wait_until="networkidle")
            page.screenshot(path=os.path.join(OUT_DIR, "board.png"), full_page=True)
            page.screenshot(path=os.path.join(OUT_DIR, "metrics.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto("http://127.0.0.1:5173/", wait_until="networkidle")
            page.screenshot(path=os.path.join(OUT_DIR, "mobile.png"), full_page=True)
            browser.close()
    except Exception as e:
        print(e)
    httpd.shutdown()

if __name__ == "__main__":
    run()
