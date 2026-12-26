#!/usr/bin/env bash
# godisalotachat - installer / updater for Debian and Ubuntu.
#   sudo bash install.sh                        asks for address and user name
#   sudo bash install.sh --help                 all options
set -Eeuo pipefail

DIR=/opt/godisalotachat
SVC=godisalotachat
SVC_USER=godisalotachat
UNIT=/etc/systemd/system/$SVC.service
NGX=/etc/nginx/conf.d/$SVC.conf
CLI=/usr/local/bin/$SVC
ACME=/var/lib/$SVC-acme
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/app"

ADDRESS="" ; ADMIN="" ; EMAIL="" ; YES=0 ; BROWSER=1 ; NGINX=1 ; PORT="" ; UNINSTALL=0

case "${LC_ALL:-${LANG:-en}}" in de*) DE=1 ;; *) DE=0 ;; esac
L() { if [ "$DE" = 1 ]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }
step() { printf '\n\033[1;36m==> %s\033[0m\n' "$(L "$1" "$2")"; }
warn() { printf '\033[1;33m!   %s\033[0m\n' "$(L "$1" "$2")" >&2; }
die() { printf '\033[1;31mX   %s\033[0m\n' "$(L "$1" "$2")" >&2; exit 1; }
trap 'printf "\033[1;31mX   Stopped at line %s: %s\033[0m\n" "$LINENO" "$BASH_COMMAND" >&2' ERR

usage() { cat <<'U'
sudo bash install.sh [options]
  --address ADDR   domain, URL or IP. Examples:
                     chat.example.com            HTTPS with Let's Encrypt (nginx)
                     https://example.com/chat    same, below a sub path
                     192.168.1.50                plain HTTP in your home network
                     localhost                   only on this computer
  --user NAME      name of your account (default: admin)
  --port N         port of the server (default: 8795)
  --email ADDR     mail address for Let's Encrypt expiry notices (optional)
  --no-browser     do not install Chrome/Chromium (only needed for TikTok login and sending)
  --no-nginx       do not touch nginx; you run your own reverse proxy
  --yes            no questions
  --uninstall      remove service, nginx file and command; keeps your data
Run it again at any time to update. Your data and address are kept.
U
}

need() { [ $# -ge 2 ] && [ -n "$2" ] || die "Wert fehlt nach $1" "Missing value after $1"; }
while [ $# -gt 0 ]; do
  case "$1" in
    --address|--url) need "$@"; ADDRESS="$2"; shift ;;
    --user) need "$@"; ADMIN="$2"; shift ;;
    --port) need "$@"; PORT="$2"; shift ;;
    --email) need "$@"; EMAIL="$2"; shift ;;
    --no-browser) BROWSER=0 ;;
    --no-nginx) NGINX=0 ;;
    --yes|-y) YES=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --help|-h) usage; exit 0 ;;
    *) usage; die "Unbekannte Option: $1" "Unknown option: $1" ;;
  esac
  shift
done

[ "$(id -u)" = 0 ] || die "Bitte mit sudo starten: sudo bash install.sh" "Please run with sudo: sudo bash install.sh"
command -v systemctl >/dev/null || die "systemd wird benoetigt." "systemd is required."

# Never take over a service that this installer did not create.
if [ -f "$UNIT" ] && ! grep -q "^WorkingDirectory=$DIR$" "$UNIT"; then
  die "Es gibt schon einen anderen Dienst $SVC ($UNIT). Abbruch, nichts geaendert." \
      "Another service named $SVC already exists ($UNIT). Stopped, nothing changed."
fi
if [ -e "$DIR" ] && [ ! -f "$DIR/.installed-by-godisalotachat" ]; then
  die "$DIR existiert schon und stammt nicht von diesem Installer. Abbruch." \
      "$DIR already exists and was not created by this installer. Stopped."
fi

if [ "$UNINSTALL" = 1 ]; then
  systemctl disable --now "$SVC" 2>/dev/null || true
  rm -f "$UNIT" "$CLI"
  systemctl daemon-reload
  if [ -f "$NGX" ]; then rm -f "$NGX"; nginx -t && systemctl reload nginx || true; fi
  L "Entfernt. Deine Daten liegen noch in $DIR/data." "Removed. Your data is still in $DIR/data."
  exit 0
fi

command -v apt-get >/dev/null || die "Nur Debian und Ubuntu werden unterstuetzt." "Only Debian and Ubuntu are supported."
[ -f "$SRC/run_server.py" ] || die "Ordner app/ fehlt neben install.sh." "Folder app/ is missing next to install.sh."

