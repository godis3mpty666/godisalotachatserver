"""Seiten des Login-Gateways (Anmelden, Konto einrichten, Hilfe, Konto) in Deutsch und Englisch."""
from __future__ import annotations

import html

LANGS = ("de", "en")

T = {
    "de": {
        "login_title": "Anmelden", "login_sub": "Bitte anmelden",
        "username": "Benutzername", "password": "Passwort", "login_btn": "Anmelden",
        "setup_link": "Konto einrichten oder Passwort vergessen?",
        "setup_title": "Konto einrichten",
        "setup_sub": "Lege dein Passwort fest. Dein Browser kann es danach speichern; du bleibst dauerhaft angemeldet.",
        "new_pw": "Neues Passwort (mind. 10 Zeichen)", "new_pw2": "Passwort wiederholen",
        "setup_btn": "Passwort speichern und anmelden",
        "help_title": "Konto einrichten / Passwort vergessen",
        "help_intro": "Aus Sicherheitsgruenden kann man hier nicht einfach ein Konto anlegen – sonst koennte das jeder im Internet und haette Zugriff auf deine Plattform-Verbindungen. Es gibt zwei sichere Wege:",
        "help_pc_h": "Am Gaming-PC (am einfachsten)",
        "help_pc": "Dein Gaming-PC ist fest mit deinem Konto verknuepft und meldet das Dashboard automatisch an (z. B. ueber den 3asyslid3r). Dort oben rechts auf \"Konto\" klicken und ein neues Passwort festlegen – ohne altes Passwort.",
        "help_link_h": "Mit einem Einrichtungslink",
        "help_link": "Auf dem Server: sudo godisalotachat setup-link <name>. Der Link gilt 24 Stunden und nur einmal.",
        "back_login": "Zurueck zur Anmeldung",
        "account_title": "Konto", "account_sub": "Angemeldet als",
        "old_pw": "Aktuelles Passwort", "change_btn": "Passwort speichern",
        "device_note": "Du bist ueber ein gekoppeltes Geraet angemeldet – das alte Passwort wird nicht benoetigt.",
        "saved": "Gespeichert. Dein Browser kann das neue Passwort jetzt speichern.",
        "to_dashboard": "Zum Dashboard", "logout": "Abmelden",
        # Fehler
        "err_no_user": "Noch kein Konto vorhanden.",
        "err_foreign": "Anfrage von fremder Seite abgelehnt.",
        "err_locked": "Zu viele Fehlversuche. Bitte 15 Minuten warten.",
        "err_wrong": "Benutzername oder Passwort falsch.",
        "err_mismatch": "Die Passwoerter stimmen nicht ueberein.",
        "err_short": "Das Passwort muss mindestens 10 Zeichen haben.",
        "err_old": "Das aktuelle Passwort ist falsch.",
        "err_link": "Dieser Einrichtungslink ist ungueltig, abgelaufen oder schon benutzt.",
    },
    "en": {
        "login_title": "Sign in", "login_sub": "Please sign in",
        "username": "Username", "password": "Password", "login_btn": "Sign in",
        "setup_link": "Set up account or forgot password?",
        "setup_title": "Set up account",
        "setup_sub": "Choose your password. Your browser can save it; you stay signed in permanently.",
        "new_pw": "New password (at least 10 characters)", "new_pw2": "Repeat password",
        "setup_btn": "Save password and sign in",
        "help_title": "Set up account / forgot password",
        "help_intro": "For security reasons accounts cannot simply be created here – otherwise anyone on the internet could do it and access your platform connections. There are two safe ways:",
        "help_pc_h": "On the gaming PC (easiest)",
        "help_pc": "Your gaming PC is linked to your account and signs the dashboard in automatically (e.g. via the 3asyslid3r). Click \"Account\" at the top right and set a new password – no old password needed.",
        "help_link_h": "With a setup link",
        "help_link": "On the server: sudo godisalotachat setup-link <name>. The link is valid for 24 hours and works once.",
        "back_login": "Back to sign in",
        "account_title": "Account", "account_sub": "Signed in as",
        "old_pw": "Current password", "change_btn": "Save password",
        "device_note": "You are signed in through a linked device – the old password is not required.",
        "saved": "Saved. Your browser can now store the new password.",
        "to_dashboard": "To the dashboard", "logout": "Logout",
        "err_no_user": "No account exists yet.",
        "err_foreign": "Request from a foreign site rejected.",
        "err_locked": "Too many failed attempts. Please wait 15 minutes.",
        "err_wrong": "Wrong username or password.",
        "err_mismatch": "The passwords do not match.",
        "err_short": "The password must have at least 10 characters.",
        "err_old": "The current password is wrong.",
        "err_link": "This setup link is invalid, expired or already used.",
    },
}

