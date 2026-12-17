#!/bin/bash
# Versecut launcher for Apple silicon. No administrator privileges.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
ROOT="$PWD"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
export PYTHONUTF8=1 PYTHONNOUSERSITE=1 OPENBLAS_NUM_THREADS=1
unset PYTHONHOME PYTHONPATH VIRTUAL_ENV
export UV_PYTHON_INSTALL_DIR="$ROOT/.runtime/python"
export UV_CACHE_DIR="$ROOT/.runtime/cache"
export UV_LINK_MODE=copy
export UV_NO_CONFIG=1
export VERSE_MODELS="$ROOT/.runtime/models"
ENV_DIR="$ROOT/.runtime/env"
PY="$ENV_DIR/bin/python"
UV="$ROOT/.runtime/uv"
function versecut_report_failure {
  code=$?
  if [ "$code" -ne 0 ]; then
    printf '\nVersecut завершился с ошибкой. Подробности выше. Проверьте сеть и свободное место.\n'
    if [ -t 0 ]; then read -r -p 'Нажмите Enter, чтобы закрыть окно.' _ || true; fi
  fi
}
trap versecut_report_failure EXIT
if [ "$(/usr/bin/uname -s)" != Darwin ]; then
  echo 'Этот файл предназначен для macOS. Для других систем см. README.md.'
  exit 1
fi
if [ "$(/usr/bin/uname -m)" != arm64 ]; then
  if [ "$(/usr/sbin/sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ]; then
    exec /usr/bin/arch -arm64 /bin/bash "$ROOT/Start.command" "$@"
  fi
  echo 'Для автоматической установки нужен Mac с Apple silicon. См. README.md.'
  exit 1
fi
mkdir -p "$ROOT/.runtime" "$VERSE_MODELS" Inbox Output
echo 'Versecut · Студия lyric-видео'
HASH="$(/usr/bin/shasum -a 256 requirements-mac.lock | /usr/bin/awk '{print $1}')"
STAMP="$ROOT/.runtime/installed"
if [ ! -x "$PY" ] || [ ! -f "$STAMP" ] || [ "$(cat "$STAMP" 2>/dev/null)" != "$HASH" ] || ! "$PY" -c 'import PIL, numpy, imageio_ffmpeg, importlib.util as u; assert all(u.find_spec(p) for p in ("whisper","torch","bs4","yaml"))' >/dev/null 2>&1; then
  echo 'Подготовка локального окружения. Первый запуск требует интернет.'
  EXPECTED=6706b782ad75662df794e186d16b9ffa4946d57c88f21d0eadfd43425794d1b0
  if [ ! -x "$UV" ]; then
    URL=https://files.pythonhosted.org/packages/d7/ca/bf37d86af6e16e45fa2b1a03300784ff3297aa9252a23dfbeaf6e391e72e/uv-0.8.22-py3-none-macosx_11_0_arm64.whl
    ARCHIVE="$ROOT/.runtime/bootstrap.whl"
    /usr/bin/curl --proto '=https' --proto-redir '=https' -fLS --retry 2 --connect-timeout 20 "$URL" -o "$ARCHIVE"
    if [ "$(/usr/bin/shasum -a 256 "$ARCHIVE" | /usr/bin/awk '{print $1}')" != "$EXPECTED" ]; then
      echo 'Контрольная сумма установщика не совпала. Установка отменена.'
      exit 1
    fi
    /usr/bin/unzip -p "$ARCHIVE" 'uv-0.8.22.data/scripts/uv' > "$UV.partial"
    chmod u+x "$UV.partial"
    mv "$UV.partial" "$UV"
  fi
  if [ ! -x "$PY" ] || ! "$PY" -c 'import sys; assert sys.version_info[:2]==(3,11)' >/dev/null 2>&1; then
      if [ -d "$ENV_DIR" ]; then mv "$ENV_DIR" "$ENV_DIR.old.$(date +%s)"; fi
      "$UV" venv --managed-python --python 3.11 "$ENV_DIR"
  fi
  "$UV" pip install --python "$PY" --require-hashes -r "$ROOT/requirements-mac.lock"
  "$PY" -c 'import whisper, torch, PIL, numpy, imageio_ffmpeg, bs4, yaml; print("FFmpeg",imageio_ffmpeg.get_ffmpeg_version())'
  printf '%s' "$HASH" > "$STAMP"
fi
if [ -z "${SSL_CERT_FILE:-}" ]; then
  SSL_CERT_FILE="$("$PY" -c 'import certifi;print(certifi.where())')"
  export SSL_CERT_FILE
fi
"$PY" -u "$ROOT/versecut.py" "$@"
