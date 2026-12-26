from __future__ import annotations

"""Musiklisten fuer godisAutoPromo: TikTok (Commercial Music Library ueber Zernio) und YouTube (Incompetech, CC BY 4.0).

Die YouTube Audio-Mediathek hat keine Schnittstelle; Incompetech (Kevin MacLeod) stellt seinen Katalog offen bereit und
erlaubt die Nutzung mit Namensnennung, die das Plugin selbst in die Videobeschreibung schreibt. Die Musik selbst kommt als kurzer
Ausschnitt aus dem Internet Archive (gleiche Titel, gleiche Lizenz), weil incompetech.com oft sehr langsam antwortet.
"""

import hashlib
import json
import os
import re
import secrets
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

COUNTRIES = ("DE", "US", "GB", "FR", "IT", "ES", "NL", "SE", "BR", "CA", "AU", "JP")
INC = "https://incompetech.com/music/royalty-free/"
ARCHIVE_ITEM = "KevinMacLeod_2019-04_Discography"  # CC BY 4.0
ARCHIVE = f"https://archive.org/download/{ARCHIVE_ITEM}/"
AGENT = {"User-Agent": "Mozilla/5.0 (godisalotachat)"}
CLIP_SECONDS = 33
INC_GENRES = {"2": "African", "3": "Blues", "4": "Classical", "5": "Contemporary", "6": "Disco", "7": "Electronica", "8": "Funk", "9": "Holiday", "10": "Horror",
              "11": "Jazz", "12": "Latin", "13": "Modern", "14": "Musical", "15": "Polka", "16": "Pop", "18": "Reggae", "19": "Rock", "20": "Silent Film",
              "21": "Ska", "22": "Soundtrack", "23": "Stings", "25": "World", "26": "Urban"}
# Reihenfolge = Reihenfolge im Filter. Muster wird gegen Genre und Titel geprueft.
GROUPS = [("electronic", r"electronic|edm|techno|trance|house|dubstep|drum ?(and|n|&) ?bass|synth|electro|\bebm\b|industrial|darkwave|8.?bit"),
          ("hiphop", r"hip.?hop|\brap\b|trap|urban|boom.?bap"), ("rock", r"rock|metal|punk|grunge"), ("pop", r"\bpop\b|indie"),
          ("chill", r"chill|lo.?fi|easy.listening|new.age|ambient|contemporary"), ("funk", r"funk|disco|soul|r&b|blues|reggae|\bska\b|dub\b"),
          ("jazz", r"jazz|swing|bossa"), ("film", r"soundtrack|classical|film|horror|musical|epic|orchestra"),
          ("world", r"latin|world|folk|country|african|polka|chinese|devotional"), ("holiday", r"holiday|christmas|xmas")]


def _clean(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[<>\x00-\x1f]", " ", str(value or ""))).strip()[:limit]


def _groups(*texts: str) -> list[str]:
    text = " ".join(texts).lower().replace("_", " ")
    return [g for g, pattern in GROUPS if re.search(pattern, text)] or ["other"]


def _https(value: Any) -> str:
    return str(value) if str(value or "").startswith("https://") else ""


def tiktok(fetch: Callable[[str], list[dict[str, Any]]]) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for country in COUNTRIES:
        for t in fetch(country):
            clip = t.get("clip") if isinstance(t.get("clip"), dict) else {}
            ident = str(clip.get("id") or t.get("id") or "")
            if not ident.isdigit() or ident in rows:
                continue
            genres = [_clean(str(g).replace("_", " ").title(), 30) for g in t.get("genres") or [] if g not in {"ALL", "OTHERS"}]
            title = _clean(t.get("name"), 100)
            full = _https(t.get("previewUrl"))
            rows[ident] = {"id": ident, "title": title, "artist": _clean(t.get("artist"), 80), "genres": genres[:3], "groups": _groups(*genres, title),
                           "length": int(clip.get("durationSec") or t.get("durationSec") or 0), "url": _https(clip.get("previewUrl")) or full, "url2": full}
    return list(rows.values())


def _seconds(value: Any) -> float:
    try:
        total = 0.0
        for part in str(value or 0).split(":"):
            total = total * 60 + float(part)
        return total
    except ValueError:
        return 0.0


def _json(url: str) -> Any:
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=45) as resp:
        return json.loads(resp.read(30_000_000).decode("utf-8"))


