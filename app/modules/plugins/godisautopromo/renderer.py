"""godisAutoPromo-Renderer: Szenenbeschreibung (JSON) -> MP4 1080x1920.

Aufruf: python renderer.py <szene.json>      rendert nach scene["out"], meldet "P <prozent>" auf stdout
        python renderer.py <szene.json> <s>  schreibt nur das Einzelbild bei Sekunde s nach scene["out"]
Laeuft als eigener Prozess, damit der Chat-Server nicht ausgebremst wird.
"""
from __future__ import annotations

import json
import math
import random
import subprocess
import sys

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
# Bereiche, die TikTok/Shorts mit eigener Bedienung ueberdecken: oben, rechts, unten, links.
SAFE = {"tiktok": (170, 140, 420, 64), "youtube": (170, 140, 420, 64), "instagram": (230, 150, 420, 64), "facebook": (230, 150, 420, 64)}
FONTS = {
    "narrow": "/usr/share/fonts/truetype/liberation/LiberationSansNarrow-Bold.ttf",
    "gothic": "/usr/share/fonts/opentype/urw-base35/URWGothic-Demi.otf",
    "sans": "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
}
PALETTES = {
    "neon": ((95, 215, 255), (134, 92, 255)),
    "feuer": ((255, 190, 60), (255, 70, 60)),
    "gift": ((170, 255, 90), (0, 190, 140)),
    "pink": ((255, 110, 200), (120, 90, 255)),
}


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def back(t: float) -> float:
    t = max(0.0, min(1.0, t)) - 1
    return 1 + 2.4 * t ** 3 + 1.4 * t ** 2


def wrap(draw, text, font, width):
    lines, cur = [], ""
    for word in text.split():
        probe = (cur + " " + word).strip()
        if cur and draw.textlength(probe, font=font) > width:
            lines.append(cur)
            cur = word
        else:
            cur = probe
    return lines + ([cur] if cur else [])


def fit(text, font_path, size, width, max_lines):
    """Groesste Schrift, bei der der Text in Breite und Zeilenzahl passt."""
    draw = ImageDraw.Draw(Image.new("L", (8, 8)))
    while True:
        font = ImageFont.truetype(font_path, size)
        lines = wrap(draw, text, font, width)
        if (len(lines) <= max_lines and all(draw.textlength(x, font=font) <= width for x in lines)) or size <= 28:
            return font, lines
        size -= 4


