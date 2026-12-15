# THIS IS A HACKING SIM PURELY FOR EDUCATION PURPOSE ONLY 

In this simulator you can simulate real world attacks like Brute-Force, Evil twin, WPS Pin cracking, KRACK, Packet sniffing

- Brute-Force & Dictionary Attacks: Attackers capture a WPA2 authentication handshake (often by briefly disconnecting a device so it automatically reconnects) and use software to test millions of common passwords or word combinations offline until a match is found.

- Evil Twin & Rogue Access Points: An attacker sets up a fake Wi-Fi hotspot using the exact same network name (SSID) as a legitimate one. When nearby devices connect to the stronger fake signal, the attacker can intercept traffic or show a fake router login page asking for the Wi-Fi password.

- WPS PIN Cracking: Wi-Fi Protected Setup (WPS) uses an 8-digit PIN to connect devices easily. Because of a design flaw in how older routers validate that PIN, attackers can guess it in a relatively small number of attempts and retrieve the main Wi-Fi password.

- Exploiting Default Credentials & Unpatched Firmware: Many users never change the router's default administrator username and password. Attackers scan for known router models, log into the admin panel using factory defaults, or exploit unpatched software bugs to take control of the network.

- KRACK (Key Reinstallation Attacks): This method targets a flaw in the WPA2 protocol itself rather than the password, tricking a device into reinstalling an already-used encryption key so the attacker can decrypt and read network traffic.

- Packet Sniffing on Open Networks: On public or unencrypted Wi-Fi, attackers don't need to break in at all—they simply use monitoring tools to capture unencrypted data packets floating through the air.



## How to Defend Against Each Method

Dictionary / Brute-Force - Use WPA3 (which blocks offline password guessing) and a strong, 15+ character passphrase.

Evil Twin Hotspots - Disable auto-connect on public networks and look out for unexpected "router update" pop-ups asking for your Wi-Fi password.

WPS PIN Cracking - Turn off WPS completely inside your router's admin settings.

Default Credentials / Bugs - Change the router's admin password immediately and enable automatic firmware updates.

Open Network Sniffing - Use a trusted VPN whenever connecting to public Wi-Fi in cafes, airports, or hotels.


## How to start local server

### To start server enter

```bash
cd Server
py -m pip install -r requirements.txt
py server.py
```

### To push changes

```bash
cd "/c/!RiShI/Hackers room"

git add -A                      
git commit -m "describe change" 
git push                        
```

### To pull and push changes to the other side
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