ASKED=0
ask() { # ask VAR "de" "en" default
  local reply=""
  if [ "$YES" = 0 ] && { : </dev/tty; } 2>/dev/null; then
    printf '%s [%s]: ' "$(L "$2" "$3")" "$4" >/dev/tty
    IFS= read -r reply </dev/tty || true
    ASKED=1
  fi
  # Leerzeichen und unsichtbare Zeichen (Einfuegen, Pfeiltasten) entfernen
  reply="$(printf '%s' "$reply" | LC_ALL=C sed -E 's/\x1b\[[0-9;]*[A-Za-z~]//g; s/^[^!-~]+//; s/[^!-~]+$//')"
  printf -v "$1" '%s' "${reply:-$4}"
}

ADDRESS_RE='^((https?)://)?([A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?)(:([0-9]{1,5}))?((/[A-Za-z0-9._~-]+)*)/?$'
NAME_RE='^[a-zA-Z0-9_.-]{2,32}$'
ENVF="$DIR/deploy/godisalotachat.env"
envget() { sed -n "s/^$1=//p" "$ENVF" 2>/dev/null | head -n1; }
if [ -z "$ADDRESS" ] && [ -f "$ENVF" ]; then
  ADDRESS="$(envget GCA_PUBLIC_ORIGIN)$(envget GCA_BASE_PATH)"
  PORT="${PORT:-$(envget GCA_PORT)}"
  L "Update, Adresse bleibt: $ADDRESS" "Updating, address stays: $ADDRESS"
elif [ -z "$ADDRESS" ]; then
  LAN="$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n1 || true)"
  L "Unter welcher Adresse soll der Server erreichbar sein? Domain (chat.example.com), IP oder localhost." \
    "Which address should the server use? A domain (chat.example.com), an IP or localhost."
  while :; do
    ask ADDRESS "Adresse" "Address" "${LAN:-localhost}"
    { [ $ASKED = 0 ] || [[ "$ADDRESS" =~ $ADDRESS_RE ]]; } && break
    warn "Adresse nicht verstanden, bitte noch einmal." "Could not understand the address, please try again."
  done
fi

# --- take the address apart -------------------------------------------------
[[ "$ADDRESS" =~ $ADDRESS_RE ]] \
  || die "Adresse nicht verstanden: $ADDRESS" "Could not understand the address: $ADDRESS"
SCHEME="${BASH_REMATCH[2]}" ; HOST="${BASH_REMATCH[3],,}" ; UPORT="${BASH_REMATCH[6]}" ; BASE="${BASH_REMATCH[7]}"
IS_IP=0; [[ "$HOST" =~ ^[0-9]+(\.[0-9]+){3}$ ]] && IS_IP=1
IS_LOCAL=0; { [ "$HOST" = localhost ] || [[ "$HOST" == 127.* ]]; } && IS_LOCAL=1
if [ -z "$SCHEME" ]; then
  if [ $IS_IP = 1 ] || [ $IS_LOCAL = 1 ] || [ -n "$UPORT" ] || [[ "$HOST" != *.* ]] || [[ "$HOST" =~ \.(local|lan|home|internal)$ ]]; then SCHEME=http; else SCHEME=https; fi
fi
BIND=127.0.0.1
if [ "$SCHEME" = https ]; then
  { [ $IS_IP = 1 ] || [ $IS_LOCAL = 1 ]; } && [ "$NGINX" = 1 ] && die "HTTPS braucht eine Domain, keine IP." "HTTPS needs a domain, not an IP."
  [ -n "$UPORT" ] && [ "$UPORT" != 443 ] && [ "$NGINX" = 1 ] && die "Bei HTTPS bitte keinen Port angeben." "Please leave out the port with HTTPS."
  [ "$UPORT" = 443 ] && UPORT=""
  PORT="${PORT:-8795}"
  ORIGIN="https://$HOST${UPORT:+:$UPORT}"
else
  PORT="${UPORT:-${PORT:-8795}}"
  ORIGIN="http://$HOST:$PORT"
  [ $IS_LOCAL = 1 ] || BIND=0.0.0.0
  NGINX=0
