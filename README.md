# godisalotachat

One dashboard for your stream chat: Twitch, YouTube, TikTok and Kick, with overlays for OBS and Meld, Spotify song requests, alerts, commands, moderation and chat games. It runs on your own server, and you use it in the browser.

[Deutsche Anleitung](#deutsch)

![Plugins page](docs/plugins.png)

## Features

- **Chat:** read and write on Twitch, YouTube, TikTok and Kick in one place, and pass messages between platforms
- **Overlays:** chat, alerts and your own pages for OBS and Meld, built in a visual editor
- **Music:** Spotify song requests and a "now playing" overlay
- **Chat games:** Bombalot, Leek Run and Leekmates with a shared points system
- **Tools:** commands, moderation, Twitch channel points and clips, sounds, AI replies through OpenAI
- **Languages:** English and German

Everything starts switched off. You enable only what you need.

## Install

You need Ubuntu 22.04 or Debian 12 (or newer) with systemd and sudo. Ubuntu on Windows (WSL) works too, see [below](#ubuntu-on-windows-wsl).

**1. Download**

```bash
sudo apt update && sudo apt install -y git
cd ~ && git clone https://github.com/godis3mpty666/godisalotachatserver.git godisalotachat
```

**2. Install and start.** Choose the line that fits and replace `anna` with your own name:

```bash
# only on this computer (best for trying it out)
sudo bash ~/godisalotachat/install.sh --address localhost --user anna

# on a server with your own domain, HTTPS is set up automatically
sudo bash ~/godisalotachat/install.sh --address chat.example.com --user anna

# in your home network, with the IP address of this computer
sudo bash ~/godisalotachat/install.sh --address 192.168.1.50 --user anna
```

Without options, `sudo bash ~/godisalotachat/install.sh` asks for both.

**3. Sign in.** At the end the installer shows the address, a one-time password and a link. For `localhost`, open `http://localhost:8795/`.

| Address you enter | Result |
|---|---|
| `chat.example.com` or `https://example.com/chat` | HTTPS through nginx with a free Let's Encrypt certificate. The domain must already point to the server, and ports 80 and 443 must be open. |
| `192.168.1.50` | HTTP in your home network, port 8795 |
| `localhost` | Only on this computer, port 8795 |

Always open the dashboard with exactly the address you entered. Any other address is rejected when you sign in.

**Use a domain if you can.** Twitch, YouTube, Kick and Spotify normally accept only HTTPS or localhost addresses as redirect URLs, so signing in to them usually fails with a plain IP address.

All options: `sudo bash ~/godisalotachat/install.sh --help`.

## First sign-in

The installer shows a one-time password and a link. **Only one of them can be used, once, within 24 hours.** You then choose your own password. If you were interrupted before that:

```bash
sudo godisalotachat first-login NAME
```

This works only while no account exists. If you forget your password later, use `sudo godisalotachat setup-link NAME`.

## Ubuntu on Windows (WSL)

1. Use `--address localhost`, then open `http://localhost:8795/` in your Windows browser.
2. Keep the Ubuntu window open, otherwise WSL may shut down together with the server.
3. If the installer says that systemd is required, put these two lines into `/etc/wsl.conf`, run `wsl --shutdown` in PowerShell and open Ubuntu again:

```ini
[boot]
systemd=true
```

## If the page does not open

```bash
systemctl is-active godisalotachat
grep ORIGIN /opt/godisalotachat/deploy/godisalotachat.env
sudo journalctl -u godisalotachat -n 50 --no-pager
```

The first line must say `active`. The second shows the address you have to open. If it is wrong, run the installer again with the right `--address`; your data is kept. On WSL, `wsl --shutdown` followed by reopening Ubuntu also helps.

## Connect your platforms

No API keys are included. Create your own app at Twitch, YouTube, Kick or Spotify and enter its data under *Platforms*. The *Tutorials* page shows how. TikTok sign-in uses a browser on the server, which the installer sets up on 64-bit PCs and on Debian.

## Everyday commands

```bash
sudo systemctl restart godisalotachat        # restart
sudo journalctl -u godisalotachat -f         # live log
sudo godisalotachat --help                   # accounts, devices, overlay keys
cd ~/godisalotachat && git pull && sudo bash install.sh   # update, keeps data and address
sudo bash ~/godisalotachat/install.sh --uninstall         # remove, keeps /opt/godisalotachat/data
```

## Your data

Everything private is in `/opt/godisalotachat/data`: tokens, cookies, accounts and settings. Back it up, and never share it or commit it. Anyone who has an overlay link can view and change your overlay pages, so treat those links like passwords.

---

## Deutsch

Du brauchst Ubuntu 22.04 oder Debian 12 (oder neuer) mit systemd und sudo. Ubuntu unter Windows (WSL) geht auch.

**1. Herunterladen**

```bash
sudo apt update && sudo apt install -y git
cd ~ && git clone https://github.com/godis3mpty666/godisalotachatserver.git godisalotachat
```

**2. Installieren und starten.** Nimm die passende Zeile und ersetze `anna` durch deinen Namen:

```bash
# nur auf diesem Rechner (am besten zum Ausprobieren)
sudo bash ~/godisalotachat/install.sh --address localhost --user anna

# auf einem Server mit eigener Domain, HTTPS wird automatisch eingerichtet
sudo bash ~/godisalotachat/install.sh --address chat.example.com --user anna

# im Heimnetz, mit der IP-Adresse dieses Rechners
sudo bash ~/godisalotachat/install.sh --address 192.168.1.50 --user anna
```

Ohne Angaben fragt `sudo bash ~/godisalotachat/install.sh` nach beidem.

**3. Anmelden.** Am Ende zeigt das Setup die Adresse, ein Einmal-Passwort und einen Link. Bei `localhost` öffnest du `http://localhost:8795/`.

| Deine Eingabe | Ergebnis |
|---|---|
| `chat.example.com` oder `https://example.com/chat` | HTTPS über nginx mit kostenlosem Zertifikat von Let's Encrypt. Die Domain muss schon auf den Server zeigen, Port 80 und 443 müssen offen sein. |
| `192.168.1.50` | HTTP im Heimnetz, Port 8795 |
| `localhost` | nur auf diesem Rechner, Port 8795 |

Öffne das Dashboard immer genau unter der eingegebenen Adresse, sonst wird die Anmeldung abgelehnt.

**Nimm möglichst eine Domain.** Twitch, YouTube, Kick und Spotify erlauben als Rücksprungadresse normalerweise nur HTTPS oder localhost. Mit einer einfachen IP klappt die Verbindung dorthin meist nicht.

**Erste Anmeldung:** Vom Einmal-Passwort und dem Link lässt sich nur eins benutzen, ein einziges Mal und höchstens 24 Stunden lang. Danach legst du dein eigenes Passwort fest. Abgebrochen? `sudo godisalotachat first-login NAME` (nur, solange es kein Konto gibt). Passwort vergessen? `sudo godisalotachat setup-link NAME`.

**Ubuntu unter Windows (WSL):** Nimm `--address localhost` und öffne `http://localhost:8795/` im Windows-Browser. Lass das Ubuntu-Fenster offen. Meldet das Setup, dass systemd fehlt, trage `[boot]` und darunter `systemd=true` in `/etc/wsl.conf` ein, führe `wsl --shutdown` in der PowerShell aus und öffne Ubuntu neu.

**Seite öffnet nicht?** `systemctl is-active godisalotachat` muss `active` zeigen. `grep ORIGIN /opt/godisalotachat/deploy/godisalotachat.env` zeigt die Adresse, die du öffnen musst. Ist sie falsch, starte das Setup noch einmal mit der richtigen `--address`. Deine Daten bleiben erhalten.

**Plattformen:** Zugangsdaten sind keine enthalten. Lege bei Twitch, YouTube, Kick oder Spotify eine eigene App an und trage sie unter *Plattformen* ein. Die Seite *Tutorials* zeigt, wie es geht.

**Update:** `cd ~/godisalotachat && git pull && sudo bash install.sh`. Daten und Adresse bleiben erhalten.

**Deine Daten** liegen in `/opt/godisalotachat/data`. Sichere den Ordner und gib ihn nie weiter. Wer einen Overlay-Link kennt, kann deine Overlay-Seiten sehen und ändern. Behandle diese Links wie Passwörter.

---

## Credits

godisalotachat is made by **godis3mpty** ([Twitch](https://twitch.tv/godis3mpty)). Contributor: **Claude** ([Anthropic](https://claude.com/claude-code)). Open source under the [MIT License](LICENSE): you may use and change it, but the copyright notice naming godis3mpty must stay in every copy. Fonts, names and logos of others are listed in [THIRD_PARTY.md](THIRD_PARTY.md). Changes: [CHANGELOG.md](CHANGELOG.md). Security: [SECURITY.md](SECURITY.md).
