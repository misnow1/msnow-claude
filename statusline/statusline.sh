#!/usr/bin/env bash
# Claude Code status line
# Green/yellow/red context bar, dynamic emoji, cost, code velocity

# Numbers use a dot in every locale. Keep LC_ALL's character set for the
# UTF-8 branch truncation, but stop LC_ALL from overriding LC_NUMERIC.
if [ -n "${LC_ALL:-}" ]; then export LC_CTYPE="$LC_ALL"; unset LC_ALL; fi
export LC_NUMERIC=C

IFS= read -rd '' input

# ── Colors ──
RED=$'\033[31m'
YELLOW=$'\033[33m'
OK_GREEN=$'\033[32m'
DIM=$'\033[2m'
BOLD=$'\033[1m'
RESET=$'\033[0m'

# ── Truecolor helper ──
rgb() { printf -v "$1" '\033[38;2;%d;%d;%dm' "$2" "$3" "$4"; }

# h: 0-3600 (tenths of a degree), s/v: 0-255 → sets r g b
hsv2rgb() {
  local h=$1 s=$2 v=$3
  local region=$(( h / 600 ))
  local rem=$(( h % 600 ))
  local p=$(( v * (255 - s) / 255 ))
  local q=$(( v * (255 - s * rem / 600) / 255 ))
  local t=$(( v * (255 - s * (600 - rem) / 600) / 255 ))
  case $region in
    0) r=$v g=$t b=$p ;;
    1) r=$q g=$v b=$p ;;
    *) r=$p g=$v b=$p ;;
  esac
}

# Base green (118,185,0) and bright variant
rgb GREEN 118 185 0
rgb BRIGHT 143 220 0
rgb GREY 90 90 90

# ── Layout: compact inside herdr panes (they are narrow) ──
# Override with STATUSLINE_COMPACT=0|1.
COMPACT=0
[ "${HERDR_ENV:-}" = 1 ] && COMPACT=1
[ -n "${STATUSLINE_COMPACT:-}" ] && COMPACT=$STATUSLINE_COMPACT

