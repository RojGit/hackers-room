"""Vercel serverless entry point for the hosted (cloud) version of Hacker's Room.

Only the WEBSITE lab can work in the cloud: it is just server-side DNS + an HTTP
fetch + a sanitized proxy, which a serverless function can do. The Wi-Fi and Device
labs read the visitor's OWN machine (Wi-Fi adapter, ARP cache, Bluetooth), which no
server has — so those endpoints return an honest "run locally" message here.

This file is intentionally self-contained (standard library only) so the Vercel
deploy needs no third-party packages and no cross-folder imports. The website logic
mirrors Server/server.py; the full local app (all three labs) still lives there.
"""

import hashlib
import html as _htmlmod
import json
import random
import re
import socket
import ssl
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urljoin, urlsplit

_USER_AGENT = "HackersRoomLab/1.0 (+educational security simulator)"

LOCAL_ONLY = {
    "ok": False,
    "error": "This lab reads your own computer's hardware, so it only works when you "
             "download the project and run it locally (see the README). The hosted "
             "version can run the Website lab only.",
}

# --- deterministic fabricated website creds (mirrors sim.website_target) ---
_WORDS = ["tiger", "falcon", "mango", "rocket", "ninja", "panda", "coffee",
          "river", "shadow", "cosmos", "pixel", "zebra", "orbit", "maple"]
_COMMON_WEAK = ["password", "password1", "123456789", "qwerty123", "letmein1",
                "admin123", "welcome1", "iloveyou", "sunshine1", "changeme"]
_FIRST = ["admin", "root", "webadmin", "sysop", "manager", "operator", "superuser", "wpadmin"]
_SERVERS = ["nginx/1.18.0", "Apache/2.4.41", "LiteSpeed", "Microsoft-IIS/10.0",
            "cloudflare", "openresty/1.21.4"]
_STACKS = ["WordPress 5.8", "WordPress 6.2", "Joomla 3.9", "Drupal 9",
           "Laravel 9", "Django 4.1", "custom PHP", "Next.js 13"]


