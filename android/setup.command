#!/bin/bash
# Double-click starter for macOS: runs android/setup.sh in a Terminal window and keeps the window open.
cd "$(dirname "$0")/.." || exit 1
android/setup.sh
rc=$?
echo
read -r -p "Press Return to close this window. " _
exit $rc
