import json
import platform
import re
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

import psutil

import sim

_USER_AGENT = "HackersRoomLab/1.0 (+educational security simulator)"


HOST = "127.0.0.1"
PORT = 8765
ROOT = Path(__file__).resolve().parent.parent / "Page"  # ../Page holds index.html, styles.css, app.js
# Only these files are served; nothing else on disk (e.g. server.py) is reachable.
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/wifi.html": ("wifi.html", "text/html; charset=utf-8"),
    "/website.html": ("website.html", "text/html; charset=utf-8"),
    "/device.html": ("device.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    # Self-hosted IBM Plex web fonts (same-origin so the strict CSP allows them).
    "/fonts/plex-sans-400.woff2": ("fonts/plex-sans-400.woff2", "font/woff2"),
    "/fonts/plex-sans-500.woff2": ("fonts/plex-sans-500.woff2", "font/woff2"),
    "/fonts/plex-sans-600.woff2": ("fonts/plex-sans-600.woff2", "font/woff2"),
    "/fonts/plex-sans-700.woff2": ("fonts/plex-sans-700.woff2", "font/woff2"),
    "/fonts/plex-mono-400.woff2": ("fonts/plex-mono-400.woff2", "font/woff2"),
    "/fonts/plex-mono-500.woff2": ("fonts/plex-mono-500.woff2", "font/woff2"),
    "/fonts/plex-mono-600.woff2": ("fonts/plex-mono-600.woff2", "font/woff2"),
    "/fonts/hackbot.otf": ("fonts/hackbot.otf", "font/otf"),  # display/wordmark face
}
_network_lock = threading.Lock()
_last_network = {}
_last_network_time = None

# Answers (fake passwords / loot) for the latest set of targets, kept server-side
# so they are not shipped to the browser until the player actually runs an attack.
_targets_lock = threading.Lock()
_secret_map = {}


def _network_interfaces():
    global _last_network, _last_network_time

    stats = psutil.net_if_stats()
    counters = psutil.net_io_counters(pernic=True)
    now = time.monotonic()

    with _network_lock:
        elapsed = now - _last_network_time if _last_network_time is not None else None
        previous = _last_network
        _last_network = {
            name: (counter.bytes_recv, counter.bytes_sent)
            for name, counter in counters.items()
        }
        _last_network_time = now

    interfaces = []
    names = sorted(set(stats) | set(counters))
    for index, name in enumerate(names, start=1):
        interface_stats = stats.get(name)
        counter = counters.get(name)
        prior = previous.get(name)
        receive_rate = None
        send_rate = None
        if elapsed and elapsed > 0 and counter and prior:
            receive_rate = max(0, counter.bytes_recv - prior[0]) / elapsed
            send_rate = max(0, counter.bytes_sent - prior[1]) / elapsed

        interfaces.append({
            "label": f"Adapter {index}",
            "is_up": bool(interface_stats and interface_stats.isup),
            "speed_mbps": interface_stats.speed if interface_stats else 0,
            "received_bytes": counter.bytes_recv if counter else 0,
            "sent_bytes": counter.bytes_sent if counter else 0,
            "receive_bytes_sec": receive_rate,
            "send_bytes_sec": send_rate,
        })
    return interfaces


def _temperatures():
    try:
        sensor_groups = psutil.sensors_temperatures()
    except (AttributeError, NotImplementedError, OSError):
        return False, []

    readings = []
    for sensor, entries in sensor_groups.items():
        for entry in entries:
            if entry.current is not None:
                readings.append({
                    "sensor": sensor,
                    "label": entry.label or sensor,
                    "celsius": entry.current,
                })
    return bool(readings), readings


def collect_stats():
    memory = psutil.virtual_memory()
    temperature_available, temperatures = _temperatures()
    return {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "system": {
            "platform": platform.system(),
            "release": platform.release(),
            "logical_cpus": psutil.cpu_count(logical=True),
            "cpu_percent": psutil.cpu_percent(interval=0.15),
            "memory_total": memory.total,
            "memory_used": memory.used,
            "memory_available": memory.available,
            "memory_percent": memory.percent,
            "uptime_seconds": max(0, int(time.time() - psutil.boot_time())),
            "temperature_available": temperature_available,
            "temperatures": temperatures,
        },
        "network": {
            "interfaces": _network_interfaces(),
        },
    }