def _rng(seed):
    digest = hashlib.sha256(("web:" + (seed or "site")).encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _fake_web(host):
    rng = _rng(host)
    user = rng.choice(_FIRST)
    pw_styles = [
        f"{user}{rng.randrange(1, 9999)}",
        f"{rng.choice(_WORDS)}{rng.randrange(10, 99)}!",
        f"Admin@{rng.randrange(1000, 9999)}",
        rng.choice(_COMMON_WEAK),
    ]
    return {
        "server": rng.choice(_SERVERS),
        "stack": rng.choice(_STACKS),
        "admin_user": user,
        "admin_pass": rng.choice(pw_styles),
        "db": rng.choice(["wp_users", "accounts", "app_db", "members", "cms_admin"]),
    }


# --- HTML helpers (copied from Server/server.py) ---
def _attr(tag, name):
    m = re.search(name + r'''\s*=\s*["']([^"']+)["']''', tag, re.I)
    return m.group(1).strip() if m else None


def _meta(html, key, prop="name"):
    m = re.search(r'<meta[^>]+' + prop + r'''\s*=\s*["']''' + re.escape(key) +
                  r'''["'][^>]*>''', html, re.I)
    return _attr(m.group(0), "content") if m else None


def _detect_tech(html, headers):
    low = html.lower()
    tech = []
    gen = _meta(html, "generator")
    if gen:
        tech.append(gen.split(",")[0].strip())
    checks = [
        ("wp-content" in low or "wp-json" in low, "WordPress"),
        ("/sites/default/" in low or "drupal" in low, "Drupal"),
        ("cdn.shopify.com" in low or "shopify" in low, "Shopify"),
        ("static.wixstatic" in low or "wix.com" in low, "Wix"),
        ("squarespace" in low, "Squarespace"),
        ("_next/" in low or "__next_data__" in low, "Next.js"),
        ("data-reactroot" in low or "react" in low, "React"),
        ("ng-version" in low, "Angular"),
        ("joomla" in low, "Joomla"),
        ("cf-ray" in headers, "Cloudflare"),
    ]
    for hit, label in checks:
        if hit and label not in tech:
            tech.append(label)
    return tech[:5]


def _host_from(url):
    host = (url or "").strip()
    if not host:
        return None
    if "://" in host:
        host = host.split("://", 1)[1]
    host = host.split("/", 1)[0].split(":", 1)[0].split("@")[-1].strip()
    if not host or " " in host or "." not in host:
        return None
    low = host.lower()
    if low in ("localhost",) or low.startswith(("127.", "0.", "169.254.", "10.", "192.168.")) or low == "::1":
        return None
    return host


def _fetch_site(urls):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    for url in urls:
        req = urllib.request.Request(url, headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,*/*",
            "Accept-Language": "en",
        })
        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=4, context=ctx) as resp:
                final_url = resp.geturl()
                status = getattr(resp, "status", resp.getcode())
                headers = {k.lower(): v for k, v in resp.headers.items()}
                raw = resp.read(500_000)
        except (urllib.error.URLError, ssl.SSLError, OSError, ValueError):
            continue
        elapsed = int((time.monotonic() - start) * 1000)
        charset = "utf-8"
        m_cs = re.search(r"charset=([\w-]+)", headers.get("content-type", ""), re.I)
        if m_cs:
            charset = m_cs.group(1)
        try:
            html = raw.decode(charset, "replace")
        except (LookupError, TypeError):
            html = raw.decode("utf-8", "replace")
        unescape = _htmlmod.unescape

        title = None
        mt = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        if mt:
            title = unescape(re.sub(r"\s+", " ", mt.group(1)).strip())[:160]
        og_title = _meta(html, "og:title", "property") or _meta(html, "og:title")
        desc = (_meta(html, "description") or _meta(html, "og:description", "property")
                or _meta(html, "og:description"))
        og_image = _meta(html, "og:image", "property") or _meta(html, "og:image")
        if og_image:
            og_image = urljoin(final_url, og_image)

        favicon = None
        for lm in re.findall(r"<link[^>]+>", html, re.I):
            rel = (_attr(lm, "rel") or "").lower()
            if "icon" in rel:
                href = _attr(lm, "href")
                if href:
                    favicon = urljoin(final_url, href)
                    break
        if not favicon:
            favicon = urljoin(final_url, "/favicon.ico")

        has_login = bool(re.search(r'type\s*=\s*["\']password["\']', html, re.I))
        xfo = (headers.get("x-frame-options") or "").lower()
        csp_h = (headers.get("content-security-policy") or "").lower()
        frameable = True
        if "deny" in xfo or "sameorigin" in xfo:
            frameable = False
        if "frame-ancestors" in csp_h:
            m_fa = re.search(r"frame-ancestors([^;]*)", csp_h)
            if "*" not in (m_fa.group(1) if m_fa else ""):
                frameable = False

        return {
            "final_url": final_url, "status": status, "frameable": frameable,
            "server": headers.get("server", "unknown"),
            "powered_by": headers.get("x-powered-by"),
            "title": unescape(og_title) if og_title else title,
            "description": (unescape(re.sub(r"\s+", " ", desc).strip())[:240]) if desc else None,
            "image": og_image, "favicon": favicon,
            "tech": _detect_tech(html, headers),
            "response_ms": elapsed, "page_kb": round(len(raw) / 1024, 1),
            "links": len(re.findall(r"<a\s", html, re.I)),
            "scripts": len(re.findall(r"<script\b", html, re.I)),
            "forms": len(re.findall(r"<form\b", html, re.I)),
            "images": len(re.findall(r"<img\b", html, re.I)),
            "has_login_form": has_login,
        }
    return None


def _proxy_html(host):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    html = final_url = None
    for url in (f"https://{host}", f"http://{host}"):
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT,
                                                   "Accept": "text/html,*/*"})
        try:
            with urllib.request.urlopen(req, timeout=4, context=ctx) as resp:
                final_url = resp.geturl()
                headers = {k.lower(): v for k, v in resp.headers.items()}
                raw = resp.read(1_500_000)
        except (urllib.error.URLError, ssl.SSLError, OSError, ValueError):
            continue
        charset = "utf-8"
        m_cs = re.search(r"charset=([\w-]+)", headers.get("content-type", ""), re.I)
        if m_cs:
            charset = m_cs.group(1)
        try:
            html = raw.decode(charset, "replace")
        except (LookupError, TypeError):
            html = raw.decode("utf-8", "replace")
        break
    if html is None:
        return None
    html = re.sub(r"<script\b[^>]*>.*?</script>", "", html, flags=re.I | re.S)
    html = re.sub(r"<script\b[^>]*/?>", "", html, flags=re.I)
    html = re.sub(r'<meta[^>]+http-equiv\s*=\s*["\']?(content-security-policy|x-frame-options)["\']?[^>]*>',
                  "", html, flags=re.I)
    base_tag = f'<base href="{final_url}">'
    if re.search(r"<head[^>]*>", html, re.I):
        html = re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + base_tag, html, count=1, flags=re.I)
    else:
        html = base_tag + html
    return html.encode("utf-8", "replace")


def website_recon(url):
    if not (url or "").strip():
        return {"ok": False, "error": "Enter a website URL first."}
    host = _host_from(url)
    if host is None:
        return {"ok": False, "error": "That does not look like a valid public website address."}
    try:
        ip = socket.gethostbyname(host)
    except OSError:
        ip = None
    creds = _fake_web(host)
    live = _fetch_site([f"https://{host}", f"http://{host}"])
    data = {"ok": True, "host": host, "ip": ip or "unresolved", "resolved": ip is not None,
            "live": live is not None, "admin_user": creds["admin_user"],
            "admin_pass": creds["admin_pass"], "db": creds["db"]}
    if live:
        data.update({
            "final_url": live["final_url"], "status": live["status"], "frameable": live["frameable"],
            "server": live["server"] or "unknown", "powered_by": live["powered_by"],
            "stack": ", ".join(live["tech"]) if live["tech"] else (live["powered_by"] or "unknown"),
            "tech": live["tech"], "title": live["title"] or host, "description": live["description"],
            "image": live["image"], "favicon": live["favicon"], "response_ms": live["response_ms"],
            "page_kb": live["page_kb"], "links": live["links"], "scripts": live["scripts"],
            "forms": live["forms"], "images": live["images"], "has_login_form": live["has_login_form"],
        })
    else:
        data.update({
            "final_url": f"https://{host}", "status": None, "frameable": False,
            "server": creds["server"], "stack": creds["stack"], "tech": [creds["stack"]],
            "title": host, "description": None, "image": None,
            "favicon": f"https://{host}/favicon.ico", "response_ms": None, "page_kb": None,
            "links": None, "scripts": None, "forms": None, "images": None, "has_login_form": False,
        })
    return data


class handler(BaseHTTPRequestHandler):
    def _json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parts = urlsplit(self.path)
        q = parse_qs(parts.query)
        # Vercel's rewrite ("/api/(.*)" -> "/api/index?__route=$1") passes the
        # real endpoint in __route; fall back to the path for direct/local calls.
        route = (q.get("__route") or [parts.path])[0].strip("/")
        seg = route.rsplit("/", 1)[-1]
        if seg == "website":
            self._json(website_recon((q.get("url") or [""])[0]))
            return
        if seg == "proxy":
            host = _host_from((q.get("url") or [""])[0])
            body = None
            if host:
                try:
                    body = _proxy_html(host)
                except Exception:
                    body = None
            if body is None:
                body = (b"<!doctype html><meta charset=utf-8>"
                        b"<body style='margin:0;font:14px monospace;background:#071a1d;color:#8bbb92;"
                        b"display:flex;align-items:center;justify-content:center;height:100vh'>"
                        b"Could not load this page for preview. Use OPEN &#8599; to view it live.</body>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; img-src * data: blob:; style-src * 'unsafe-inline'; "
                             "font-src * data:; media-src * data:; frame-src *")
            self.end_headers()
            self.wfile.write(body)
            return
        # Wi-Fi / device / stats / targets / attack — local-only in the cloud.
        self._json(LOCAL_ONLY)
