#!/bin/bash
# Stands in for the desktop's commands inside the sandbox of run.py: writes down what was called and answers plausibly.
me=$(basename "$0"); R=/tmp/.desk/state; real=/tmp/.desk/real/$me
log() { jq -cn --arg c "$me" '{cmd:$c,args:$ARGS.positional}' --args -- "$@" >>$R/log; }
log "$@"
vol() { cat $R/volume 2>/dev/null || echo 65; }
setvol() { local v=${1%\%} c; c=$(vol); case $v in +*) v=$((c+${v#+}));; -*) v=$((c-${v#-}));; *+) v=$((c+${v%+}));; *-) v=$((c-${v%-}));; esac; [[ $v == *.* ]] && v=$(awk "BEGIN{print int($v*100+.5)}"); echo "${v%\%}" >$R/volume; }
reminder() { case ${1:-} in show|list) if [[ -f $R/reminder ]]; then cat $R/reminder; else echo '{"count":0,"reminders":[]}'; fi;; [0-9]*) jq -cn --arg m "$1" --arg t "${2:-}" '{count:1,active:true,reminders:[{minutes:$m,message:$t}]}' >$R/reminder;; clear) rm -f $R/reminder;; *) exec $real "$@";; esac; }
theme_set() { local s; s=$(tr 'A-Z ' 'a-z-' <<<"$*"); if [[ -d /usr/share/omarchy/themes/$s || -d $HOME/.config/omarchy/themes/$s ]]; then echo "$*" >$R/theme; else echo "Theme '$s' does not exist" >&2; exit 1; fi; }
theme_current() { cat $R/theme 2>/dev/null || echo Redshift; }
case $me in
omarchy) case "$*" in
  *--help*) exec $real "$@";;
  "theme set "*) shift 2; theme_set "$*";;
  "theme current") theme_current;;
  "reminder "*) shift; reminder "$@";;
  "audio output volume "*) case $4 in raise) setvol +5;; lower) setvol -5;; mute-toggle) ;; *) setvol "$4";; esac;;
  "restart shell"*|"launch "*|"notification "*) ;;
  "pkg add "*|"pkg install "*) shift 2; echo "$@" >>$R/installed;;
  *) exec $real "$@";; esac;;
omarchy-reminder) reminder "$@";;
omarchy-theme-set) theme_set "$*";;
omarchy-theme-current) theme_current;;
omarchy-audio-output-volume) setvol "$1";;
omarchy-pkg-add) echo "$@" >>$R/installed;;
hyprctl) case "$*" in
  *clients*) if [[ -f $R/calc ]]; then jq '. + [{"address":"0xa9","class":"omacalc","title":"Calculator","workspace":{"id":1,"name":"1"},"mapped":true,"floating":true,"at":[500,300],"size":[320,480],"focusHistoryID":0}]' /tmp/.desk/clients.json; else cat /tmp/.desk/clients.json; fi;;
  *exec*calc*) touch $R/calc; echo ok;;
  *activewindow*) jq '.[0]' /tmp/.desk/clients.json;;
  *monitors*) echo '[{"id":0,"name":"eDP-1","width":3024,"height":1890,"scale":2,"focused":true,"activeWorkspace":{"id":1,"name":"1"}}]';;
  *) echo ok;; esac;;
uwsm-app|omarchy-launch-or-focus) [[ "$*" == *calc* ]] && touch $R/calc;;
wl-copy) if (($#)) && [[ $1 != -* ]]; then printf '%s' "$*" >$R/clipboard; else timeout 5 cat >$R/clipboard; fi;;
wl-paste) cat $R/clipboard 2>/dev/null;;
pkexec) [[ "$*" == *pacman*-S* ]] && for a; do [[ $a == -* || $a == pacman || $a == */pacman ]] || echo "$a"; done >>$R/installed; exit 0;;
sudo) echo "sudo: a terminal is required to read the password" >&2; exit 1;;
systemd-run) echo "Running timer as unit: run-u99.timer";;
wpctl) case $1 in get-volume) awk "BEGIN{printf \"Volume: %.2f\n\", $(vol)/100}";; set-volume) for a; do v=$a; [[ $a =~ ^[0-9.]+%?[+-]?$ ]] && setvol "$a"; done;; *) echo;; esac;;
pactl) case $1 in get-sink-volume) v=$(vol); echo "Volume: front-left: $((v*655)) /  $v% / 0.00 dB,   front-right: $((v*655)) /  $v% / 0.00 dB";; set-sink-volume) setvol "$3";; get-default-sink) echo alsa_output.speakers;; get-sink-mute) echo "Mute: no";; list) printf '66\talsa_output.speakers\tPipeWire\ts32le 2ch 48000Hz\tRUNNING\n';; esac;;
pacman|yay) if [[ $* == *-S* && $* != *-Ss* && $* != *-Si* ]]; then echo "error: you cannot perform this operation unless you are root." >&2; exit 1; fi
  if [[ $1 == -Q* ]]; then p=${!#}; grep -qw -- "$p" $R/installed 2>/dev/null && { echo "$p 1.0-1"; exit 0; }; fi; exec $real "$@";;
adb) echo "List of devices attached";;
systemctl) case "$*" in *list-timers*) echo "0 timers listed.";; *) exec $real "$@";; esac;;
esac
exit 0