fi
{ [[ "$PORT" =~ ^[0-9]+$ ]] && [ "$PORT" -ge 1024 ] && [ "$PORT" -le 65535 ]; } || die "Port muss zwischen 1024 und 65535 liegen." "The port must be between 1024 and 65535."
if [ "$SCHEME" = http ] && [ $IS_LOCAL = 0 ] && ! [[ "$HOST" =~ ^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.) ]]; then
  warn "Ohne HTTPS wird dein Passwort unverschluesselt uebertragen. Im Internet bitte eine Domain benutzen." \
       "Without HTTPS your password is sent unencrypted. Please use a domain on the internet."
fi

if [ $IS_IP = 1 ] && [ $IS_LOCAL = 0 ] && ! ip -4 -o addr show 2>/dev/null | grep -qF " $HOST/"; then
  warn "Dieser Rechner hat die Adresse $HOST nicht. Vertippt? Nur fuer diesen Rechner: Strg+C druecken und localhost eingeben." \
       "This computer does not have the address $HOST. A typo? For this computer only: press Ctrl+C and enter localhost."
fi

HAS_USER=0; [ -s "$DIR/data/server/users.json" ] && HAS_USER=1
if [ $HAS_USER = 0 ] && [ -z "$ADMIN" ]; then
  while :; do
    ask ADMIN "Name fuer dein Konto" "Name of your account" admin
    { [ $ASKED = 0 ] || [[ "$ADMIN" =~ $NAME_RE ]]; } && break
    warn "Bitte 2-32 Zeichen, nur Buchstaben, Ziffern, _ . -" "Please use 2-32 characters, only letters, digits, _ . -"
  done
fi
ADMIN="${ADMIN:-admin}"
[[ "$ADMIN" =~ $NAME_RE ]] || die "Name: 2-32 Zeichen, nur Buchstaben, Ziffern, _ . -" "Name: 2-32 characters, only letters, digits, _ . -"

# --- packages ---------------------------------------------------------------
step "Programme installieren" "Installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3 python3-venv xvfb xauth openssl ffmpeg rsync curl ca-certificates iproute2
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || die "Python 3.10 oder neuer wird benoetigt (Debian 12, Ubuntu 22.04)." "Python 3.10 or newer is required (Debian 12, Ubuntu 22.04)."

systemctl stop "$SVC" 2>/dev/null || true
for p in "$PORT" 17890; do
  [ -z "$(ss -Hltn "sport = :$p")" ] || die "Port $p ist schon belegt." "Port $p is already in use."
done

have_browser() { command -v google-chrome-stable || command -v google-chrome || command -v chromium; }
if [ "$BROWSER" = 1 ] && ! have_browser >/dev/null; then
  step "Browser fuer TikTok installieren" "Installing browser for TikTok"
  if [ "$(dpkg --print-architecture)" = amd64 ]; then
    T="$(mktemp -d)"; chmod 755 "$T"
    { curl -fsSL -o "$T/chrome.deb" https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb && apt-get install -y -q "$T/chrome.deb"; } || true
    rm -rf "$T"
  elif grep -q '^ID=debian' /etc/os-release; then
    apt-get install -y -q chromium || true
  fi
  have_browser >/dev/null || warn "Kein Browser installiert. Alles ausser TikTok-Anmeldung und -Senden funktioniert trotzdem." \
                                  "No browser installed. Everything except TikTok login and sending still works."
fi

# --- files ------------------------------------------------------------------
step "Dateien nach $DIR kopieren" "Copying files to $DIR"
id "$SVC_USER" >/dev/null 2>&1 || useradd --system --user-group --home-dir "$DIR/data/home" --no-create-home --shell /usr/sbin/nologin "$SVC_USER"
install -d -m 755 "$DIR" "$DIR/deploy"
touch "$DIR/.installed-by-godisalotachat"
rsync -r --delete --chmod=D755,F644 --exclude=/data/ --exclude=/deploy/ --exclude=/.venv/ --exclude=/.installed-by-godisalotachat "$SRC/" "$DIR/"
install -d -m 700 -o "$SVC_USER" -g "$SVC_USER" "$DIR/data" "$DIR/data/home"
install -m 644 "$SRC/data/__init__.py" "$SRC/data/paths.py" "$DIR/data/"
[ -x "$DIR/.venv/bin/python" ] && "$DIR/.venv/bin/python" -c '' 2>/dev/null || { rm -rf "$DIR/.venv"; python3 -m venv "$DIR/.venv"; }
"$DIR/.venv/bin/pip" install -q --disable-pip-version-check -r "$DIR/requirements.txt"
"$DIR/.venv/bin/python" -W ignore -m compileall -qq "$DIR/core" "$DIR/modules" "$DIR/shared" || true

