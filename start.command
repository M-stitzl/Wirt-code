#!/bin/bash
# Startet Backend (Port 8000) und Frontend (Port 3000) unter macOS und öffnet den Browser.
# Aufruf per Doppelklick. Gegenstück zu start.ps1, läuft mit der alten Bash 3.2 von macOS.

root="$(cd "$(dirname "$0")" && pwd)"
api="$root/apps/api"
web="$root/apps/web"
env_file="$root/.env"
backend=""
frontend=""
browser=1
update=1

step() { printf '\n\033[36m> %s\033[0m\n' "$1"; }
warn() { printf '\033[33mWARNUNG: %s\033[0m\n' "$1"; }
fail() { printf '\n\033[31m%s\033[0m\n' "$1"; exit 1; }

# Nur die selbst gestarteten Prozesse samt Kindprozessen beenden.
cleanup() {
  trap - EXIT
  for pid in $backend $frontend; do kill -TERM -- "-$pid" 2>/dev/null; done
}

port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

env_value() { sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$env_file" | tail -n 1 | tr -d "\"'\r"; }

wait_server() { # Prozess, Port, Name
  local tries=0
  until port_open "$2"; do
    kill -0 "$1" 2>/dev/null || fail "$3 ist beim Start abgebrochen. Die Ursache steht weiter oben."
    tries=$((tries + 1))
    [ "$tries" -gt 300 ] && fail "$3 antwortet nach 90 Sekunden noch nicht."
    sleep 0.3
  done
}

# Holt neue Commits von main. Erfolg (0) nur, wenn sich etwas geändert hat. Überschreibt nie eigene
# Arbeit, und ohne Internet startet das Terminal mit dem vorhandenen Stand.
update_repo() {
  # Ohne Entwicklertools öffnet das mitgelieferte git nur ein Installationsfenster.
  if ! command -v git >/dev/null || { [ "$(command -v git)" = /usr/bin/git ] && ! xcode-select -p >/dev/null 2>&1; } ||
    [ ! -e "$root/.git" ]; then
    warn "Keine Suche nach Updates: Git fehlt oder der Ordner ist kein Git-Repo."
    return 1
  fi
  local branch before
  branch="$(git -C "$root" branch --show-current)"
  if [ "$branch" != main ]; then
    echo "Kein Update: Du bist auf dem Branch '$branch', nicht auf main."
    return 1
  fi
  if [ -n "$(git -C "$root" status --porcelain --untracked-files=no)" ]; then
    echo "Kein Update: Du hast eigene Änderungen, die noch nicht committet sind."
    return 1
  fi
  before="$(git -C "$root" rev-parse HEAD)"
  if ! GIT_TERMINAL_PROMPT=0 git -C "$root" -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=10 fetch --quiet origin main ||
    ! git -C "$root" -c advice.diverging=false merge --ff-only --quiet FETCH_HEAD; then
    warn "Update nicht möglich, es geht mit dem vorhandenen Stand weiter."
    return 1
  fi
  if [ "$(git -C "$root" rev-parse HEAD)" = "$before" ]; then
    echo "Du hast schon die neueste Version."
    return 1
  fi
  echo "Neue Version geholt:"
  git -C "$root" --no-pager log --oneline --no-merges -10 "$before..HEAD"
}

main() {
  for option in "$@"; do
    case "$option" in
      --no-browser) browser=0 ;;
      --no-update) update=0 ;;
      *) fail "Unbekannte Option: $option" ;;
    esac
  done
  trap cleanup EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM HUP
  # Übliche Installationsorte, falls sie im PATH fehlen.
  export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin"

  for port in 8000 3000; do
    port_open "$port" && fail "Port $port ist schon belegt. Läuft das Terminal bereits in einem anderen Fenster?"
  done

  if [ "$update" = 1 ]; then
    step "Nach neuer Version suchen"
    if update_repo; then
      # Auch dieses Skript kann sich geändert haben, deshalb neu einlesen.
      if [ "$browser" = 1 ]; then exec /bin/bash "$root/start.command" --no-update; fi
      exec /bin/bash "$root/start.command" --no-update --no-browser
    fi
  fi

  step "Voraussetzungen prüfen"
  local missing=""
  command -v uv >/dev/null || missing="$missing uv"
  command -v node >/dev/null || missing="$missing node"
  [ -n "$missing" ] && fail "Es fehlen Programme. Einmalig im Terminal ausführen, danach erneut starten:
  brew install$missing
Homebrew (brew) gibt es auf https://brew.sh"
  node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit(a > 20 || (a === 20 && b >= 9) ? 0 : 1)' ||
    fail "Node ist zu alt, nötig ist mindestens 20.9. Mit Homebrew: brew upgrade node"

  if [ ! -f "$env_file" ]; then
    cp "$root/.env.example" "$env_file"
    [ "$browser" = 1 ] && open -e "$env_file"
    fail "Die Datei .env wurde angelegt. Bitte FINNHUB_API_KEY und SEC_USER_AGENT eintragen, speichern und erneut starten."
  fi
  [ -n "$(env_value SEC_USER_AGENT)" ] || fail 'In .env fehlt SEC_USER_AGENT, Format: "Name email@example.com".'
  [ -n "$(env_value FINNHUB_API_KEY)" ] ||
    warn "In .env fehlt FINNHUB_API_KEY: Suche, News und Live-Kurse für Aktien funktionieren nicht."

  step "Backend vorbereiten"
  (cd "$api" && uv sync --locked) || fail "uv sync ist fehlgeschlagen."
  if [ "$web/package-lock.json" -nt "$web/node_modules/.package-lock.json" ]; then
    step "Frontend vorbereiten (beim ersten Mal dauert das etwas)"
    (cd "$web" && npm ci --no-fund) || fail "npm ci ist fehlgeschlagen."
  fi

  step "Backend und Frontend starten"
  # Mit eigener Prozessgruppe je Server erreicht cleanup auch deren Kindprozesse.
  set -m
  # Nur 127.0.0.1: Andere Geräte im Netzwerk sollen die Kurse nicht abrufen können.
  (cd "$api" && exec .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000) </dev/null &
  backend=$!
  wait_server "$backend" 8000 "Das Backend"
  (cd "$web" && exec node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port 3000) </dev/null &
  frontend=$!
  wait_server "$frontend" 3000 "Das Frontend"
  set +m

  [ "$browser" = 1 ] && open "http://127.0.0.1:3000"
  printf '\n\033[32mDas Terminal läuft: http://127.0.0.1:3000\033[0m\n'
  printf 'Zum Beenden Strg+C (Control+C) drücken oder dieses Fenster schließen.\n\n'
  while kill -0 "$backend" 2>/dev/null && kill -0 "$frontend" 2>/dev/null; do sleep 1; done
  fail "Backend oder Frontend wurde beendet. Die Ursache steht weiter oben."
}

main "$@"
exit
