#!/bin/bash
# Double-click this file to play the SRPG Beat-Em-Up prototype.
cd "$(dirname "$0")" || exit 1

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 was not found. Install it from python.org, then double-click this file again."
  read -r -p "Press Return to close..." _
  exit 1
fi

# One-time setup: install pygame-ce if it is missing.
if ! python3 -c "import pygame" >/dev/null 2>&1; then
  echo "Installing pygame-ce (one time only)..."
  python3 -m pip install pygame-ce || { echo "Install failed."; read -r -p "Press Return to close..." _; exit 1; }
fi

python3 main.py
status=$?
if [ $status -ne 0 ]; then
  echo
  echo "The game stopped with an error (shown above)."
  read -r -p "Press Return to close..." _
fi
