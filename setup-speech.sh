#!/bin/bash
# Installs the voice that reads replies aloud: Supertonic 3 through sherpa-onnx, offline, about 145 MB.
set -euo pipefail

home="${XDG_DATA_HOME:-$HOME/.local/share}/omaracle"
model="$home/supertonic-3-tts-int8"
from="https://huggingface.co/csukuangfj2/sherpa-onnx-supertonic-3-tts-int8-2026-05-11/resolve/cca5a0e6c96e1d2c720986bf7e75fcc81dee3ae4"
mkdir -p "$model"

[[ -x $home/venv/bin/python ]] || uv venv --quiet --python /usr/bin/python3 "$home/venv"
uv pip install --quiet --python "$home/venv/bin/python" --only-binary :all: sherpa-onnx==2.0.3

fetch() {
  local name=$1 sum=$2
  if ! echo "$sum  $model/$name" | sha256sum --check --status 2>/dev/null; then
    curl --fail --silent --show-error --location --retry 3 --output "$model/$name.part" "$from/$name"
    echo "$sum  $model/$name.part" | sha256sum --check --status || { echo "$name: wrong checksum" >&2; return 1; }
    mv "$model/$name.part" "$model/$name"
  fi
}

jobs=()
while read -r name sum; do fetch "$name" "$sum" & jobs+=($!); done <<'FILES'
duration_predictor.int8.onnx c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db
text_encoder.int8.onnx c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff
vector_estimator.int8.onnx 20cd86fa5c6effedfda0e7cffe5b0569ca401c440a0c3a1d72bf39286c0db3fd
vocoder.int8.onnx e923d60f53f95eb1ce235f1dc33ec56d9c057823c96fa6f8acf98f32b0da6152
tts.json 42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09
unicode_indexer.bin 8402ca48e5189a8950138580b0fff64db6f072f24ac07cd54ba8b2fbb9883b30
voice.bin 67d5209b0ee8ce6c74105ffbe12fe6a7628aea3b4ba2fcb308a4a67938a93ce8
FILES
for job in "${jobs[@]}"; do wait "$job"; done
echo "Replies can be read aloud now."