# ── Parse JSON fields ──
# jq checks the types: context use becomes a whole number from 0 to 100 (or ""
# when it is not a number), the cost a number from 0 to 1000000, and the line
# counts whole numbers. A field of the wrong type falls back to its default
# (`?`), so it does not blank the other fields. `text` removes C0 and C1
# control characters and bidi overrides, whatever the locale. The cwd is a
# path for git and is never printed, so it stays as it is; NUL ends the read,
# so a newline in the path cannot split the fields.
TEXT_DEF='def text: tostring | gsub("[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]"; "");'
IFS=$'\x1f' read -r -d '' model used cost lines_add lines_del cwd < <(
  jq -j "$TEXT_DEF"'
         def clamp($lo; $hi): if . < $lo then $lo elif . > $hi then $hi else . end;
         def count: if type == "number" then (clamp(0; 1e15) | floor) else 0 end;
         [(.model.display_name? // "Unknown" | text),
          (.context_window.used_percentage? // null
             | if type == "number" then (clamp(0; 100) + 0.5 | floor) else "" end),
          (.cost.total_cost_usd? // null
             | if type == "number" then (clamp(0; 1000000) + 0) else 0 end),
          (.cost.total_lines_added? // null | count),
          (.cost.total_lines_removed? // null | count),
          (.workspace.current_dir? // .cwd? // "" | tostring | gsub("\u001f"; ""))]
         | map(tostring) | join("\u001f")' <<<"$input" 2>/dev/null
)
cost=${cost:-0} lines_add=${lines_add:-0} lines_del=${lines_del:-0}

# ── Git info ──
branch=""
repo=""
if [ -n "$cwd" ]; then
  if { IFS= read -r top && IFS= read -r branch; } < <(
       git -C "$cwd" --no-optional-locks rev-parse --show-toplevel --abbrev-ref HEAD 2>/dev/null); then
    repo=${top##*/}
    [ "$branch" = HEAD ] && branch=$(git -C "$cwd" --no-optional-locks symbolic-ref --short HEAD 2>/dev/null)
  else
    branch=$(git -C "$cwd" --no-optional-locks symbolic-ref --short HEAD 2>/dev/null)
    top=$(git -C "$cwd" --no-optional-locks rev-parse --show-toplevel 2>/dev/null)
    repo=${top##*/}
  fi
  # jq cleans both names and cuts a long compact branch by characters, not
  # bytes, so neither depends on the locale.
  if [ -n "$repo$branch" ]; then
    IFS=$'\x1f' read -r repo branch < <(
      jq -nr --arg r "$repo" --arg b "$branch" --arg c "$COMPACT" "$TEXT_DEF"'
        ($b | text) as $b
        | [($r | text),
           (if $c == "1" and ($b | length) > 24 then $b[0:23] + "…" else $b end)]
        | join("\u001f")' 2>/dev/null
    )
  fi
fi

# ── Context bar: green / yellow / red by use ──
BAR_WIDTH=20
[ "$COMPACT" = 1 ] && BAR_WIDTH=8

if [ -n "$used" ]; then
  used_int=$used

  # Herdr: publish context use as pane tokens for the agent sidebar:
  # $ctx = "27" (numeric, for sorts/filters) and $ctx_pct = "27%" (display).
  # Sent when the value changes or the last send is half a TTL old, fire-and-
  # forget with all fds detached, so a slow or missing herdr socket can never
  # stall the status line. At most one send per pane is in flight: the
  # .sending directory is the lock (mkdir is atomic), and a lock older than
  # SEND_LIMIT + 5 s, or dated more than 2 s in the future, is stale. A lock
  # with no time yet is as old as the first render that sees it. A watchdog
  # stops a send after SEND_LIMIT seconds (TERM, then KILL). The cache is
  # written only after herdr succeeds, in a private directory: never a shared
  # /tmp, never through a symlink, always mode 700.
  if [ "${HERDR_ENV:-}" = 1 ] && [ -n "${HERDR_PANE_ID:-}" ] && command -v herdr >/dev/null 2>&1; then
    base="$HOME/.cache"
    if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "$XDG_RUNTIME_DIR" ] &&
       [ ! -L "$XDG_RUNTIME_DIR" ] && [ -O "$XDG_RUNTIME_DIR" ]; then
      base=$XDG_RUNTIME_DIR
    fi
    cache_dir="$base/statusline"
    [ -e "$cache_dir" ] || [ -L "$cache_dir" ] || mkdir -p -m 700 "$cache_dir" 2>/dev/null
    if [ -d "$cache_dir" ] && [ ! -L "$cache_dir" ] && [ -O "$cache_dir" ] &&
       chmod 700 "$cache_dir" 2>/dev/null; then
      ctx_cache="$cache_dir/herdr-ctx-${HERDR_PANE_ID//[^A-Za-z0-9_-]/_}"
      lock="$ctx_cache.sending"
      ttl_ms=3600000
      SEND_LIMIT=${STATUSLINE_HERDR_TIMEOUT:-10}
      case $SEND_LIMIT in '' | *[!0-9]*) SEND_LIMIT=10 ;; esac
      now=$(date +%s)
      c_val="" c_ts=""
      { read -r c_val c_ts <"$ctx_cache"; } 2>/dev/null
      case $c_ts in '' | *[!0-9]*) c_ts=0 ;; esac
      if [ "$c_val" != "$used_int" ] || [ $(( now - c_ts )) -ge $(( ttl_ms / 2000 )) ]; then
        locked=0
        if mkdir "$lock" 2>/dev/null; then
          locked=1
        else
          l_ts=""
          { read -r l_ts <"$lock/ts"; } 2>/dev/null
          if [ -z "$l_ts" ]; then
            # The render that made the lock has not written its time yet, or it stopped before it
            # did. Count from now, and write the time, so the lock goes stale after the limit. If
            # the write fails, the lock is not a directory that we can use, so it is stale.
            if { printf '%s\n' "$now" >"$lock/ts"; } 2>/dev/null; then l_ts=$now; else l_ts=0; fi
          fi
          case $l_ts in *[!0-9]*) l_ts=0 ;; esac
          age=$(( now - l_ts ))
          # Renders read the clock at slightly different times, so a lock can be 1 s ahead of a
          # render that read the clock first. Only a lock further ahead than that is stale.
          if [ "$age" -lt -2 ] || [ "$age" -ge $(( SEND_LIMIT + 5 )) ]; then
            rm -rf "$lock" && mkdir "$lock" 2>/dev/null && locked=1
          fi
        fi
        if [ "$locked" = 1 ]; then
          printf '%s\n' "$now" >"$lock/ts"
          (
            herdr pane report-metadata "$HERDR_PANE_ID" --source user:statusline \
              --token "ctx=$used_int" --token "ctx_pct=${used_int}%" --ttl-ms "$ttl_ms" &
            herdr_pid=$!
            (
              trap 'kill "$sleep_pid"; exit 0' TERM
              sleep "$SEND_LIMIT" &
              sleep_pid=$!
              wait "$sleep_pid" && { kill "$herdr_pid"; sleep 1; kill -9 "$herdr_pid"; }
            ) &
            watchdog_pid=$!
            if wait "$herdr_pid"; then printf '%s %s\n' "$used_int" "$now" >"$ctx_cache"; fi
            kill "$watchdog_pid"
            rm -rf "$lock"
          ) </dev/null >/dev/null 2>&1 &
          disown 2>/dev/null
        fi
      fi
    fi
  fi

  # One standard color for the filled bar and the percentage:
  # green below 70%, yellow from 70%, red from 90%.
  if [ "$used_int" -ge 90 ]; then ctx_color="$RED"
  elif [ "$used_int" -ge 70 ]; then ctx_color="$YELLOW"
  else ctx_color="$OK_GREEN"; fi

  # Round to nearest block
  filled=$(( (used_int * BAR_WIDTH + 50) / 100 ))

  bar="$ctx_color"
  for (( i=0; i<BAR_WIDTH; i++ )); do
    [ "$i" -eq "$filled" ] && bar="${bar}${GREY}"
    if [ "$i" -lt "$filled" ]; then bar="${bar}█"; else bar="${bar}░"; fi
  done
  bar="${bar}${RESET}"

  if [ "$used_int" -ge 90 ]; then status_emoji="🚨"
  elif [ "$used_int" -ge 70 ]; then status_emoji="🔥"
  elif [ "$used_int" -ge 20 ]; then status_emoji="⚡"
  else status_emoji="🟢"; fi

  ctx_part="${status_emoji} ${bar} ${ctx_color}${used_int}%${RESET}"
else
  empty=""
  for (( i=0; i<BAR_WIDTH; i++ )); do empty="${empty}░"; done
  ctx_part="🟢 ${GREY}${empty}${RESET} --%"
fi

# ── Cost: HSV hue sweep, $0 (green) → $COST_MAX (red) ──
COST_MAX=50
printf -v micro '%.6f' "$cost"
micro=$(( 10#${micro/./} * 100 / COST_MAX ))
cost_pct=$(( micro / 1000000 ))
frac=$(( micro % 1000000 ))
if (( frac > 500000 || (frac == 500000 && cost_pct % 2 == 1) )); then cost_pct=$(( cost_pct + 1 )); fi
(( cost_pct > 100 )) && cost_pct=100
hsv2rgb "$(( 820 - 760 * cost_pct / 100 ))" "$(( 255 - 23 * cost_pct / 100 ))" "$(( 185 + 35 * cost_pct / 100 ))"
rgb c "$r" "$g" "$b"
printf -v cost_str '$%.2f' "$cost"
# shellcheck disable=SC2154  # rgb sets c with printf -v
cost_part="${c}${cost_str}${RESET}"

# ── Code velocity ──
velocity="${GREEN}+${lines_add}${RESET} ${RED}-${lines_del}${RESET}"

# ── Single line ──
out=""
[ -n "$repo" ] && out="${BOLD}${GREEN}${repo}${RESET}"
[ -n "$branch" ] && out="${out:+$out }${BOLD}${BRIGHT}⬢ (${branch})${RESET}"
out="${out:+$out ${DIM}|${RESET} }${ctx_part}"
if [ "$COMPACT" = 1 ]; then
  out="${out} ${DIM}|${RESET} ${BOLD}${GREEN}${model}${RESET}"
else
  out="${out} ${DIM}|${RESET} ${cost_part}"
  out="${out} ${DIM}|${RESET} ${velocity}"
  out="${out} ${DIM}|${RESET} ${BOLD}${GREEN}🤖 ${model}${RESET}"
fi

printf '%s' "$out"
