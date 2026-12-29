#!/bin/sh
RES="$(cd "$(dirname "$0")" && pwd)"
DATA="$HOME/Library/Application Support/MovieDub"
mkdir -p "$DATA/bin"
export MOVIEDUB_HOME="$DATA" UV="$RES/uv" PATH="$DATA/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export UV_CACHE_DIR="$DATA/uv/cache" UV_PYTHON_INSTALL_DIR="$DATA/uv/python" UV_TOOL_DIR="$DATA/uv/tools"
export PYTHONDONTWRITEBYTECODE=1 UV_PYTHON_PREFERENCE=only-managed TORCH_HOME="$DATA/torch" HF_HOME="$DATA/huggingface"
[ -d "$DATA/uv/python" ] || osascript -e 'display notification "Getting ready for the first time. The window opens shortly." with title "Movie Dub"'
exec "$UV" run --script "$RES/app.py" >"$DATA/launch.log" 2>&1