def text_img(text, font, fill, stroke=0, pad=26):
    d = ImageDraw.Draw(Image.new("L", (8, 8)))
    asc, desc = font.getmetrics()
    w = int(d.textlength(text, font=font)) + 2 * pad
    h = asc + desc + 2 * pad
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).text((pad, pad + 5), text, font=font, fill=(0, 0, 0, 210), stroke_width=stroke + 3, stroke_fill=(0, 0, 0, 210))
    img = shadow.filter(ImageFilter.GaussianBlur(8))
    ImageDraw.Draw(img).text((pad, pad), text, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
    return img


def put(frame, img, x, y, alpha=1.0):
    if alpha <= 0.01:
        return
    mask = img.getchannel("A")
    if alpha < 0.99:
        mask = mask.point(lambda v: int(v * alpha))
    frame.paste(img.convert("RGB"), (int(round(x)), int(round(y))), mask)


class Scene:
    def __init__(self, s):
        self.s = s
        self.dur = float(s["duration"])
        self.rng = random.Random(int(s["seed"]))
        self.tpl = s["template"]
        self.c1, self.c2 = PALETTES[s["palette"]]
        self.top, right, self.bottom, self.left = SAFE[s["platform"]]
        self.tw = W - self.left - right
        src = Image.open(s["image"]).convert("RGB")
        src = ImageEnhance.Contrast(ImageEnhance.Color(src).enhance(1.12)).enhance(1.05)
        self.src = src
        self.fx, self.fy = [max(0.0, min(1.0, float(v))) for v in s.get("focus", [0.5, 0.5])]
        self.zoom_in = self.rng.random() < 0.5
        self.pan = self.rng.choice([-1, 1])
        self.font_path = FONTS[{"kino": "narrow", "rahmen": "gothic", "glitch": "narrow"}[self.tpl]]
        self.shade = self._shade()
        blur = self._cover(src, 1.0, 0, (270, 480)).filter(ImageFilter.GaussianBlur(11))
        self.blur = ImageEnhance.Brightness(blur).enhance(0.5)
        size = {"kino": 136, "rahmen": 92, "glitch": 148}[self.tpl]
        text = s["headline"].upper() if self.tpl != "rahmen" else s["headline"]
        font, lines = fit(text, self.font_path, size, self.tw if self.tpl != "rahmen" else W - 2 * self.left, 4)
        self.line_h = int(font.size * 1.12)
        self.lines = []
        for i, line in enumerate(lines):
            x, words = 0.0, []
            d = ImageDraw.Draw(Image.new("L", (8, 8)))
            for w in line.split():
                words.append((text_img(w, font, (255, 255, 255, 255), 2), x))
                x += d.textlength(w + " ", font=font)
            self.lines.append((words, x - d.textlength(" ", font=font)))
        self.accent_lines = [[(text_img(w, font, self.c1 + (255,), 0), x) for w, (_, x) in zip(line.split(), words)]
                             for line, (words, _) in zip(lines, self.lines)] if self.tpl == "glitch" else []
        self.game = self._pill(s.get("game", ""))
        self.cta = None
        if s.get("cta"):
            f, ls = fit(s["cta"], FONTS["sans"], 46, self.tw, 1)
            self.cta = text_img(" ".join(ls), f, self.c1 + (255,), 1)
        self.credit = None  # Namensnennung der Musik im Bild (TikTok-Entwuerfe uebernehmen keine Beschreibung)
        if s.get("credit"):
            f, ls = fit(s["credit"], FONTS["sans"], 30, self.tw, 2)
            self.credit = [text_img(x, f, (255, 255, 255, 255), 0, 14) for x in ls]
        self.parts = [(self.rng.random(), self.rng.random(), self.rng.uniform(0.03, 0.09), self.rng.choice([6, 8, 12])) for _ in range(18)]
        self.dots = {r: self._dot(r) for r in (6, 8, 12)}
        self.bursts = [0.0] + sorted(self.rng.uniform(2.0, max(2.5, self.dur - 1.0)) for _ in range(max(2, int(self.dur / 3))))
        if self.tpl == "rahmen":
            self.card = self._card()

    def _shade(self):
        strip = Image.new("L", (1, H))
        for y in range(H):
            a = max(0.0, (y / H - 0.42) / 0.58) ** 0.8 * 225 + max(0.0, 1 - y / 420) * 110
            strip.putpixel((0, y), int(min(235, a)))
        return strip.resize((W, H))

    def _dot(self, r):
        im = Image.new("RGBA", (r * 6, r * 6), self.c1 + (0,))
        ImageDraw.Draw(im).ellipse((r * 2, r * 2, r * 4, r * 4), fill=self.c1 + (230,))
        return im.filter(ImageFilter.GaussianBlur(r / 2))

    def _pill(self, text):
        if not text:
            return None
        f, ls = fit(text.upper(), FONTS["sans"], 40, self.tw - 60, 1)
        d = ImageDraw.Draw(Image.new("L", (8, 8)))
        w, h = int(d.textlength(ls[0], font=f)) + 60, f.size + 36
        grad = Image.new("RGB", (2, 1))
        grad.putpixel((0, 0), self.c2)
        grad.putpixel((1, 0), tuple(int(v * 0.8) for v in self.c1))
        im = grad.resize((w, h), Image.BILINEAR).convert("RGBA")
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=255)
        im.putalpha(mask)
        ImageDraw.Draw(im).text((30, h / 2), ls[0], font=f, fill=(255, 255, 255, 255), anchor="lm", stroke_width=1, stroke_fill=(0, 0, 0, 160))
        return im

    def _card(self):
        w = W - 2 * 40
        h = min(900, int(w * self.src.height / self.src.width))
        self.card_size = (w, h)
        glow = Image.new("RGBA", (w + 120, h + 120), self.c2 + (0,))
        ImageDraw.Draw(glow).rounded_rectangle((50, 50, w + 70, h + 70), 34, fill=self.c2 + (220,))
        glow = glow.filter(ImageFilter.GaussianBlur(22))
        ImageDraw.Draw(glow).rounded_rectangle((54, 54, w + 66, h + 66), 30, fill=self.c1 + (255,))
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), 26, fill=255)
        self.card_mask = m
        return glow

    def _cover(self, img, zoom, shift, size):
        """Ausschnitt im Zielformat um den Fokuspunkt, mit Zoom und Schwenk."""
        tw, th = size
        sw, sh = img.size
        k = min(sw / tw, sh / th) / zoom
        bw, bh = tw * k, th * k
        x = max(0.0, min(sw - bw, sw * self.fx - bw / 2 + shift * bw))
        y = max(0.0, min(sh - bh, sh * self.fy - bh / 2))
        return img.resize(size, Image.BICUBIC, box=(x, y, x + bw, y + bh))

    def burst(self, t):
        return max((1 - (t - b) / 0.35 for b in self.bursts if 0 <= t - b < 0.35), default=0.0)

    def frame(self, t):
        p = t / self.dur
        z = 1.04 + 0.16 * (p if self.zoom_in else 1 - p)
        shift = 0.10 * self.pan * (p - 0.5)
        if self.tpl == "rahmen":
            f = self.blur.resize((W, H), Image.BILINEAR, box=(12 * p, 10, 256 + 12 * p, 466))
            w, h = self.card_size
            e = back(t / 0.7)
            bob = math.sin(t * 1.3) * 8
            cy = 960 - h // 2 + (1 - e) * 500 + bob
            put(f, self.card, 40 - 60, cy - 60, ease(t / 0.4))
            f.paste(self._cover(self.src, z, shift, (w, h)), (40, int(round(cy))), self.card_mask)
            y0 = int(960 - h / 2 - 70 - len(self.lines) * self.line_h)
        else:
            f = self._cover(self.src, z, shift, (W, H))
            b = self.burst(t) if self.tpl == "glitch" else 0.0
            if b > 0:
                f = self._glitch(f, b, int(t * FPS))
            f.paste((6, 6, 14), (0, 0), self.shade)
            y0 = H - self.bottom - len(self.lines) * self.line_h - (70 if self.cta else 0) - (24 + 38 * len(self.credit) if self.credit else 0)
        for px, py, sp, r in self.parts:
            y = ((py - sp * t) % 1.0) * H
            put(f, self.dots[r], px * W + math.sin(t + px * 9) * 20, y, 0.35 + 0.3 * math.sin(t * 2 + py * 20))
        self._headline(f, t, y0)
        if self.game:
            e = back((t - 0.15) / 0.5)
            gy = (960 + self.card_size[1] / 2 + 60) if self.tpl == "rahmen" else (y0 - self.game.height - 14)
            gx = (W - self.game.width) / 2 if self.tpl == "rahmen" else self.left
            put(f, self.game, gx - (1 - e) * 300, gy, ease((t - 0.15) / 0.3))
        if self.cta:
            a = ease((t - min(3.0, self.dur * 0.3)) / 0.5) * (0.82 + 0.18 * math.sin(t * 4))
            if self.tpl == "rahmen":
                put(f, self.cta, (W - self.cta.width) / 2, 960 + self.card_size[1] / 2 + 150, a)
            else:
                put(f, self.cta, self.left - 26, H - self.bottom - 62, a)
        for i, img in enumerate(self.credit or []):
            if self.tpl == "rahmen":
                put(f, img, (W - img.width) / 2, 960 + self.card_size[1] / 2 + 150 + i * 38, 0.85)
            else:
                put(f, img, self.left - 14, H - self.bottom - 38 * len(self.credit) - 14 + i * 38, 0.85)
        fade = min(1.0, t / 0.25, (self.dur - t) / 0.4)
        return f if fade >= 1 else ImageEnhance.Brightness(f).enhance(max(0.0, fade))

    def _glitch(self, f, b, n):
        r, g, bl = f.split()
        off = int(26 * b)
        f = Image.merge("RGB", (r.transform(r.size, Image.AFFINE, (1, 0, off, 0, 1, 0)), g,
                                bl.transform(bl.size, Image.AFFINE, (1, 0, -off, 0, 1, 0))))
        rng = random.Random(n * 7919 + int(self.s["seed"]))
        for _ in range(int(9 * b) + 1):
            y, h = rng.randrange(0, H - 140), rng.randrange(14, 120)
            f.paste(f.crop((0, y, W, y + h)), (rng.randint(-70, 70), y))
        return f

    def _headline(self, f, t, y0):
        n = 0
        b = self.burst(t) if self.tpl == "glitch" else 0.0
        for i, (words, width) in enumerate(self.lines):
            x0 = (W - width) / 2 if self.tpl == "rahmen" else self.left
            y = y0 + i * self.line_h
            for j, (img, x) in enumerate(words):
                s = t - 0.45 - n * (0.16 if self.tpl != "glitch" else 0.11)
                n += 1
                if s <= 0:
                    continue
                px, py = x0 + x - 26, y - 26
                if self.tpl == "glitch":
                    k = 1 + 0.5 * (1 - ease(s / 0.16))
                    if b > 0:
                        put(f, self.accent_lines[i][j][0], px + 12 * b, py + 5 * b, 0.9)
                    if k > 1.01:
                        big = img.resize((int(img.width * k), int(img.height * k)), Image.BILINEAR)
                        put(f, big, px - (big.width - img.width) / 2, py - (big.height - img.height) / 2, ease(s / 0.1))
                    else:
                        put(f, img, px, py)
                else:
                    put(f, img, px, py + (1 - back(s / 0.45)) * 90, ease(s / 0.25))


def render(s):
    sc = Scene(s)
    dur = sc.dur
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0"]
    m = s.get("music")
    if m:
        vol = max(0.0, min(1.0, float(m["volume"])))
        cmd += ["-stream_loop", "-1", "-ss", f"{float(m['start']):.2f}", "-i", m["path"], "-map", "0:v", "-map", "1:a:0",
                "-af", f"volume={vol:.2f},afade=t=in:d=0.3,afade=t=out:st={max(0.0, dur - 1.2):.2f}:d=1.2"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a"]
    cmd += ["-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-threads", "4", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
            "-map_metadata", "-1", "-f", "mp4", s["out"]]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total = int(round(dur * FPS))
    try:
        for i in range(total):
            proc.stdin.write(sc.frame(i / FPS).tobytes())
            if i % 15 == 0:
                print("P", int(i * 100 / total), flush=True)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    if proc.wait() != 0:
        sys.exit("ffmpeg fehlgeschlagen")


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as fh:
        scene = json.load(fh)
    if len(sys.argv) > 2:
        Scene(scene).frame(float(sys.argv[2])).save(scene["out"])
    else:
        render(scene)