CSS = """
:root{--bg:#0f1115;--card:#181b22;--fg:#e8eaf0;--muted:#9aa3b2;--accent:#8b5cf6;--err:#f87171;--ok:#4ade80;--line:#2a2f3a}
@media (prefers-color-scheme: light){:root{--bg:#f4f5f8;--card:#fff;--fg:#151821;--muted:#5b6472;--line:#dfe3ea;--ok:#15803d}}
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;padding:16px}
.card{width:100%;max-width:400px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:28px}
.top{display:flex;justify-content:space-between;align-items:flex-start}
.lang{font-size:13px;color:var(--muted)}.lang a{color:var(--muted);text-decoration:none;padding:2px 4px;border-radius:4px}.lang a.on{color:var(--fg);font-weight:700;background:var(--line)}
h1{margin:12px 0 4px;font-size:20px}h2{font-size:16px;margin:18px 0 4px}p{margin:0 0 14px;color:var(--muted)}
label{display:block;margin:14px 0 6px;font-weight:600}
input{width:100%;padding:10px 12px;border-radius:8px;border:1px solid var(--line);background:transparent;color:inherit;font:inherit}input[readonly]{opacity:.75}
button{margin-top:20px;width:100%;padding:11px;border:0;border-radius:8px;background:var(--accent);color:#fff;font-weight:700;font:inherit;cursor:pointer}
.err{color:var(--err);margin-top:14px;min-height:1.5em}.ok{color:var(--ok);margin-top:14px}
.links{margin-top:16px;font-size:14px;text-align:center}.links a{color:var(--accent)}
code{background:var(--line);padding:1px 5px;border-radius:4px;font-size:13px}
"""


def tr(lang: str, key: str) -> str:
    table = T.get(lang if lang in LANGS else "de", T["de"])
    return table.get(key, key)


def _shell(lang: str, base: str, title: str, inner: str, self_path: str) -> str:
    sep = "&" if "?" in self_path else "?"
    def lang_link(code: str, label: str) -> str:
        cls = ' class="on"' if code == lang else ""
        return f'<a{cls} href="{html.escape(self_path)}{sep}lang={code}" hreflang="{code}">{label}</a>'
    toggle = f'<div class="lang">{lang_link("de", "Deutsch")} | {lang_link("en", "English")}</div>'
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>godisalotachat – {html.escape(title)}</title><link rel="icon" href="{html.escape(base)}/static/img/app.ico"><style>{CSS}</style></head>'
            f'<body><div class="card"><div class="top"><img src="{html.escape(base)}/static/img/app.png" alt="" width="44" height="44" style="border-radius:10px">{toggle}</div>'
            f'{inner}</div></body></html>')


