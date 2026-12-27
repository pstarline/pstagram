#!/bin/bash
# Wan2.2 TI2V-5B (FastWan 3단계 증류판, Apache-2.0) CPU 설치. 디스크 25GB, 메모리 15GB 필요. GPU 불필요.
set -euo pipefail
export WAN_HOME="${WAN_HOME:-$HOME/wan}"
mkdir -p "$WAN_HOME/models/fastwan" "$WAN_HOME/work"
[ -d "$WAN_HOME/venv" ] || python3 -m venv "$WAN_HOME/venv"
"$WAN_HOME/venv/bin/pip" -q install --index-url https://download.pytorch.org/whl/cpu torch
"$WAN_HOME/venv/bin/pip" -q install diffusers transformers accelerate safetensors sentencepiece ftfy pillow numpy
R=FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers
curl -s "https://huggingface.co/api/models/$R" | python3 -I -c "
import json, sys
for f in json.load(sys.stdin)['siblings']:
    if f['rfilename'].split('/')[0] in ('transformer', 'text_encoder', 'tokenizer', 'vae', 'scheduler', 'model_index.json'): print(f['rfilename'])" |
  xargs -P 4 -I{} curl -sfL --retry 5 -C - --create-dirs -o "$WAN_HOME/models/fastwan/{}" "https://huggingface.co/$R/resolve/main/{}"
du -sh "$WAN_HOME/models/fastwan"