OPEN_AUTH = {"open", "owe"}  # OWE = Enhanced Open (no password)


def _trigger_windows_scan():
    """Ask Windows to refresh its Wi-Fi list (WlanScan). Best effort; failures are ignored."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD),
                        ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]

        class WLAN_INTERFACE_INFO(ctypes.Structure):
            _fields_ = [("guid", GUID), ("desc", ctypes.c_wchar * 256), ("state", ctypes.c_uint)]

        class WLAN_INTERFACE_INFO_LIST(ctypes.Structure):
            _fields_ = [("count", wintypes.DWORD), ("index", wintypes.DWORD),
                        ("items", WLAN_INTERFACE_INFO * 1)]

        wlan = ctypes.windll.wlanapi
        handle = wintypes.HANDLE()
        version = wintypes.DWORD()
        if wlan.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)) != 0:
            return
        try:
            iface_list = ctypes.POINTER(WLAN_INTERFACE_INFO_LIST)()
            if wlan.WlanEnumInterfaces(handle, None, ctypes.byref(iface_list)) != 0:
                return
            try:
                count = iface_list.contents.count
                items = ctypes.cast(ctypes.byref(iface_list.contents.items),
                                    ctypes.POINTER(WLAN_INTERFACE_INFO * count)).contents
                for item in items:
                    wlan.WlanScan(handle, ctypes.byref(item.guid), None, None, None)
            finally:
                wlan.WlanFreeMemory(iface_list)
        finally:
            wlan.WlanCloseHandle(handle, None)
        time.sleep(3)  # Windows needs a few seconds to finish the scan
    except Exception:
        pass


def _run_netsh(*args):
    result = subprocess.run(
        ["netsh", *args],
        capture_output=True, text=True, timeout=10,
        encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return result.returncode, result.stdout or "", result.stderr or ""


def _kv(line):
    """Split a 'Key   : value' netsh line. Returns (key, value) or (None, None)."""
    if ":" not in line:
        return None, None
    key, _, value = line.partition(":")
    return key.strip(), value.strip()


def _security_rating(auth, encryption):
    """Plain-language rating of a network's security settings."""
    a, e = auth.lower(), encryption.lower()
    if a == "open" and e in ("none", ""):
        return "none", "No password and no encryption. Anyone nearby can read unencrypted traffic."
    if a == "owe":
        return "fair", "Enhanced Open: encrypted, but no password, so anyone can join."
    if "wep" in e or a in ("shared",):
        return "weak", "WEP encryption is broken and can be cracked in minutes."
    if "tkip" in e:
        return "weak", "TKIP encryption is outdated and has known weaknesses."
    if a.startswith("wpa") and not a.startswith(("wpa2", "wpa3")):
        return "weak", "Original WPA is outdated. WPA2 or WPA3 is recommended."
    if "wpa3" in a:
        return "strong", "WPA3: the current, strongest Wi-Fi security."
    if "wpa2" in a and "enterprise" in a:
        return "strong", "WPA2-Enterprise: each user signs in with their own account."
    if "wpa2" in a:
        return "good", "WPA2 with AES (CCMP). Secure if the password is strong."
    return "unknown", f"Unrecognized security type ({auth} / {encryption})."


