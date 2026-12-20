#!/bin/bash
# Installs the voice that reads replies aloud: Supertonic 3 through sherpa-onnx, offline, about 190 MB.
set -euo pipefail
umask 077

here="$(dirname "$(readlink -f "$0")")"
home="${XDG_DATA_HOME:-$HOME/.local/share}/omaracle"
model="$home/supertonic-3-tts-int8"
from="https://huggingface.co/csukuangfj2/sherpa-onnx-supertonic-3-tts-int8-2026-05-11/resolve/cca5a0e6c96e1d2c720986bf7e75fcc81dee3ae4"
mkdir -p "$model"
# What an older version put there may be readable by others.
chmod -R go-rwx "$home"

exec 9>"$home/setup.lock"
flock --nonblock 9 || { echo "It is being installed already." >&2; exit 1; }

parts=$(mktemp -d "$home/parts.XXXXXX")
jobs=()
end() {
  for job in "${jobs[@]}"; do kill -- "-$job" 2>/dev/null || true; done
  wait
  rm -rf "$parts"
}
trap end EXIT
trap 'exit 1' INT TERM

# requirements.txt has the checksums of the package and of what it needs.
[[ -x $home/venv/bin/python ]] || timeout 120 uv venv --quiet --python /usr/bin/python3 "$home/venv"
timeout 900 uv pip install --quiet --python "$home/venv/bin/python" --only-binary :all: --require-hashes --requirements "$here/requirements.txt"

right() { echo "$1  $2" | sha256sum --check --status 2>/dev/null; }

# No file may be larger than it should be, stall for 30 seconds or take longer than 30 minutes.
fetch() {
  local name=$1 size=$2 sum=$3
  if right "$sum" "$model/$name"; then return; fi
  curl --fail --silent --show-error --location --proto "=https" --proto-redir "=https" --max-filesize "$size" \
    --connect-timeout 30 --speed-limit 1000 --speed-time 30 --max-time 1800 --output "$parts/$name" "$from/$name" || return
  right "$sum" "$parts/$name" || { echo "$name: wrong checksum" >&2; return 1; }
  mv "$parts/$name" "$model/$name"
}

# Each in a process group of its own, so that end() reaches curl too.
set -m
while read -r name size sum; do fetch "$name" "$size" "$sum" & jobs+=($!); done <<'FILES'
duration_predictor.int8.onnx 3700147 c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db
text_encoder.int8.onnx 36416150 c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff
vector_estimator.int8.onnx 78400833 20cd86fa5c6effedfda0e7cffe5b0569ca401c440a0c3a1d72bf39286c0db3fd
vocoder.int8.onnx 25991073 e923d60f53f95eb1ce235f1dc33ec56d9c057823c96fa6f8acf98f32b0da6152
tts.json 8253 42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09
unicode_indexer.bin 262144 8402ca48e5189a8950138580b0fff64db6f072f24ac07cd54ba8b2fbb9883b30
voice.bin 517168 67d5209b0ee8ce6c74105ffbe12fe6a7628aea3b4ba2fcb308a4a67938a93ce8
FILES
for job in "${jobs[@]}"; do wait "$job"; done
jobs=()
echo "Replies can be read aloud now."
