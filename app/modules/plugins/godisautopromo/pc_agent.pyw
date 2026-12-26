"""godisAutoPromo PC-Helfer (Windows, nur Python-Standardbibliothek).

Holt NUR auf Anforderung aus deinem Dashboard das Hochkant-Bild ab, das Meld gerade gespeichert hat, und schickt es an deinen Server.
- Es wird nur eine Bilddatei im Format 9:16 genommen, die nach der Anforderung neu entstanden ist. Andere Dateien werden nie gesendet.
- Keine Bildschirmaufnahme, kein Zugriff aufs Spiel.
- Damit die Texte zum Spiel passen, meldet er die Namen laufender Spiele (Steam, Epic, Ubisoft ...) und den Programmnamen im Vordergrund.
  Fenstertitel, Dateipfade und andere Programme werden nicht gesendet.
- Verbindung nur ausgehend per HTTPS. Fehler stehen in helper.log neben dieser Datei.
- Autostart entfernen: Verknuepfung "godisAutoPromo-Helfer" im Ordner shell:startup loeschen.
"""
import ctypes
import glob
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request

SERVER = "@@SERVER@@"
KEY = "@@KEY@@"
VERSION = "4"
FOUND = []  # Ordner, in dem Meld zuletzt gespeichert hat


def size_of(path):
    """Breite und Hoehe aus PNG/JPEG, sonst None (auch bei halb geschriebenen Dateien)."""
    with open(path, "rb") as fh:
        data = fh.read(64 * 1024 * 1024)
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24]) + (data,) if b"IEND" in data[-16:] else None
    if data[:2] == b"\xff\xd8" and b"\xff\xd9" in data[-64:]:
        i = 2
        while i + 9 < len(data) and data[i] == 0xFF:
            if 0xC0 <= data[i + 1] <= 0xCF and data[i + 1] not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h, data
            i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    return None


def folders(own):
    if own:
        return [os.path.expandvars(own.strip().strip('"'))]
    out = list(FOUND)
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            for name in ("My Pictures", "My Video", "Personal", "Desktop"):  # beruecksichtigt OneDrive und verschobene Ordner
                try:
                    out.append(os.path.expandvars(winreg.QueryValueEx(key, name)[0]))
                except OSError:
                    pass
    home = os.path.expanduser("~")
    return out + [os.path.join(home, n) for n in ("Pictures", "Videos", "Documents", "Meld", "Meld Studio")]


def fresh(roots, since):
    """Bilddateien, die seit der Anforderung entstanden sind (hoechstens 4 Ebenen tief)."""
    seen, todo, left = set(), [(r, 0) for r in roots], 8000
    while todo and left > 0:
        path, depth = todo.pop(0)
        if os.path.normcase(path) in seen:
            continue
        seen.add(os.path.normcase(path))
        left -= 1
        try:
            entries = list(os.scandir(path))
        except OSError:
            continue
        for e in entries:
            try:
                if e.is_dir(follow_symlinks=False):
                    if depth < 4 and not e.name.startswith((".", "$", "node_modules")):
                        todo.append((e.path, depth + 1))
                elif e.name.lower().endswith((".png", ".jpg", ".jpeg")) and e.stat().st_mtime >= since:
                    yield e.path
            except OSError:
                pass


NO_GAME = {"228980", "431960", "629520", "250820", "1905180", "365670"}  # Steam-Programme: Redist, Wallpaper Engine, Soundpad, SteamVR, OBS, Blender
SHOPS = re.compile(r"[\\/](?:Ubisoft Game Launcher[\\/]games|XboxGames|GOG Galaxy[\\/]Games|GOG Games|EA Games|Riot Games|Epic Games)[\\/]([^\\/]+)[\\/]", re.I)
KNOWN = {}  # Programmpfad -> (Kennung, Name) oder None