def youtube() -> list[dict[str, Any]]:
    def key(text: Any) -> str:
        return re.sub(r"[^a-z0-9]", "", str(text or "").lower())
    files: dict[str, list[dict[str, Any]]] = {}
    for f in _json(f"https://archive.org/metadata/{ARCHIVE_ITEM}").get("files") or []:
        if str(f.get("name")).lower().endswith(".mp3"):
            for k in {key(f.get("title")), key(f["name"].rsplit("/", 1)[-1][:-4])} - {""}:
                files.setdefault(k, []).append(f)
    rows = {}
    for p in _json(INC + "pieces.json"):
        name, title, length = str(p.get("filename") or ""), _clean(p.get("title"), 100), int(_seconds(p.get("length")))
        if not title or length < CLIP_SECONDS + 2:
            continue
        hit = next((f for k in (key(p.get("title")), key(name.rsplit(".", 1)[0])) for f in files.get(k, []) if abs(_seconds(f.get("length")) - length) <= 3), None)
        if hit is None:
            continue
        ident = "inc" + hashlib.sha256(name.encode()).hexdigest()[:12]
        genre, feel = INC_GENRES.get(str(p.get("genre")), ""), _clean(p.get("feel"), 80)
        rows[ident] = {"id": ident, "title": title, "artist": "Kevin MacLeod", "genres": [x for x in (genre, feel) if x], "groups": _groups(genre, title),
                       "length": length, "url": ARCHIVE + urllib.parse.quote(hit["name"]), "size": int(hit.get("size") or 0),
                       "attribution": f'Music: "{title}" (excerpt) by Kevin MacLeod (incompetech.com)\nLicensed under Creative Commons: By Attribution 4.0\nhttp://creativecommons.org/licenses/by/4.0/'}
    return list(rows.values())


def cached(path: Path, max_age: float, load: Callable[[], list[dict[str, Any]]], keep: set[str]) -> list[dict[str, Any]]:
    """Liste aus der Datei; ist sie alt, neu laden. Klappt das nicht, lieber die alte Liste als keine. Angehakte Titel bleiben erhalten."""
    old: list[dict[str, Any]] = []
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        if old and time.time() - path.stat().st_mtime < max_age:
            return old
    except (OSError, ValueError):
        pass
    try:
        rows = load()
    except Exception:
        if old:
            return old
        raise
    have = {r["id"] for r in rows}
    rows = rows + [r for r in old if r["id"] in keep and r["id"] not in have]
    if rows:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    return rows or old


def clip(row: dict[str, Any], target: Path) -> None:
    """Ausschnitt ab etwa einem Viertel des Titels (Anfaenge sind oft leise); laedt nur diesen Teil der Datei."""
    if not row["url"].startswith(ARCHIVE) or row["size"] < 10_000:
        raise ValueError("Unbekannte Musikquelle")
    rate = row["size"] / row["length"]
    start = int(min(row["length"] * 0.25, row["length"] - CLIP_SECONDS - 1) * rate)
    req = urllib.request.Request(row["url"], headers={**AGENT, "Range": f"bytes={start}-{start + int(rate * (CLIP_SECONDS + 2)) + 20_000}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status != 206:
            raise ValueError("Musikquelle liefert keine Ausschnitte")
        data = resp.read(8_000_000)
    _encode(["-f", "mp3", "-i", "pipe:0"], data, target)


def _encode(source: list[str], data: bytes | None, target: Path) -> None:
    tmp = target.with_name(f"{target.stem}.{secrets.token_hex(4)}.tmp")
    try:
        res = subprocess.run(["nice", "-n", "15", "ffmpeg", "-v", "error", "-nostdin", "-y", *source, "-vn", "-map_metadata", "-1", "-t", str(CLIP_SECONDS),
                              "-af", "loudnorm=I=-16:TP=-1.5,afade=t=in:d=0.3", "-ar", "44100", "-ac", "2", "-b:a", "160k", "-f", "mp3", str(tmp)],
                             input=data, capture_output=True, timeout=60)
        if res.returncode or not tmp.exists() or tmp.stat().st_size < 400_000:
            raise ValueError("Ausschnitt konnte nicht erstellt werden")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def streambeats(path: Path, filename: str, clips: Path) -> dict[str, Any]:
    """Vom Benutzer bei Bandcamp geladener StreamBeats-Titel -> Listeneintrag und Ausschnitt. Lizenz: streambeats.com/licensing (ohne Namensnennung)."""
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags:stream=codec_type", "-of", "json", str(path)], capture_output=True, text=True, timeout=30)
    info = json.loads(res.stdout or "{}") if res.returncode == 0 else {}
    fmt = info.get("format") or {}
    length = _seconds(fmt.get("duration"))
    if not any(x.get("codec_type") == "audio" for x in info.get("streams") or []):
        raise ValueError("Keine gültige Musikdatei")
    if length < CLIP_SECONDS + 2:
        raise ValueError("Titel ist zu kurz (mindestens 35 Sekunden)")
    tags = {str(k).lower(): v for k, v in (fmt.get("tags") or {}).items()}
    title = _clean(tags.get("title"), 100) or _clean(re.sub(r"^\d+[ ._-]+", "", Path(filename).stem.split(" - ")[-1]), 100) or "Ohne Titel"
    artist, album = _clean(tags.get("artist"), 80) or "StreamBeats", _clean(tags.get("album"), 80)
    ident = "sb" + hashlib.sha256(f"{artist}|{title}".lower().encode()).hexdigest()[:12]
    _encode(["-ss", f"{length * 0.25:.2f}", "-i", str(path)], None, clips / f"{ident}.mp3")
    return {"id": ident, "title": title, "artist": artist, "genres": [album] if album else [], "groups": ["streambeats", *_groups(album, title, str(tags.get("genre") or ""))],
            "length": int(length), "url": "", "size": 0, "attribution": ""}
