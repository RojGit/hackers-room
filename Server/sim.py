"""Educational attack SIMULATION layer for the Hacker's Room Wi-Fi lab.

Everything in this module is make-believe. It never touches, joins, or attacks a
real network. Real nearby SSIDs (from the passive Windows scan) are used only as
flavour so the lab feels personal; the passwords, WPS status, "captured" data and
crack results are all deterministically fabricated from each network's BSSID.

The point of the game is to match the RIGHT attack to a network's weakness, watch
a themed (fake) crack play out, and then read how to defend against that method.
"""

import hashlib
import math
import random
import re


# --- Fake password material (used ONLY to generate obviously made-up secrets) ---
_COMMON_WEAK = [
    "password", "password1", "123456789", "qwerty123", "letmein1",
    "admin123", "welcome1", "iloveyou", "sunshine1", "football",
    "monkey123", "dragon123", "superman", "trustno1", "changeme",
]
_WORDS = ["tiger", "falcon", "mango", "rocket", "ninja", "panda", "coffee",
          "river", "shadow", "cosmos", "pixel", "zebra", "orbit", "maple"]

# --- Attack catalogue. Defences are lifted straight from the project README. ---
METHODS = {
    "brute_force": {
        "name": "Brute-Force / Dictionary",
        "blurb": "Capture the WPA handshake (by briefly kicking a device off so it "
                 "reconnects), then test millions of common passwords offline until one fits.",
        "defense": "Use WPA3, which blocks offline password guessing, and a strong "
                   "15+ character passphrase that is not a dictionary word.",
        "yields": "password",
    },
    "evil_twin": {
        "name": "Evil Twin / Rogue AP",
        "blurb": "Broadcast a fake hotspot with the same SSID on a stronger signal. "
                 "When someone connects, show a fake 'router update' page that asks for the Wi-Fi password.",
        "defense": "Turn off auto-connect on public networks and never type your Wi-Fi "
                   "password into a 'router update' pop-up. Real routers never ask that way.",
        "yields": "password",
    },
    "wps_pin": {
        "name": "WPS PIN Cracking",
        "blurb": "Older routers validate the 8-digit WPS PIN in two halves, so it can be "
                 "guessed in ~11,000 tries instead of 100,000,000 — then it hands back the real password.",
        "defense": "Turn WPS off completely in your router's admin settings.",
        "yields": "password",
    },
    "krack": {
        "name": "KRACK (Key Reinstallation)",
        "blurb": "Attacks a flaw in the WPA2 handshake itself, forcing a device to reinstall "
                 "an already-used key so traffic can be decrypted. It does not reveal the Wi-Fi password.",
        "defense": "Keep every device patched — KRACK was fixed in 2017 updates — and prefer "
                   "WPA3, whose SAE handshake is not vulnerable.",
        "yields": "traffic",
    },
    "packet_sniff": {
        "name": "Packet Sniffing",
        "blurb": "On an open network there is nothing to break: monitoring tools simply read "
                 "the unencrypted packets travelling through the air.",
        "defense": "Use a trusted VPN on any public Wi-Fi so your traffic is encrypted even "
                   "when the network is not.",
        "yields": "traffic",
    },
}
METHOD_ORDER = ["brute_force", "evil_twin", "wps_pin", "krack", "packet_sniff"]