def _connected_info():
    """Details of the network this PC is currently connected to, if any."""
    code, out, _ = _run_netsh("wlan", "show", "interfaces")
    if code != 0:
        return None
    fields = {}
    for line in out.splitlines():
        key, value = _kv(line)
        if key and key not in fields:
            fields[key] = value
    if fields.get("State", "").lower() != "connected" or not fields.get("SSID"):
        return None

    info = {
        "ssid": fields.get("SSID"),
        "bssid": fields.get("AP BSSID"),
        "rssi_dbm": fields.get("Rssi"),
        "receive_mbps": fields.get("Receive rate (Mbps)"),
        "transmit_mbps": fields.get("Transmit rate (Mbps)"),
    }
    iface = fields.get("Name")
    if iface:
        code, out, _ = _run_netsh("interface", "ip", "show", "config", f"name={iface}")
        if code == 0:
            dns_next = False
            for line in out.splitlines():
                key, value = _kv(line)
                if key == "IP Address":
                    info["ip_address"] = value
                elif key == "Subnet Prefix":
                    info["subnet"] = value
                elif key == "Default Gateway":
                    info["gateway"] = value
                elif key == "DHCP enabled":
                    info["dhcp"] = value
                elif key and key.startswith("DNS servers"):
                    info["dns"] = [value] if value and value.lower() != "none" else []
                    dns_next = True
                    continue
                elif dns_next and not key and line.strip():
                    info["dns"].append(line.strip())
                    continue
                dns_next = False
    return info


def scan_wifi():
    """List nearby Wi-Fi networks with the details Windows reports about them.

    Passwords are never read. IP details exist only for the connected network,
    since other networks do not reveal addresses until you join them.
    """
    if platform.system() != "Windows":
        return {"ok": False, "error": "Wi-Fi scanning is only implemented for Windows (netsh).", "networks": []}
    _trigger_windows_scan()
    try:
        code, output, err = _run_netsh("wlan", "show", "networks", "mode=bssid")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": f"netsh failed: {exc}", "networks": []}

    if code != 0 or "SSID" not in output:
        message = (output.strip() or err.strip() or "No wireless interface found.")
        if "location" in message.lower():
            message = ("Windows blocked the scan: turn on Location services "
                       "(Settings > Privacy & security > Location) and allow desktop apps.")
        return {"ok": False, "error": message.splitlines()[0][:300], "networks": []}

    raw = []
    net = ap = None
    for line in output.splitlines():
        stripped = line.strip()
        m = re.match(r"^SSID \d+\s*:\s?(.*)$", stripped)
        if m:
            net = {"ssid": m.group(1).strip(), "auth": "", "encryption": "", "network_type": "", "access_points": []}
            raw.append(net)
            ap = None
            continue
        if net is None:
            continue
        m = re.match(r"^BSSID \d+\s*:\s*(.+)$", stripped)
        if m:
            ap = {"bssid": m.group(1).strip()}
            net["access_points"].append(ap)
            continue
        key, value = _kv(stripped)
        if not key:
            continue
        if ap is None:
            if key == "Authentication":
                net["auth"] = value
            elif key == "Encryption":
                net["encryption"] = value
            elif key == "Network type":
                net["network_type"] = value
        else:
            if key == "Signal":
                ap["signal"] = int(value.rstrip("%").strip() or 0)
            elif key == "Radio type":
                ap["radio"] = value
            elif key == "Band":
                ap["band"] = value
            elif key == "Channel":
                ap["channel"] = value
            elif key == "Connected Stations":
                ap["stations"] = value

    connected = _connected_info()
    networks = {}
    for item in raw:
        name = item["ssid"] or "(hidden network)"
        hidden = not item["ssid"]
        key = (name, item["auth"]) if hidden else name
        entry = networks.get(key)
        if entry is None:
            rating, advice = _security_rating(item["auth"], item["encryption"])
            entry = networks[key] = {
                "ssid": name,
                "hidden": hidden,
                "public": item["auth"].lower() in OPEN_AUTH,
                "authentication": item["auth"],
                "encryption": item["encryption"],
                "network_type": item["network_type"],
                "security": rating,
                "security_note": advice,
                "access_points": [],
            }
        entry["access_points"].extend(item["access_points"])

    items = []
    for entry in networks.values():
        aps = sorted(entry["access_points"], key=lambda a: -a.get("signal", 0))
        entry["access_points"] = aps
        entry["signal"] = aps[0].get("signal") if aps else None
        entry["bands"] = sorted({a["band"] for a in aps if a.get("band")})
        is_connected = bool(connected and not entry["hidden"] and entry["ssid"] == connected["ssid"])
        entry["connected"] = is_connected
        entry["connection"] = connected if is_connected else None
        items.append(entry)

    items.sort(key=lambda n: (not n["connected"], n["hidden"], -(n["signal"] or 0)))
    return {
        "ok": True,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "networks": items,
    }


