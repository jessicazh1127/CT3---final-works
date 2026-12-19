#!/bin/bash
cd "$(dirname "$0")" || exit 1
ritual_python="${RITUAL_PYTHON:-/Users/apple/Documents/AlgorithmicDivination/.venv/bin/python}"
if [ ! -x "$ritual_python" ]; then
  ritual_python="python3"
fi
if ! "$ritual_python" -c 'import torch' >/dev/null 2>&1; then
  echo 'Use a Python environment with PyTorch installed. Set RITUAL_PYTHON to its Python executable.'
  exit 1
fi
exec "$ritual_python" -B code/server.py --port=8766
