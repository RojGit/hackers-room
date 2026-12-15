# Hacker's Room — A Plain-English Overview

**Hacker's Room is a hacking *simulator* that teaches you how common cyber-attacks work —
and, more importantly, how to protect yourself from them.** It runs entirely on your own
computer, looks like a movie "hacker desktop," and lets you safely *play* the role of an
attacker so you can understand the threats you hear about in the news.

Think of it like a flight simulator: pilots practice emergencies without ever putting a real
plane at risk. Here, you practice "hacking" without ever touching a real network, website, or
device.

---

## What you can do in it

You pick one of three labs and follow guided, on-screen steps — typing the real commands
yourself in a terminal — until you "break in." Each lab ends by explaining **how to defend
against what you just did.**

- **Wi-Fi Lab** — scans the real Wi-Fi networks around you (names only), rates how weak each
  one looks, and lets you try five classic attacks against them.
- **Website Lab** — type any website address; it shows a live preview and real public info
  about the site, then walks you through a mock break-in to its "admin panel."
- **Device Lab** — finds real gadgets on your network or paired over Bluetooth and runs a
  simulated attack to "recover" their credentials.

The five Wi-Fi attacks it teaches: **Brute-Force, Evil Twin, WPS PIN cracking, KRACK, and
Packet Sniffing** — the same techniques covered in real security courses.

---

## Why it's safe (the security model)

This is the most important part. The project is built so it **cannot** do harm, by design:

1. **It never actually attacks anything.** Every password, PIN, and "captured" piece of data
   is **fake** — invented by the program on the spot. No real network is joined, no real
   device is touched, no real account is broken into.

2. **It only *reads* things that are already public to you.** The names of nearby Wi-Fi
   networks are broadcast to everyone anyway; the list of devices comes from your own
   computer's memory; website info is just a normal page visit, like opening it in a browser.
   It never reads real passwords.

3. **It runs only on your machine.** The program is locked to your computer's internal
   address (`127.0.0.1`), so nothing on the internet or your network can reach it. It's a
   private sandbox.

4. **It refuses to leak your personal details.** When it looks up a website for you, it
   identifies itself generically and blocks any attempt to point it back at your own system.

In short: **you get the realistic *experience* of an attack without any of the real-world
consequences or risk.**

---

## What this project contributes

- **Turns scary jargon into understanding.** Terms like "Evil Twin" or "KRACK" stop being
  mysterious once you've watched them play out step by step.

- **Teaches defense, not just offense.** Every successful "hack" ends with concrete advice:
  use WPA3, turn off WPS, don't type your Wi-Fi password into pop-ups, use a VPN on public
  Wi-Fi, keep devices updated. The real goal is to make people **harder to hack.**

- **Hands-on, not passive.** You don't just read — you type the actual security-tool commands
  (`aircrack-ng`, `nmap`, `hydra`, and so on), so the lessons stick.

- **Honest about what's real.** It clearly labels what is genuine (a Wi-Fi name, a website's
  IP) versus what is made up (every password), so you learn where real risk actually lives —
  e.g. distance is *estimated* from signal strength, not pinpointed by GPS, and it says so.

- **A safe teaching tool.** Because it can't cause harm, it's suitable for students,
  classrooms, and the simply curious to explore security without crossing any legal or
  ethical line.

---

## Important: use it responsibly

Hacker's Room exists **for learning only.** The skills it illustrates are real, and using them
against networks, websites, or devices you don't own is **illegal**. The purpose here is the
opposite of intrusion: to help people recognize these attacks and shut them down on their own
systems.

---

## How to try it

You need Python installed. Then:

```bash
cd Server
py -m pip install -r requirements.txt   # one-time setup
py server.py                            # starts it
```

Open **http://127.0.0.1:8765/** in your browser and pick a lab.

---

*For a deep technical breakdown of the code, see [DETAILS.md](DETAILS.md).*