def build_targets():
    """Run a scan, enrich it into game targets, and stash the answers server-side."""
    scan = scan_wifi()
    if not scan.get("ok"):
        return {"ok": False, "error": scan.get("error", "Scan failed."), "targets": []}
    public, secrets = sim.enrich(scan["networks"])
    with _targets_lock:
        _secret_map.clear()
        _secret_map.update(secrets)
    return {
        "ok": True,
        "scanned_at": scan.get("scanned_at"),
        "methods": sim.METHODS,
        "method_order": sim.METHOD_ORDER,
        "targets": public,
    }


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
        ("drupal-settings" in low, "Drupal"),
        ("joomla" in low, "Joomla"),
        ("cf-ray" in headers, "Cloudflare"),
    ]
    for hit, label in checks:
        if hit and label not in tech:
            tech.append(label)
    return tech[:5]


def _fetch_site(urls):
    """Fetch the real page (first URL that works). Returns a dict of REAL data or None."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE   # some sites have odd certs; we only read public markup
    for url in urls:
        req = urllib.request.Request(url, headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,*/*",
            "Accept-Language": "en",
        })
        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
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
        import html as _htmlmod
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

        # Can this site be shown in a live <iframe>, or does it block framing?
        xfo = (headers.get("x-frame-options") or "").lower()
        csp_h = (headers.get("content-security-policy") or "").lower()
        frameable = True
        if "deny" in xfo or "sameorigin" in xfo:
            frameable = False
        if "frame-ancestors" in csp_h:
            m_fa = re.search(r"frame-ancestors([^;]*)", csp_h)
            allow = m_fa.group(1) if m_fa else ""
            if "*" not in allow:
                frameable = False

        return {
            "final_url": final_url,
            "status": status,
            "frameable": frameable,
            "server": headers.get("server", "unknown"),
            "powered_by": headers.get("x-powered-by"),
            "content_type": (headers.get("content-type") or "").split(";")[0],
            "title": unescape(og_title) if og_title else title,
            "description": (unescape(re.sub(r"\s+", " ", desc).strip())[:240]) if desc else None,
            "image": og_image,
            "favicon": favicon,
            "tech": _detect_tech(html, headers),
            "response_ms": elapsed,
            "page_kb": round(len(raw) / 1024, 1),
            "links": len(re.findall(r"<a\s", html, re.I)),
            "scripts": len(re.findall(r"<script\b", html, re.I)),
            "forms": len(re.findall(r"<form\b", html, re.I)),
            "images": len(re.findall(r"<img\b", html, re.I)),
            "has_login_form": has_login,
        }
    return None


def _host_from(url):
    """Pull a bare hostname out of user input, or None if it is unusable/blocked."""
    host = (url or "").strip()
    if not host:
        return None
    if "://" in host:
        host = host.split("://", 1)[1]
    host = host.split("/", 1)[0].split(":", 1)[0].split("@")[-1].strip()
    if not host or " " in host or "." not in host:
        return None
    low = host.lower()
    if low in ("localhost",) or low.startswith(("127.", "0.", "169.254.")) or low == "::1":
        return None
    return host


def _proxy_html(host):
    """Fetch the real page and return sanitized HTML bytes safe to show in a preview frame.

    Scripts are stripped and a <base> tag is injected so the site's own CSS, fonts and
    images resolve against the real origin. Returns None if the page can't be fetched.
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    html = final_url = None
    for url in (f"https://{host}", f"http://{host}"):
        req = urllib.request.Request(url, headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,*/*",
            "Accept-Language": "en",
        })
        try:
            with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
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

    # Strip all scripts (defense in depth; the preview CSP also blocks them).
    html = re.sub(r"<script\b[^>]*>.*?</script>", "", html, flags=re.I | re.S)
    html = re.sub(r"<script\b[^>]*/?>", "", html, flags=re.I)
    # Drop any in-page CSP / frame directives that could fight the preview.
    html = re.sub(
        r'<meta[^>]+http-equiv\s*=\s*["\']?(content-security-policy|x-frame-options)["\']?[^>]*>',
        "", html, flags=re.I,
    )
    # Inject <base> so relative URLs resolve to the real site.
    base_tag = f'<base href="{final_url}">'
    if re.search(r"<head[^>]*>", html, re.I):
        html = re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + base_tag, html, count=1, flags=re.I)
    else:
        html = base_tag + html
    return html.encode("utf-8", "replace")