def game_of(path):
    """Zu welchem installierten Spiel gehoert dieses Programm? Nutzt die Listen von Steam und Epic."""
    m = re.match(r"(.*[\\/]steamapps)[\\/]common[\\/]([^\\/]+)[\\/]", path, re.I)
    if m:
        for acf in glob.glob(os.path.join(glob.escape(m.group(1)), "appmanifest_*.acf")):
            try:
                with open(acf, encoding="utf-8", errors="replace") as fh:
                    info = {k.lower(): v for k, v in re.findall(r'"(appid|name|installdir)"\s+"([^"]*)"', fh.read(), re.I)}
            except OSError:
                continue
            if info.get("installdir", "").lower() == m.group(2).lower():
                return None if info.get("appid") in NO_GAME else ("steam:" + info.get("appid", ""), info.get("name") or m.group(2))
        return "steam:", m.group(2)
    for item in glob.glob(os.path.join(os.environ.get("ProgramData", ""), "Epic", "EpicGamesLauncher", "Data", "Manifests", "*.item")):
        try:
            with open(item, encoding="utf-8") as fh:
                info = json.load(fh)
        except (OSError, ValueError):
            continue
        root = str(info.get("InstallLocation") or "").replace("\\", "/").rstrip("/").lower()
        if root and path.replace("\\", "/").lower().startswith(root + "/") and not str(info.get("AppName")).startswith("UE_"):
            return "epic:" + str(info.get("AppName")), str(info.get("DisplayName") or "")
    m = SHOPS.search(path)
    if m and m.group(1).lower() not in ("launcher", "riot client", "gamesave", "directxredist", "epic online services"):
        return "pc:" + m.group(1), m.group(1)
    return None


def programs():
    """[(Pfad, im Vordergrund)] aller laufenden Programme; liest nur Pfade, wie der Task-Manager."""
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                    ("parent", w.DWORD), ("prio", w.LONG), ("flags", w.DWORD), ("exe", w.WCHAR * 260)]
    k, u = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = w.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.CloseHandle.argtypes = [w.HANDLE]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
    k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    u.GetForegroundWindow.restype = w.HWND
    u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    front = w.DWORD(0)
    u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(front))
    snap, e, out = k.CreateToolhelp32Snapshot(2, 0), Entry(), []
    e.size = ctypes.sizeof(Entry)
    try:
        more = k.Process32FirstW(snap, ctypes.byref(e))
        while more:
            path, h = e.exe, k.OpenProcess(0x1000, False, e.pid) if e.pid else None  # 0x1000 = nur Name und Pfad
            if h:
                buf, n = ctypes.create_unicode_buffer(2048), w.DWORD(2048)
                if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                    path = buf.value
                k.CloseHandle(h)
            out.append((path, bool(e.pid) and e.pid == front.value))
            more = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return out


