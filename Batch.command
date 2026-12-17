#!/bin/bash
set -eu
cd "$(dirname "$0")"
/bin/bash ./Start.command batch "$@"
if [ -t 0 ]; then read -r -p 'Нажмите Enter для выхода.' _ || true; fi