def website_recon(url):
    """Real website recon: DNS + a live fetch of the page's own data. Credentials are fabricated."""
    if not (url or "").strip():
        return {"ok": False, "error": "Enter a website URL first."}
    host = _host_from(url)
    if host is None:
        low = (url or "").strip().lower()
        if low in ("localhost",) or low.startswith(("127.", "0.", "169.254.")) or low == "::1":
            return {"ok": False, "error": "Loopback / link-local addresses are blocked."}
        return {"ok": False, "error": "That does not look like a valid website address."}

    try:
        ip = socket.gethostbyname(host)
    except OSError:
        ip = None

    creds = sim.website_target(host, ip)        # fabricated admin_user / admin_pass / db
    live = _fetch_site([f"https://{host}", f"http://{host}"])

    data = {
        "ok": True,
        "host": host,
        "ip": ip if ip else "unresolved",
        "resolved": ip is not None,
        "live": live is not None,
        "admin_user": creds["admin_user"],
        "admin_pass": creds["admin_pass"],
        "db": creds["db"],
    }
    if live:
        data.update({
            "final_url": live["final_url"],
            "status": live["status"],
            "frameable": live["frameable"],
            "server": live["server"] or "unknown",
            "powered_by": live["powered_by"],
            "stack": ", ".join(live["tech"]) if live["tech"] else (live["powered_by"] or "unknown"),
            "tech": live["tech"],
            "title": live["title"] or host,
            "description": live["description"],
            "image": live["image"],
            "favicon": live["favicon"],
            "response_ms": live["response_ms"],
            "page_kb": live["page_kb"],
            "links": live["links"],
            "scripts": live["scripts"],
            "forms": live["forms"],
            "images": live["images"],
            "has_login_form": live["has_login_form"],
        })
    else:
        # Fetch failed (offline, blocked, timeout) — fall back so the lab still runs.
        data.update({
            "final_url": f"https://{host}",
            "status": None,
            "frameable": False,
            "server": creds["server"],
            "stack": creds["stack"],
            "tech": [creds["stack"]],
            "title": host,
            "description": None,
            "image": None,
            "favicon": f"https://{host}/favicon.ico",
            "response_ms": None, "page_kb": None,
            "links": None, "scripts": None, "forms": None, "images": None,
            "has_login_form": False,
        })
    return data


# A tiny MAC OUI -> vendor table so real devices get a friendly label.
_OUI = {
    "b8fbb3": "TP-Link", "fc9f2a": "Xiaomi", "201e88": "Intel", "2c1b1f": "Intel",
    "a4c138": "Telink", "d83134": "Roku", "f0ef86": "Google", "3c5ab4": "Google",
    "ac63be": "Amazon", "44650d": "Amazon", "e0987654"[:6]: "Apple", "a85e45": "Apple",
    "7c2ebd": "Samsung", "d0176a": "Samsung", "001a11": "Google", "b827eb": "Raspberry Pi",
    "dca632": "Raspberry Pi", "e4e0a6": "TP-Link", "503eaa": "Realtek", "c46e1f": "TP-Link",
    "005056": "VMware", "001c42": "Parallels", "f4f5e8": "Google", "9c8e99": "HP",
}

_device_lock = threading.Lock()
_device_map = {}


def _vendor(mac):
    key = mac.replace(":", "").replace("-", "").lower()[:6]
    return _OUI.get(key, "Unknown vendor")