def steam_running():
    """Spiel, das Steam selbst gerade als laufend meldet (Kennung, Name)."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            app = str(winreg.QueryValueEx(key, "RunningAppID")[0])
        if app == "0" or app in NO_GAME:
            return None
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Valve\\Steam\\Apps\\" + app) as key:
            return "steam:" + app, str(winreg.QueryValueEx(key, "Name")[0])
    except OSError:
        return None


def running():
    """Laufende Spiele (Vordergrund zuerst) und der Name des Programms im Vordergrund."""
    app, games = "", {}
    for path, front in programs():
        if front:
            app = re.split(r"[\\/]", path)[-1].rsplit(".", 1)[0]
        if path not in KNOWN:
            KNOWN[path] = game_of(path)
        if KNOWN[path]:
            ident, name = KNOWN[path]
            games[ident + name] = {"id": ident, "name": name, "front": front or games.get(ident + name, {}).get("front", False)}
    extra = steam_running()
    if extra and extra[0] not in [g["id"] for g in games.values()]:
        games[extra[0]] = {"id": extra[0], "name": extra[1], "front": False}
    return {"app": app, "games": sorted(games.values(), key=lambda g: not g["front"])[:5]}


def send(path, data, ctype, headers=None, timeout=45):
    req = urllib.request.Request(SERVER + path, data=data, method="POST", headers={
        "Content-Type": ctype, "X-AutoPromo-Key": KEY, "User-Agent": "autopromo-helper/" + VERSION, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def poll(message=""):
    try:
        pc = running()
    except Exception as exc:  # die Bilder muessen auch ohne Spielerkennung funktionieren
        pc = {}
        if "pc" not in KNOWN:
            KNOWN["pc"] = None
            log("Spielerkennung: " + str(exc))
    return send("/api/godisautopromo/agent", json.dumps({"version": VERSION, "message": message, "pc": pc}).encode(), "application/json")


def handle(task):
    """Wartet auf das neue Hochkant-Bild von Meld und laedt es hoch. Rueckgabe: Fehlertext oder ''."""
    since, own, other = time.time() - 1, str(task.get("dir") or ""), ""
    if own and not os.path.isdir(folders(own)[0]):
        return "Den eingetragenen Meld-Ordner gibt es auf diesem PC nicht"
    end = time.time() + float(task.get("wait", 25))
    while time.time() < end:
        for path in fresh(folders(own), since):
            try:
                info = size_of(path)
            except OSError:
                info = None
            if not info:
                continue
            if abs(info[0] / info[1] - 9 / 16) > 0.02:
                other = "Meld hat nur ein Querformat-Bild gespeichert. Ist die Hochkant-Leinwand in Meld an?"
                continue
            FOUND[:] = [os.path.dirname(path)]
            log("Bild gefunden in " + FOUND[0])
            res = send("/api/godisautopromo/agent/image", info[2], "application/octet-stream", {"X-AutoPromo-Task": task["id"]}, 120)
            return "" if res.get("ok") else str(res.get("error"))
        time.sleep(0.5)
    return other or "Kein neues Hochkant-Bild von Meld gefunden. Bitte den Bilderordner von Meld eintragen."


def log(text):
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "helper.log")
        if os.path.exists(path) and os.path.getsize(path) > 200000:
            os.remove(path)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(text)[:400] + "\n")
    except OSError:
        pass


def box(text, flags=0x40):
    return ctypes.windll.user32.MessageBoxW(None, text, "godisAutoPromo", flags | 0x10000)


def autostart():
    """Verknuepfung im Autostart-Ordner, nur nach Zustimmung."""
    script = ("$s=New-Object -ComObject WScript.Shell;$l=$s.CreateShortcut([Environment]::GetFolderPath('Startup')+'\\godisAutoPromo-Helfer.lnk');"
              "$l.TargetPath=$env:AP_PY;$l.Arguments='\"'+$env:AP_FILE+'\"';$l.Save()")
    res = subprocess.run(["powershell", "-NoProfile", "-Command", script], creationflags=0x08000000, capture_output=True, timeout=60,
                         env={**os.environ, "AP_PY": sys.executable, "AP_FILE": os.path.abspath(__file__)})
    if res.returncode:
        raise RuntimeError("Autostart konnte nicht eingerichtet werden")


def main():
    setup = "--setup" in sys.argv
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = k.OpenProcess.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    for _ in range(30):  # ein alter Helfer beendet sich nach neuem Download selbst
        mutex = k.CreateMutexW(None, False, "godisAutoPromoHelper")
        if ctypes.get_last_error() != 183:
            break
        k.CloseHandle(mutex)
        time.sleep(1)
    else:
        if setup:
            box("Der alte Helfer läuft noch. Bitte den PC neu starten und die Datei noch einmal doppelklicken.", 0x30)
        return
    log("gestartet, Version " + VERSION)
    message, told, warned, last, t0 = "", not setup, not setup, "", time.time()
    while True:
        try:
            res = poll(message)
            message = last = ""
            if not told:
                told = warned = True
                log("verbunden")
                if box("Verbunden. Der Helfer läuft jetzt im Hintergrund.\n\nSoll er künftig automatisch mit Windows starten?\n(Nötig, damit die Automatik beim Streamstart ein Bild bekommt.)", 0x24) == 6:
                    try:
                        autostart()
                    except Exception as exc:
                        log(exc)
                        box("Autostart konnte nicht eingerichtet werden. Der Helfer läuft trotzdem bis zum Neustart.", 0x30)
            if res.get("task"):
                try:
                    message = handle(res["task"])
                except Exception as exc:
                    message = str(exc)[:200] or type(exc).__name__
                log(message or "Bild gesendet")
        except Exception as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 403:
                log("Schluessel ungueltig, beendet")
                k.CloseHandle(mutex)  # ein neuer Helfer darf sofort starten
                if setup or time.time() - t0 < 60:
                    box("Dieser Helfer ist veraltet. Bitte den neuesten aus dem Dashboard benutzen.", 0x30)
                return
            if str(exc) != last:
                last = str(exc)
                log("Verbindung: " + last)
            if not warned and time.time() - t0 > 15:
                warned = True
                box("Der Server ist gerade nicht erreichbar:\n" + str(exc)[:200] + "\n\nDer Helfer versucht es weiter.", 0x30)
            time.sleep(10)


if __name__ == "__main__" and sys.platform == "win32":
    main()