SECURE=0; [ "$SCHEME" = https ] && SECURE=1
cat > "$ENVF" <<EOF
# Written by install.sh. Contains no secrets.
GCA_SERVER_MODE=1
GCA_PUBLIC_ORIGIN=$ORIGIN
GCA_BASE_PATH=$BASE
GCA_BIND=$BIND
GCA_PORT=$PORT
GCA_APP_PORT=17890
GCA_SECURE_COOKIES=$SECURE
PYTHONUNBUFFERED=1
PYTHONDONTWRITEBYTECODE=1
EOF
chmod 644 "$ENVF"

cat > "$UNIT" <<EOF
[Unit]
Description=godisalotachat
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$SVC_USER
Group=$SVC_USER
WorkingDirectory=$DIR
EnvironmentFile=$ENVF
Environment=HOME=$DIR/data/home
ExecStart=/usr/bin/xvfb-run -a -s "-screen 0 1280x960x24" $DIR/.venv/bin/python run_server.py serve
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
UMask=0077

[Install]
WantedBy=multi-user.target
EOF

cat > "$CLI" <<EOF
#!/bin/sh
# Account and device commands: sudo godisalotachat --help
[ "\$(id -u)" = 0 ] || { echo "sudo godisalotachat ..." >&2; exit 1; }
cd $DIR && exec runuser -u $SVC_USER -- env HOME=$DIR/data/home PYTHONDONTWRITEBYTECODE=1 $DIR/.venv/bin/python run_server.py "\$@"
EOF
chmod 755 "$CLI"

# Ubuntu 23.10+ may block Chrome's sandbox for service users.
if [ "$BROWSER" = 1 ] && [ -x /opt/google/chrome/chrome ] && [ -d /etc/apparmor.d/abi ] && command -v apparmor_parser >/dev/null; then
  if ! runuser -u "$SVC_USER" -- env HOME="$DIR/data/home" timeout 40 google-chrome --headless --disable-gpu --dump-dom about:blank >/dev/null 2>&1; then
    printf 'abi <abi/4.0>,\ninclude <tunables/global>\nprofile godisalotachat-chrome /opt/google/chrome/chrome flags=(unconfined) {\n  userns,\n}\n' > /etc/apparmor.d/godisalotachat-chrome
    apparmor_parser -r /etc/apparmor.d/godisalotachat-chrome || { rm -f /etc/apparmor.d/godisalotachat-chrome; warn "Chrome-Sandbox nicht verfuegbar, TikTok-Anmeldung geht evtl. nicht." "Chrome sandbox not available, TikTok login may not work."; }
  fi
fi

# --- start ------------------------------------------------------------------
step "Server starten" "Starting the server"
systemctl daemon-reload
systemctl enable -q "$SVC"
systemctl restart "$SVC"
ok=0
for _ in $(seq 60); do
  if curl -fs -o /dev/null -m 5 "http://127.0.0.1:$PORT$BASE/_gca/login" && curl -fs -o /dev/null -m 5 http://127.0.0.1:17890/api/runtime; then ok=1; break; fi
  sleep 1
done
[ $ok = 1 ] || { journalctl -u "$SVC" -n 30 --no-pager >&2 || true; die "Server antwortet nicht. Protokoll siehe oben." "The server does not respond. See the log above."; }