def _parse_arp_devices():
    """Real LAN neighbours from the local ARP cache (IP + MAC). Passive, no scanning."""
    try:
        result = subprocess.run(["arp", "-a"], capture_output=True, text=True,
                                timeout=6, encoding="utf-8", errors="replace",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return []
    import socket
    devices = []
    seen = set()
    for line in (result.stdout or "").splitlines():
        m = re.search(r"(\d+\.\d+\.\d+\.\d+)\s+([0-9A-Fa-f]{2}(?:[-:][0-9A-Fa-f]{2}){5})\s+(\w+)", line)
        if not m:
            continue
        ip, mac_raw, kind = m.group(1), m.group(2), m.group(3).lower()
        mac = mac_raw.replace("-", ":").upper()
        head = mac.lower().replace(":", "")
        # skip broadcast / multicast / self-noise
        if ip.endswith(".255") or ip.startswith(("224.", "239.", "255.")):
            continue
        if head in ("ffffffffffff",) or head.startswith(("0100 5e".replace(" ", ""), "3333", "01005e")):
            continue
        if mac in seen:
            continue
        seen.add(mac)
        name = None
        try:
            socket.setdefaulttimeout(0.25)
            name = socket.gethostbyaddr(ip)[0].split(".")[0]
        except Exception:
            name = None
        finally:
            socket.setdefaulttimeout(None)
        vendor = _vendor(mac)
        if not name:
            name = f"{vendor} device" if vendor != "Unknown vendor" else f"Device-{mac[-5:].replace(':','')}"
        devices.append({"id": mac.lower(), "name": name, "link": "Wi-Fi/LAN",
                        "ip": ip, "mac": mac, "vendor": vendor, "kind": kind})
    return devices


def _parse_bt_devices():
    """Real paired/known Bluetooth devices by friendly name (Windows, best effort)."""
    if platform.system() != "Windows":
        return []
    ps = ("Get-PnpDevice -Class Bluetooth -PresentOnly -ErrorAction SilentlyContinue | "
          "Where-Object { $_.FriendlyName -and $_.FriendlyName -notmatch "
          "'Adapter|Radio|Enumerator|Module|Generic|Microsoft|Service|Profile|Wireless|"
          "Intel|Realtek|Qualcomm|Broadcom|USB|Host|Controller|Device$' } | "
          "Select-Object -ExpandProperty FriendlyName -Unique")
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                                capture_output=True, text=True, timeout=8,
                                encoding="utf-8", errors="replace",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return []
    devices = []
    for raw in (result.stdout or "").splitlines():
        name = raw.strip()
        if not name:
            continue
        import hashlib as _h
        h = _h.sha1(name.encode("utf-8")).hexdigest()
        mac = ":".join(h[i:i + 2] for i in range(0, 12, 2)).upper()
        devices.append({"id": "bt:" + h[:10], "name": name, "link": "Bluetooth",
                        "ip": None, "mac": mac, "vendor": "paired device", "kind": "bluetooth"})
    return devices


def device_scan():
    devices = _parse_bt_devices() + _parse_arp_devices()
    with _device_lock:
        _device_map.clear()
        for d in devices:
            _device_map[d["id"]] = d
    return {"ok": True, "devices": devices}


def device_recon(dev_id):
    if not dev_id:
        return {"ok": False, "error": "No device selected."}
    with _device_lock:
        dev = _device_map.get(dev_id)
    if dev is None:
        return {"ok": False, "error": "Unknown device — run a scan first."}
    secret = sim.device_secret(dev["mac"] or dev["id"])
    os_guess = {"Bluetooth": "Embedded BT firmware"}.get(dev["link"], "Networked host")
    data = {
        "ok": True,
        "id": dev["id"], "name": dev["name"], "link": dev["link"],
        "ip": dev["ip"], "mac": dev["mac"], "vendor": dev["vendor"],
        "os": os_guess,
        "services": secret["services"], "pin": secret["pin"],
        "password": secret["password"], "default_creds": secret["default_creds"],
    }
    return data


def run_attack(target_id, method):
    """Adjudicate a simulated attack against a previously scanned target."""
    with _targets_lock:
        entry = _secret_map.get((target_id or "").lower())
    if entry is None:
        return {"ok": False, "error": "Unknown target. Run a scan first, then attack."}
    return sim.adjudicate(entry, method)


class DashboardHandler(BaseHTTPRequestHandler):
    def _send(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self'; "
            "script-src 'self'; connect-src 'self'; "
            "img-src 'self' data: https: http:; frame-src 'self' https: http:",
        )
        self.end_headers()
        self.wfile.write(body)

    def _serve_proxy(self, url):
        """Serve a real page's sanitized HTML for the in-lab preview frame."""
        host = _host_from(url)
        if host is None:
            self._send(400, "text/plain; charset=utf-8", b"bad or blocked url")
            return
        try:
            body = _proxy_html(host)
        except Exception:
            body = None
        if body is None:
            body = (b"<!doctype html><meta charset=utf-8>"
                    b"<body style='margin:0;font:14px monospace;background:#04110c;color:#7CFBA6;"
                    b"display:flex;align-items:center;justify-content:center;height:100vh'>"
                    b"Could not load this page for preview. Use OPEN &#8599; to view it live.</body>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # Permissive CSP for the preview doc so the real site's CSS/fonts/images load,
        # but scripts stay blocked so nothing in the fetched page can run.
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; img-src * data: blob:; style-src * 'unsafe-inline'; "
            "font-src * data:; media-src * data:; frame-src *",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return

        if path == "/api/stats":
            body = json.dumps(collect_stats()).encode("utf-8")
            self._send(200, "application/json; charset=utf-8", body)
            return

        if path == "/api/wifi":
            body = json.dumps(scan_wifi()).encode("utf-8")
            self._send(200, "application/json; charset=utf-8", body)
            return

        if path == "/api/targets":
            body = json.dumps(build_targets()).encode("utf-8")
            self._send(200, "application/json; charset=utf-8", body)
            return

        if path == "/api/attack":
            query = parse_qs(urlsplit(self.path).query)
            target_id = (query.get("id") or [""])[0]
            method = (query.get("method") or [""])[0]
            body = json.dumps(run_attack(target_id, method)).encode("utf-8")
            self._send(200, "application/json; charset=utf-8", body)
            return

        if path == "/api/website":
            query = parse_qs(urlsplit(self.path).query)
            body = json.dumps(website_recon((query.get("url") or [""])[0])).encode("utf-8")
            self._send(200, "application/json; charset=utf-8", body)
            return

        if path == "/api/proxy":
            query = parse_qs(urlsplit(self.path).query)
            self._serve_proxy((query.get("url") or [""])[0])
            return

        if path == "/api/device/scan":
            body = json.dumps(device_scan()).encode("utf-8")
            self._send(200, "application/json; charset=utf-8", body)
            return

        if path == "/api/device":
            query = parse_qs(urlsplit(self.path).query)
            body = json.dumps(device_recon((query.get("id") or [""])[0])).encode("utf-8")
            self._send(200, "application/json; charset=utf-8", body)
            return

        if path in STATIC_FILES:
            filename, content_type = STATIC_FILES[path]
            body = (ROOT / filename).read_bytes()
            self._send(200, content_type, body)
            return

        self.send_error(404, "Not found")


class DashboardServer(ThreadingHTTPServer):
    # On Windows, SO_REUSEADDR lets a second copy bind the same port silently,
    # and the old copy keeps answering. Refuse instead so stale servers are obvious.
    allow_reuse_address = platform.system() != "Windows"


def main():
    try:
        server = DashboardServer((HOST, PORT), DashboardHandler)
    except OSError:
        print(f"Port {PORT} is already in use: another copy of server.py is probably running.")
        print("Stop it (Ctrl+C in its window) and start this one again.")
        raise SystemExit(1)
    print(f"Nightwatch is serving on http://{HOST}:{PORT}/ (loopback only)")
    print("Press Ctrl+C to stop.")
    server.serve_forever()


if __name__ == "__main__":
    main()