def _rng(seed_text, salt=""):
    digest = hashlib.sha256(f"{seed_text}|{salt}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _target_id(net):
    aps = net.get("access_points") or []
    if aps and aps[0].get("bssid"):
        return aps[0]["bssid"].lower()
    return f"hidden:{net.get('ssid','')}:{net.get('authentication','')}".lower()


def _category(net):
    """Collapse the security rating into what the attacks care about."""
    if net.get("public"):
        return "open"
    sec = net.get("security", "unknown")
    auth = (net.get("authentication") or "").lower()
    if "wpa3" in auth:
        return "wpa3"
    if "enterprise" in auth:
        return "enterprise"
    if sec in ("weak", "none"):
        return "legacy"          # WEP / TKIP / original WPA
    if sec == "good":
        return "wpa2"
    if sec == "strong":
        return "wpa3"
    return "wpa2"


def _estimate_distance_m(signal):
    """Rough distance from signal %, via a log-distance path-loss model.

    Honest caveat: this is an ESTIMATE from signal strength only, not a GPS fix.
    """
    if not signal:
        return None
    rssi = signal / 2.0 - 100.0          # 100% -> -50 dBm, 0% -> -100 dBm
    tx_power_1m, path_loss_n = -40.0, 3.0
    distance = 10 ** ((tx_power_1m - rssi) / (10 * path_loss_n))
    return round(max(0.5, min(distance, 120.0)), 1)


def _make_secret(net, rng, weak):
    base = re.sub(r"[^A-Za-z0-9]", "", net.get("ssid") or "") or "net"
    base = base[:10]
    if weak:
        style = rng.randrange(4)
        if style == 0:
            return rng.choice(_COMMON_WEAK)
        if style == 1:
            return f"{base.lower()}{rng.randrange(1, 9999)}"
        if style == 2:
            return f"{rng.choice(_WORDS)}{rng.randrange(10, 99)}"
        return f"{base}@{rng.randrange(100, 999)}"
    # Strong: long, mixed, not guessable from a wordlist.
    alpha = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789!@#$%&"
    return "".join(rng.choice(alpha) for _ in range(rng.randrange(16, 21)))


def _fake_loot(net, rng):
    host = rng.choice(["mail.example.net", "shop.example.com", "portal.local",
                       "cdn.example.org", "news.example.net"])
    user = rng.choice(["guest", "demo", "visitor", "user" + str(rng.randrange(10, 99))])
    cookie = "".join(rng.choice("0123456789abcdef") for _ in range(24))
    return [
        f"GET http://{host}/login  HTTP/1.1",
        f"   form: username={user}&remember=1",
        f"   Set-Cookie: session={cookie}",
        f"DNS query -> {host} (A {rng.randrange(2,223)}.{rng.randrange(0,255)}.x.x)",
        "NOTE: simulated plaintext — no real traffic was captured.",
    ]


def _difficulty_from_score(score):
    if score >= 80:
        return "trivial"
    if score >= 65:
        return "easy"
    if score >= 45:
        return "moderate"
    if score >= 25:
        return "hard"
    return "fortified"


_ETA = {"trivial": 3.0, "easy": 5.0, "moderate": 8.0, "hard": 12.0, "fortified": 14.0}


def _build_attacks(category, wps, weak, difficulty):
    """Return {method: {viable, reason, outcome, eta}} for every catalogue method."""
    out = {}

    def entry(viable, reason, outcome="win", eta_key=None):
        return {"viable": viable, "reason": reason, "outcome": outcome,
                "eta": _ETA[eta_key or difficulty]}

    # Brute-force / dictionary
    if category == "open":
        out["brute_force"] = entry(False, "Open network — there is no password to crack.", "na")
    elif category == "wpa3":
        out["brute_force"] = entry(False, "WPA3 blocks offline guessing, so brute force is infeasible.", "blocked")
    elif category == "enterprise":
        out["brute_force"] = entry(False, "Enterprise logins are per-user, not one shared passphrase.", "blocked")
    elif weak:
        out["brute_force"] = entry(True, "A handshake can be captured and this password is weak enough to appear in a wordlist.", "win",
                                   "trivial" if difficulty in ("trivial", "easy") else "easy")
    else:
        out["brute_force"] = entry(True, "You can capture a handshake, but this passphrase is strong — the wordlist may run dry.", "fail", "hard")

    # Evil twin — the human factor works regardless of crypto, except nothing to phish on open.
    if category == "open":
        out["evil_twin"] = entry(False, "An open network has no password for a victim to type.", "na")
    else:
        out["evil_twin"] = entry(True, "Crypto strength doesn't matter — a person can be tricked into typing the password into a fake page.", "win", "moderate")

    # WPS PIN
    if category == "open":
        out["wps_pin"] = entry(False, "Open networks don't use WPS.", "na")
    elif wps:
        out["wps_pin"] = entry(True, "WPS is enabled, so the 8-digit PIN can be brute-forced to recover the password.", "win", "easy")
    else:
        out["wps_pin"] = entry(False, "WPS is switched off on this router — no PIN to attack.", "blocked")

    # KRACK — WPA2-era handshake flaw. Decrypts traffic; in this lab the decrypted
    # stream contains a router-admin login, so the Wi-Fi passphrase is recovered.
    if category in ("wpa2", "legacy"):
        out["krack"] = entry(True, "The WPA2 handshake can be forced to reinstall a key, decrypting traffic — including a router-admin login that leaks the passphrase.", "win", "moderate")
    elif category == "wpa3":
        out["krack"] = entry(False, "WPA3's SAE handshake isn't vulnerable to KRACK.", "blocked")
    elif category == "open":
        out["krack"] = entry(False, "Nothing to reinstall — open networks have no WPA handshake.", "na")
    else:
        out["krack"] = entry(False, "This network's handshake isn't the vulnerable WPA2 type.", "blocked")

    # Packet sniffing — only pays off on open networks.
    if category == "open":
        out["packet_sniff"] = entry(True, "Traffic is unencrypted, so packets can be read straight off the air.", "loot", "trivial")
    else:
        out["packet_sniff"] = entry(False, "Traffic is encrypted — sniffing yields only scrambled data.", "blocked")

    return out


def _vuln_score(category, wps, weak, signal):
    base = {"open": 95, "legacy": 90, "wpa2": 55, "enterprise": 15, "wpa3": 20}.get(category, 50)
    score = base
    if wps and category not in ("open",):
        score += 15
    if weak and category in ("wpa2", "legacy"):
        score += 18
    if signal:
        score += (signal - 55) / 6.0      # closer / louder is a little easier
    return int(max(1, min(99, round(score))))


def enrich(networks):
    """Turn scanned networks into game targets.

    Returns (public_targets, secret_map):
      public_targets  -> safe to send to the browser (no answers)
      secret_map      -> {target_id: {secret, loot, ...}} kept server-side
    """
    public = []
    secrets = {}
    for net in networks:
        tid = _target_id(net)
        rng = _rng(tid)
        category = _category(net)

        if category == "open":
            wps = False
            weak = False
        elif category == "wpa3" or category == "enterprise":
            wps = rng.random() < 0.10
            weak = rng.random() < 0.08
        elif category == "legacy":
            wps = rng.random() < 0.60
            weak = rng.random() < 0.85
        else:  # wpa2
            wps = rng.random() < 0.45
            weak = rng.random() < 0.60

        signal = net.get("signal")
        score = _vuln_score(category, wps, weak, signal)
        difficulty = _difficulty_from_score(score)
        attacks = _build_attacks(category, wps, weak, difficulty)
        distance = _estimate_distance_m(signal)

        secret = None if category == "open" else _make_secret(net, rng, weak)
        loot = _fake_loot(net, rng)

        # A stable but meaningless angle, only so radar dots don't overlap.
        bearing = rng.randrange(0, 360)

        public_target = {
            "id": tid,
            "ssid": net.get("ssid"),
            "hidden": net.get("hidden", False),
            "connected": net.get("connected", False),
            "public": net.get("public", False),
            "authentication": net.get("authentication"),
            "encryption": net.get("encryption"),
            "security": net.get("security"),
            "security_note": net.get("security_note"),
            "signal": signal,
            "bands": net.get("bands", []),
            "access_points": net.get("access_points", []),
            "connection": net.get("connection"),
            "category": category,
            "wps_enabled": wps,
            "weak_password_hint": weak,   # a hint the player can read, not the password
            "vuln_score": score,
            "difficulty": difficulty,
            "distance_m": distance,
            "bearing": bearing,
            "attacks": attacks,
        }
        public.append(public_target)
        secrets[tid] = {"secret": secret, "loot": loot, "category": category,
                        "attacks": attacks, "ssid": net.get("ssid")}

    public.sort(key=lambda t: (-t["vuln_score"], -(t["signal"] or 0)))
    return public, secrets


def adjudicate(secret_entry, method):
    """Resolve an attack the player launched. Returns a result dict for the UI."""
    meta = METHODS.get(method)
    if meta is None:
        return {"ok": False, "error": "Unknown attack method."}

    attacks = secret_entry.get("attacks", {})
    spec = attacks.get(method, {"viable": False, "reason": "Not applicable to this target.",
                                "outcome": "na", "eta": 4.0})
    result = {
        "ok": True,
        "method": method,
        "method_name": meta["name"],
        "viable": spec["viable"],
        "reason": spec["reason"],
        "defense": meta["defense"],
        "eta": spec.get("eta", 6.0),
        "outcome": spec.get("outcome", "na"),
        "success": False,
        "secret": None,
        "loot": None,
    }
    if not spec["viable"]:
        return result

    outcome = spec.get("outcome")
    if outcome == "win":
        result["success"] = True
        result["secret"] = secret_entry.get("secret")
    elif outcome == "loot":
        result["success"] = True
        result["loot"] = secret_entry.get("loot")
    elif outcome == "fail":
        result["success"] = False
        result["reason"] = ("Wordlist exhausted — this passphrase was too strong to "
                            "appear in a dictionary. That is exactly why long, random "
                            "passwords work.")
    return result


# ===================================================================== WEBSITE
_SERVERS = ["nginx/1.18.0", "Apache/2.4.41", "LiteSpeed", "Microsoft-IIS/10.0",
            "cloudflare", "openresty/1.21.4"]
_STACKS = ["WordPress 5.8", "WordPress 6.2", "Joomla 3.9", "Drupal 9",
           "Laravel 9", "Django 4.1", "custom PHP", "Next.js 13"]
_FIRST = ["admin", "root", "webadmin", "sysop", "manager", "operator", "superuser", "wpadmin"]


def website_target(host, ip):
    """Fabricate (deterministically) the 'findings' for a simulated website hack."""
    rng = _rng("web:" + (host or "site"))
    # a plausibly trending popularity series (relative monthly visits)
    base = rng.randrange(40, 400)
    series, cur = [], base
    for _ in range(12):
        cur = max(10, int(cur * (0.88 + rng.random() * 0.4)))
        series.append(cur)
    user = rng.choice(_FIRST)
    pw_styles = [
        f"{user}{rng.randrange(1, 9999)}",
        f"{rng.choice(_WORDS)}{rng.randrange(10, 99)}!",
        f"Admin@{rng.randrange(1000, 9999)}",
        rng.choice(_COMMON_WEAK),
    ]
    return {
        "host": host,
        "ip": ip,
        "server": rng.choice(_SERVERS),
        "stack": rng.choice(_STACKS),
        "open_ports": sorted(rng.sample([21, 22, 25, 80, 110, 143, 443, 3306, 8080, 8443], 4)),
        "popularity": series,
        "rank": rng.randrange(1200, 9_900_000),
        "admin_user": user,
        "admin_pass": rng.choice(pw_styles),
        "db": rng.choice(["wp_users", "accounts", "app_db", "members", "cms_admin"]),
    }


# ====================================================================== DEVICE
_DEVICE_NAMES = [
    "Galaxy-S23", "iPhone-14", "Redmi-Note-12", "JBL-Flip-6", "boAt-Airdopes",
    "MI-Band-7", "HP-LaserJet", "Echo-Dot", "OnePlus-11", "Pixel-7",
    "Sony-WH1000", "Lenovo-Laptop", "Fire-TV-Stick", "Ring-Doorbell",
    "Samsung-TV", "Canon-Printer", "Realme-Buds", "Nest-Cam",
]
_DEVICE_OS = ["Android 13", "Android 14", "iOS 17", "RTOS 2.1", "Linux 5.15",
              "FreeRTOS", "WebOS 6", "Fire OS 8"]


def device_list(n=6):
    """Return n discoverable devices — only id + display name are exposed."""
    rng = random.Random()  # fresh each scan so the list feels live
    names = rng.sample(_DEVICE_NAMES, min(n, len(_DEVICE_NAMES)))
    out = []
    for name in names:
        suffix = "".join(rng.choice("0123456789ABCDEF") for _ in range(4))
        dev_id = f"{name}-{suffix}".lower()
        out.append({"id": dev_id, "name": name,
                    "link": rng.choice(["BT", "BT", "WiFi"])})
    return out


def device_target(dev_id):
    """Fabricate (deterministically) the data + credentials for one device."""
    rng = _rng("dev:" + (dev_id or "device"))
    name = (dev_id or "device").rsplit("-", 1)[0]
    mac = ":".join("%02X" % rng.randrange(0, 256) for _ in range(6))
    pin = "".join(str(rng.randrange(10)) for _ in range(rng.choice([4, 6])))
    pw_styles = [
        f"{name.lower()}{rng.randrange(1, 999)}",
        f"{rng.choice(_WORDS)}{rng.randrange(10, 99)}",
        rng.choice(_COMMON_WEAK),
        pin,
    ]
    return {
        "id": dev_id,
        "name": name,
        "mac": mac,
        "os": rng.choice(_DEVICE_OS),
        "link": rng.choice(["Bluetooth", "Wi-Fi Direct"]),
        "services": rng.sample(["A2DP", "HID", "SPP", "OBEX", "ftp", "telnet", "adb", "http"], 4),
        "pin": pin,
        "password": rng.choice(pw_styles),
        "default_creds": rng.random() < 0.5,
    }


def device_secret(seed_key):
    """Fabricate (deterministically) just the fake credentials for a REAL device."""
    rng = _rng("devsec:" + (seed_key or "device"))
    pin = "".join(str(rng.randrange(10)) for _ in range(rng.choice([4, 6])))
    name = (seed_key or "device").split(":")[-1][:10] or "device"
    pw_styles = [
        f"{rng.choice(_WORDS)}{rng.randrange(10, 99)}",
        rng.choice(_COMMON_WEAK),
        f"{name.lower()}{rng.randrange(1, 999)}",
        pin,
    ]
    return {
        "pin": pin,
        "password": rng.choice(pw_styles),
        "services": rng.sample(["A2DP", "HID", "SPP", "OBEX", "ftp", "telnet", "adb", "http", "upnp"], 4),
        "default_creds": rng.random() < 0.5,
    }