def login_html(lang: str, base: str, next_path: str, error: str, self_path: str) -> str:
    e = html.escape
    inner = (f'<form method="post" action="{e(base)}/_gca/login"><h1>godisalotachat</h1><p>{e(tr(lang, "login_sub"))}</p>'
             f'<input type="hidden" name="next" value="{e(next_path)}">'
             f'<label for="u">{e(tr(lang, "username"))}</label><input id="u" name="username" autocomplete="username" required autofocus>'
             f'<label for="p">{e(tr(lang, "password"))}</label><input id="p" name="password" type="password" autocomplete="current-password" required>'
             f'<button type="submit">{e(tr(lang, "login_btn"))}</button><div class="err" role="alert">{e(tr(lang, error)) if error else ""}</div></form>'
             f'<div class="links"><a href="{e(base)}/_gca/help">{e(tr(lang, "setup_link"))}</a></div>')
    return _shell(lang, base, tr(lang, "login_title"), inner, self_path)


def setup_html(lang: str, base: str, token: str, user: str, error: str, self_path: str) -> str:
    e = html.escape
    inner = (f'<form method="post" action="{e(base)}/_gca/setup?t={e(token)}"><h1>{e(tr(lang, "setup_title"))}</h1><p>{e(tr(lang, "setup_sub"))}</p>'
             f'<label for="u">{e(tr(lang, "username"))}</label><input id="u" name="username" value="{e(user)}" autocomplete="username" readonly>'
             f'<label for="p1">{e(tr(lang, "new_pw"))}</label><input id="p1" name="password" type="password" autocomplete="new-password" minlength="10" required autofocus>'
             f'<label for="p2">{e(tr(lang, "new_pw2"))}</label><input id="p2" name="password2" type="password" autocomplete="new-password" minlength="10" required>'
             f'<button type="submit">{e(tr(lang, "setup_btn"))}</button><div class="err" role="alert">{e(tr(lang, error)) if error else ""}</div></form>')
    return _shell(lang, base, tr(lang, "setup_title"), inner, self_path)


def help_html(lang: str, base: str, self_path: str) -> str:
    e = html.escape
    inner = (f'<h1>{e(tr(lang, "help_title"))}</h1><p>{e(tr(lang, "help_intro"))}</p>'
             f'<h2>1. {e(tr(lang, "help_pc_h"))}</h2><p>{e(tr(lang, "help_pc"))}</p>'
             f'<h2>2. {e(tr(lang, "help_link_h"))}</h2><p>{e(tr(lang, "help_link"))}</p>'
             f'<div class="links"><a href="{e(base)}/_gca/login">{e(tr(lang, "back_login"))}</a></div>')
    return _shell(lang, base, tr(lang, "help_title"), inner, self_path)


def account_html(lang: str, base: str, user: str, device: bool, error: str, saved: bool, self_path: str) -> str:
    e = html.escape
    old = "" if device else (f'<label for="o">{e(tr(lang, "old_pw"))}</label>'
                             f'<input id="o" name="old_password" type="password" autocomplete="current-password" required>')
    note = f'<p>{e(tr(lang, "device_note"))}</p>' if device else ""
    inner = (f'<form method="post" action="{e(base)}/_gca/account"><h1>{e(tr(lang, "account_title"))}</h1>'
             f'<p>{e(tr(lang, "account_sub"))} <b>{e(user)}</b></p>{note}'
             f'<input type="text" name="username" value="{e(user)}" autocomplete="username" readonly hidden>'
             f'{old}'
             f'<label for="p1">{e(tr(lang, "new_pw"))}</label><input id="p1" name="password" type="password" autocomplete="new-password" minlength="10" required>'
             f'<label for="p2">{e(tr(lang, "new_pw2"))}</label><input id="p2" name="password2" type="password" autocomplete="new-password" minlength="10" required>'
             f'<button type="submit">{e(tr(lang, "change_btn"))}</button>'
             f'<div class="err" role="alert">{e(tr(lang, error)) if error else ""}</div>'
             f'{"<div class=ok>" + e(tr(lang, "saved")) + "</div>" if saved else ""}</form>'
             f'<div class="links"><a href="{e(base)}/">{e(tr(lang, "to_dashboard"))}</a> · <a href="{e(base)}/_gca/logout">{e(tr(lang, "logout"))}</a></div>')
    return _shell(lang, base, tr(lang, "account_title"), inner, self_path)