# --- HTTPS ------------------------------------------------------------------
proxy_block() { cat <<EOF
    location ${BASE:-}/ {
        proxy_pass http://127.0.0.1:$PORT;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 120s;
        client_max_body_size 50m;
    }
EOF
}
MANUAL=0
if [ "$SCHEME" = https ]; then
  proxy_block > "$DIR/deploy/nginx-location.conf"
  if [ "$NGINX" = 1 ]; then
    other="$(ss -Hltnp 'sport = :80' | grep -v '"nginx"' || true)"
    taken="$(grep -RhsE "(^|[;{[:space:]])server_name[^;]*[[:space:]]${HOST//./\\.}[[:space:];]" /etc/nginx --exclude="$SVC.conf" | grep -vE '^[[:space:]]*#' || true)"
    if [ -n "$other" ] || [ -n "$taken" ]; then NGINX=0; fi
  fi
  if [ "$NGINX" = 0 ]; then MANUAL=1; fi
fi
if [ "$NGINX" = 1 ]; then
  step "HTTPS fuer $HOST einrichten" "Setting up HTTPS for $HOST"
  apt-get install -y -q nginx certbot
  install -d -m 755 "$ACME"
  V6=""; V6S=""; [ -s /proc/net/if_inet6 ] && { V6="listen [::]:80;"; V6S="listen [::]:443 ssl;"; }
  CERT=/etc/letsencrypt/live/$HOST
  write80() { cat <<EOF
# Written by godisalotachat install.sh
server {
    listen 80; $V6
    server_name $HOST;
    location /.well-known/acme-challenge/ { root $ACME; }
    location / { return 301 https://\$host\$request_uri; }
}
EOF
  }
  OLD="$(mktemp)"; HAD=0; [ -f "$NGX" ] && { cp "$NGX" "$OLD"; HAD=1; }
  apply_nginx() {
    if nginx -t 2>&1; then systemctl enable -q nginx; systemctl reload-or-restart nginx; else
      if [ $HAD = 1 ]; then cp "$OLD" "$NGX"; else rm -f "$NGX"; fi
      die "nginx-Einstellung abgelehnt und zurueckgenommen." "nginx rejected the configuration, it was rolled back."
    fi
  }
  if [ ! -f "$CERT/fullchain.pem" ]; then
    write80 > "$NGX"; apply_nginx
    MAIL=(--register-unsafely-without-email); [ -n "$EMAIL" ] && MAIL=(-m "$EMAIL")
    certbot certonly --webroot -w "$ACME" -d "$HOST" --cert-name "$HOST" -n --agree-tos "${MAIL[@]}" --deploy-hook "systemctl reload nginx" \
      || die "Kein Zertifikat fuer $HOST. Zeigt die Domain auf diesen Server und sind Port 80 und 443 offen? Danach denselben Befehl noch einmal starten." \
             "No certificate for $HOST. Does the domain point to this server and are ports 80 and 443 open? Then run the same command again."
  fi
  { write80; cat <<EOF
server {
    listen 443 ssl; $V6S
    server_name $HOST;
    ssl_certificate $CERT/fullchain.pem;
    ssl_certificate_key $CERT/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
$( [ -n "$BASE" ] && echo "    location = $BASE { return 301 $BASE/; }" )
$(proxy_block)
}
EOF
  } > "$NGX"
  apply_nginx; rm -f "$OLD"
fi

if command -v ufw >/dev/null && ufw status | grep -q '^Status: active' && [ $IS_LOCAL = 0 ] && [ $MANUAL = 0 ]; then
  ports="$PORT"; [ "$SCHEME" = https ] && ports="80 443"
  ask FW "Firewall ist aktiv. Port $ports oeffnen? (j/n)" "Firewall is active. Open port $ports? (y/n)" y
  case "$FW" in [jJyY]*) for p in $ports; do ufw allow "$p/tcp" >/dev/null; done ;; esac
fi

# --- first login ------------------------------------------------------------
step "Fertig" "Done"
L "Adresse: $ORIGIN$BASE/" "Address: $ORIGIN$BASE/"
if [ $MANUAL = 1 ]; then
  warn "nginx wurde nicht veraendert. Leite $ORIGIN$BASE/ selbst auf http://127.0.0.1:$PORT weiter. Vorlage: $DIR/deploy/nginx-location.conf" \
       "nginx was not changed. Forward $ORIGIN$BASE/ to http://127.0.0.1:$PORT yourself. Template: $DIR/deploy/nginx-location.conf"
fi
if [ $HAS_USER = 0 ]; then
  OUT="$("$CLI" first-login "$ADMIN")"
  get() { printf '%s\n' "$OUT" | sed -n "s/^$1=//p"; }
  echo
  L "Deine Anmeldung fuer das ERSTE Mal. Sie funktioniert genau einmal und hoechstens 24 Stunden:" \
    "Your sign-in for the FIRST time. It works exactly once and for 24 hours at most:"
  echo
  L "  Benutzername:   $(get USER)" "  Username:          $(get USER)"
  L "  Einmal-Passwort: $(get PASSWORD)" "  One-time password: $(get PASSWORD)"
  L "  oder direkt:    $(get LINK)" "  or directly:       $(get LINK)"
  echo
  L "Danach legst du dein eigenes Passwort fest. Abgebrochen oder abgelaufen? sudo godisalotachat first-login $ADMIN" \
    "You then choose your own password. Interrupted or expired? sudo godisalotachat first-login $ADMIN"
else
  L "Dein Konto und deine Daten sind unveraendert." "Your account and your data are unchanged."
fi
