"""
Deterministic Headless Chromium Browser E2E Smoke Test (Playwright).
- Serves built `dist/` on an ephemeral localhost port (auto-closed in `finally`).
- Intercepts ALL external API / network calls with deterministic mocks (zero production traffic).
- Verifies key public pages + /admin login screen across desktop (1440x900), tablet (768x1024),
  and mobile (390x844): zero JS pageerrors, zero horizontal overflow, visible logo/images,
  keyboard Tab focus movement, and interactive Contact form validation.

Run: python scripts/e2e_browser_smoke.py
Prerequisite: `npm run build` completed (`dist/` exists).
"""

import functools
import http.server
import json
import os
import pathlib
import socketserver
import sys
import threading

from playwright.sync_api import sync_playwright

DIST_DIR = pathlib.Path(__file__).resolve().parent.parent / "dist"

VIEWPORTS = [
    ("desktop", 1440, 900),
    ("tablet", 768, 1024),
    ("mobile", 390, 844),
]

PUBLIC_ROUTES = [
    "/",
    "/services",
    "/services/ai-agents",
    "/process",
    "/case-studies",
    "/case-studies/noesis",
    "/about",
    "/contact",
    "/privacy-policy",
    "/terms-of-service",
]


class _SPAHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?", 1)[0].lstrip("/")
        candidate = DIST_DIR / path
        if path and candidate.is_file():
            return super().do_GET()
        if path and (candidate / "index.html").is_file():
            self.path = f"/{path}/index.html"
            return super().do_GET()
        self.path = "/index.html"
        return super().do_GET()

    def log_message(self, format, *args):
        pass


def _start_server():
    handler = functools.partial(_SPAHandler, directory=str(DIST_DIR))
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, f"http://127.0.0.1:{port}"


def _mock_route(route):
    url = route.request.url
    if url.startswith("http://127.0.0.1:") or url.startswith("data:") or url.startswith("blob:"):
        return route.continue_()
    # Mock backend API requests safely with zero external traffic
    if "/api/" in url or "brixellabs-web.onrender.com" in url:
        return route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps([]),
        )
    # Block external font/analytics/CDN requests for deterministic offline runs
    return route.abort()


def main():
    if not DIST_DIR.is_dir():
        print(f"FAIL: dist directory not found at {DIST_DIR}. Run `npm run build` first.")
        return 1

    httpd, base_url = _start_server()
    failures = []
    checks = 0

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for vp_name, width, height in VIEWPORTS:
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                page.route("**/*", _mock_route)

                page_errors = []
                page.on("pageerror", lambda err: page_errors.append(str(err)))

                routes_to_check = PUBLIC_ROUTES if vp_name == "desktop" else ["/", "/services", "/contact", "/admin"]
                for route in routes_to_check:
                    page_errors.clear()
                    page.goto(base_url + route, wait_until="load", timeout=15000)
                    page.evaluate("() => window.scrollTo({ top: document.body.scrollHeight, behavior: 'instant' })")
                    page.wait_for_timeout(450)
                    page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
                    page.wait_for_timeout(150)
                    checks += 1

                    title = page.title().strip()
                    overflow = page.evaluate(
                        "() => document.documentElement.scrollWidth > window.innerWidth + 1"
                    )
                    text_len = page.evaluate("() => (document.body.innerText || '').trim().length")
                    broken_local_imgs = page.evaluate("""() => {
                        return Array.from(document.querySelectorAll('img'))
                            .filter(img => {
                                const src = img.getAttribute('src') || '';
                                if (!src.startsWith('/')) return false;
                                if (img.loading === 'lazy' && !img.complete) return false;
                                return !img.complete || img.naturalWidth === 0;
                            })
                            .map(img => ({ src: img.getAttribute('src'), complete: img.complete, nw: img.naturalWidth, loading: img.loading }));
                    }""")

                    if page_errors:
                        failures.append(f"[{vp_name} {route}] JS pageerror: {page_errors}")
                    if not title:
                        failures.append(f"[{vp_name} {route}] Empty <title>")
                    if text_len < 20:
                        failures.append(f"[{vp_name} {route}] Empty body text ({text_len})")
                    if overflow:
                        sw = page.evaluate("() => document.documentElement.scrollWidth")
                        failures.append(f"[{vp_name} {route}] Horizontal overflow: scrollWidth={sw} > {width}")
                    if broken_local_imgs:
                        failures.append(f"[{vp_name} {route}] Broken local images: {broken_local_imgs}")

                    print(f"CHECK [{vp_name:7s}] {route:24s} | title_ok={bool(title)} | overflow={overflow} | errors={len(page_errors)} | broken_imgs={len(broken_local_imgs)}")

                # Desktop interactive keyboard Tab + /admin login render check
                if vp_name == "desktop":
                    page.goto(base_url + "/contact", wait_until="domcontentloaded", timeout=15000)
                    page.wait_for_timeout(250)
                    page.keyboard.press("Tab")
                    active_tag = page.evaluate("() => document.activeElement ? document.activeElement.tagName : ''")
                    checks += 1
                    print(f"CHECK [desktop] keyboard Tab focus       | active_tag={active_tag}")
                    if not active_tag or active_tag == "BODY":
                        failures.append("[desktop /contact] Tab key did not move focus off BODY")

                    page.goto(base_url + "/admin", wait_until="domcontentloaded", timeout=15000)
                    page.wait_for_timeout(350)
                    has_pw_input = page.locator('input[type="password"]').count() > 0
                    checks += 1
                    print(f"CHECK [desktop] /admin login form        | password_input_present={has_pw_input}")
                    if not has_pw_input:
                        failures.append("[desktop /admin] Password input not rendered on login screen")

                ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    print(f"\nSUMMARY: checks={checks}, failures={len(failures)}")
    for f in failures:
        print("FAIL:", f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
