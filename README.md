# THIS IS A HACKING SIM PURELY FOR EDUCATION PURPOSE ONLY

Hacker's Room is an offline hacking **simulator**. Nothing is ever really attacked — every
password, PIN and "captured" piece of data is fabricated. It has three labs: **Wi-Fi hacking**,
**Website hacking**, and **Device hacking**. Each one guides you through the attack step by
step and then teaches you how to defend against it.

---

## 1. Wi-Fi Hacking

Simulate real-world Wi-Fi attacks: Brute-Force, Evil Twin, WPS PIN cracking, KRACK, and Packet Sniffing.

- **Brute-Force & Dictionary Attacks:** Attackers capture a WPA2 authentication handshake (often by briefly disconnecting a device so it automatically reconnects) and use software to test millions of common passwords or word combinations offline until a match is found.

- **Evil Twin & Rogue Access Points:** An attacker sets up a fake Wi-Fi hotspot using the exact same network name (SSID) as a legitimate one. When nearby devices connect to the stronger fake signal, the attacker can intercept traffic or show a fake router login page asking for the Wi-Fi password.

- **WPS PIN Cracking:** Wi-Fi Protected Setup (WPS) uses an 8-digit PIN to connect devices easily. Because of a design flaw in how older routers validate that PIN, attackers can guess it in a relatively small number of attempts and retrieve the main Wi-Fi password.

- **Exploiting Default Credentials & Unpatched Firmware:** Many users never change the router's default administrator username and password. Attackers scan for known router models, log into the admin panel using factory defaults, or exploit unpatched software bugs to take control of the network.

- **KRACK (Key Reinstallation Attacks):** This method targets a flaw in the WPA2 protocol itself rather than the password, tricking a device into reinstalling an already-used encryption key so the attacker can decrypt and read network traffic.

- **Packet Sniffing on Open Networks:** On public or unencrypted Wi-Fi, attackers don't need to break in at all — they simply use monitoring tools to capture unencrypted data packets floating through the air.

### How to defend against each method

- **Dictionary / Brute-Force** — Use WPA3 (which blocks offline password guessing) and a strong, 15+ character passphrase.
- **Evil Twin Hotspots** — Disable auto-connect on public networks and look out for unexpected "router update" pop-ups asking for your Wi-Fi password.
- **WPS PIN Cracking** — Turn off WPS completely inside your router's admin settings.
- **Default Credentials / Bugs** — Change the router's admin password immediately and enable automatic firmware updates.
- **Open Network Sniffing** — Use a trusted VPN whenever connecting to public Wi-Fi in cafes, airports, or hotels.

---

## 2. Website Hacking

Enter any website address. The lab shows a live preview and real public info about the site
(its IP, web server, and technology), then guides you through the way attackers work toward a
site's admin panel. The "admin username and password" it recovers at the end are fabricated.

- **Fingerprinting the server & tech stack:** Attackers first read a site's public response
  headers and page markup to learn what web server and software (e.g. WordPress, Nginx) it
  runs — because known software has known weaknesses.

- **Port & service scanning:** Tools like `nmap` probe which network services a server exposes
  (web, SSH, databases), mapping the "doors" an attacker might try.

- **Directory enumeration:** Tools like `gobuster` guess hidden paths (`/admin`, `/login`,
  `/.git`) to find login panels and files that weren't meant to be public.

- **SQL Injection:** If a login form passes user input straight into a database query,
  attackers can inject crafted text (`' OR 1=1--`) to bypass the login or dump the database.

- **Credential brute-forcing:** Tools like `hydra` hammer a login page with huge password
  lists until one works — devastating against weak or reused admin passwords.

### How to defend against each method

- **Fingerprinting** — Keep your CMS, plugins and server software fully patched so known
  weaknesses are already fixed, and avoid leaking version numbers in headers.
- **Open services** — Close ports you don't use and put databases/SSH behind a firewall; never
  expose a database directly to the internet.
- **Hidden directories** — Don't leave `/.git`, backups or admin tools publicly reachable;
  require authentication and return proper 404s.
- **SQL Injection** — Use parameterized queries / prepared statements so user input can never
  be executed as part of a query.
- **Admin logins** — Use long, unique admin passwords plus two-factor authentication (2FA),
  rate-limit login attempts, and hide the admin panel behind IP allow-listing or a VPN.

---

## 3. Device Hacking

Scan for real devices on your network or paired over Bluetooth, inspect one, then run a
simulated attack that "recovers" its credentials. The PIN and password revealed are fabricated.

- **Reachability check:** Attackers confirm a device is alive and responding over its link
  (e.g. `l2ping` over Bluetooth) before spending effort on it.

- **Service / profile enumeration:** Tools like `sdptool` list the services a device offers
  (audio, file transfer, remote control), revealing what can be talked to.

- **Pairing-PIN brute force:** Many devices protect pairing with a short 4- or 6-digit PIN.
  A short numeric PIN can be guessed in seconds, granting a trusted connection.

- **Credential dumping:** Once "paired," an attacker tries to pull stored secrets off the
  device — passwords, tokens, or configuration — especially on gadgets with weak protection.

### How to defend your devices

- **Change default PINs and passwords** immediately — factory defaults are the first thing
  attackers try.
- **Keep Bluetooth non-discoverable** when you're not actively pairing, and turn it off when
  not in use.
- **Update firmware** regularly so known device bugs are patched.
- **Don't pair with unknown devices**, and use longer PINs/passphrases where the device allows
  it — 4-digit PINs fall almost instantly.

---

## How to start the local server

```bash
cd Server
py -m pip install -r requirements.txt
py server.py
```

Then open **http://127.0.0.1:8765/** in your browser.

## Hosted preview (Vercel)

The project can also be hosted on [Vercel](https://vercel.com) as an online preview,
with one important limit: **the Wi-Fi and Device labs cannot work on any server.** They
read *your own computer's* hardware — the Wi-Fi adapter, the ARP cache, paired Bluetooth
devices — which a cloud server simply does not have. So in the hosted build:

| Lab | Hosted on Vercel | Run locally |
| --- | --- | --- |
| Website | ✅ fully works (DNS + live/proxied preview run from the server) | ✅ |
| Wi-Fi | ⚠️ shows a "run locally" notice | ✅ |
| Device | ⚠️ shows a "run locally" notice | ✅ |

The hosted Website lab runs from [`api/index.py`](api/index.py) — a self-contained Python
serverless function (standard library only). Routing and static hosting are set in
[`vercel.json`](vercel.json); [`.vercelignore`](.vercelignore) keeps the local-only
backend out of the deploy.

**To deploy:** at [vercel.com/new](https://vercel.com/new), import the
`RojGit/hackers-room` repository and click **Deploy** — Vercel auto-detects the Python
function and the config, no build settings needed.

### To push changes

```bash
cd hackers-room      # the project folder

git add -A
git commit -m "describe change"
git push
```

### To let a collaborator pull and push changes

```bash
gh repo add-collaborator RojGit/hackers-room THEIR_USERNAME --permission push

git clone https://github.com/RojGit/hackers-room.git
cd hackers-room

git add -A
git commit -m "Change summary"
git push

git pull
git push
```
Thank you for Roshan to help contribute to this project and other teachers and friends
---

> **Use it responsibly.** The skills shown here are real; using them against networks,
> websites, or devices you don't own is illegal. The goal of this project is the opposite of
> intrusion — to help you recognize these attacks and shut them down on your own systems.
>
> For a plain-English overview see [Info/OVERVIEW.md](Info/OVERVIEW.md); for a deep technical
> breakdown see [Info/DETAILS.md](Info/DETAILS.md).
