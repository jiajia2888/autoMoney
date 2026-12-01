#!/usr/bin/env bash
# Build the Windows installer on macOS.
#   packaging/windows/build.sh 0.1.0 [update_url]
# Needs: build/cache from build/fetch.sh (official runtimes), Homebrew makensis,
# .local/release/signing.key, and the Whisper model in ~/.cache/whisper.
# Output: dist/autoMoney-Setup-<ver>.exe and dist/latest.json (signed manifest).
set -euo pipefail
VERSION="${1:?usage: build.sh <x.y.z> [update_url]}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BUILD_PYTHON="${AUTOMONEY_BUILD_PYTHON:-/opt/homebrew/bin/python3.12}"
"$BUILD_PYTHON" -c 'import sys; assert sys.version_info[:2] == (3, 12), "Packaging requires Python 3.12 to resolve Windows dependency markers"'
UPDATE_URL="${2:-https://yfz.operai.com.cn/app-updates/automoney/win32-x64/latest.json}"
CACHE="$ROOT/build/cache"
STAGE="$ROOT/build/win/stage"
DIST="$ROOT/dist"
MODEL="$HOME/.cache/whisper/ggml-large-v3-turbo-q5_0.bin"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "version must be x.y.z"; exit 1; }

echo "== stage $VERSION  update_url=$UPDATE_URL"
rm -rf "$STAGE" && mkdir -p "$STAGE"/{runtime/bin,runtime/node,runtime/models,fonts,licenses} "$DIST"

echo "== autoMoney.exe"
(cd "$ROOT/HzTechGoBackService" && CGO_ENABLED=0 GOOS=windows GOARCH=amd64 go build -trimpath \
  -ldflags "-s -w -X main.version=$VERSION -X automoney/configs.DefaultUpdateURL=$UPDATE_URL" -o "$STAGE/autoMoney.exe" .)

echo "== pages / scripts / vendor"
rsync -a --exclude '.DS_Store' "$ROOT/HxTechPages/" "$STAGE/pages/"
rsync -a --exclude '__pycache__' --exclude 'test_*.py' --exclude 'local_service.py' "$ROOT/scripts/" "$STAGE/scripts/"
mkdir -p "$STAGE/vendor"
rsync -a --exclude '__pycache__' --exclude 'cache' --exclude 'node_modules' "$ROOT/vendor/media-crawler/" "$STAGE/vendor/media-crawler/"

echo "== python 3.12 embeddable + Windows wheels"
PY="$STAGE/runtime/python"
mkdir -p "$PY" && unzip -q "$CACHE/python-3.12.10-embed-amd64.zip" -d "$PY"
# The ._pth replaces sys.path: keep stdlib zip, site-packages, and the scripts dir
# (scripts import their siblings, which an embeddable Python would not add).
printf 'python312.zip\n.\nLib\\site-packages\n..\\..\\scripts\nimport site\n' > "$PY/python312._pth"
SITE="$PY/Lib/site-packages"
"$BUILD_PYTHON" -m pip install -q --no-index --find-links "$CACHE/wheels" --target "$SITE" \
  --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 --only-binary=:all: -r "$ROOT/packaging/windows/requirements-win.txt"
"$BUILD_PYTHON" -m pip install -q --no-index --find-links "$CACHE/wheels" --target "$SITE" --no-deps \
  --platform win_amd64 --python-version 3.12 --only-binary=:all: tos
# crcmod (tos dependency) has no Windows wheel; its pure-Python fallback is enough.
tmp="$(mktemp -d)"; tar -xzf "$CACHE/sdist/crcmod-1.7.tar.gz" -C "$tmp"; cp -R "$tmp/crcmod-1.7/python3/crcmod" "$SITE/"; rm -rf "$tmp"
cp "$ROOT/packaging/windows/sitecustomize.py" "$SITE/"
find "$SITE" -name '__pycache__' -prune -exec rm -rf {} +

echo "== ffmpeg / whisper / node / fonts / model"
tmp="$(mktemp -d)"
unzip -q -j "$CACHE/ffmpeg-release-essentials.zip" '*/bin/ffmpeg.exe' '*/bin/ffprobe.exe' -d "$STAGE/runtime/bin"
unzip -q -j -o "$CACHE/ffmpeg-release-essentials.zip" '*/LICENSE' -d "$tmp" && mv "$tmp/LICENSE" "$STAGE/licenses/ffmpeg-LICENSE.txt"
unzip -q -j "$CACHE/whisper-blas-bin-x64.zip" 'Release/whisper-cli.exe' 'Release/whisper.dll' 'Release/ggml*.dll' 'Release/libopenblas.dll' -d "$STAGE/runtime/bin"
unzip -q -j "$CACHE/node-v22.19.0-win-x64.zip" 'node-v22.19.0-win-x64/node.exe' 'node-v22.19.0-win-x64/LICENSE' -d "$tmp"
mv "$tmp/node.exe" "$STAGE/runtime/node/" && mv "$tmp/LICENSE" "$STAGE/licenses/node-LICENSE.txt"
rm -rf "$tmp"
cp "$CACHE/SourceHanSerifCN-Heavy.otf" "$CACHE/SourceHanSansCN-Bold.otf" "$STAGE/fonts/"
cp "$CACHE/SourceHanSerif-LICENSE.txt" "$CACHE/SourceHanSans-LICENSE.txt" "$STAGE/licenses/"
cp "$ROOT/vendor/media-crawler/LICENSE" "$STAGE/licenses/media-crawler-LICENSE.txt"
cp "$MODEL" "$STAGE/runtime/models/"
[ -d "$CACHE/workbuddy-win/node_modules/@tencent-ai/codebuddy-code" ] || { echo "run fetch.sh: missing WorkBuddy CLI"; exit 1; }
rsync -a "$CACHE/workbuddy-win/" "$STAGE/runtime/workbuddy/"
cp "$CACHE/workbuddy-win/node_modules/@tencent-ai/codebuddy-code/LICENSE.txt" "$STAGE/licenses/codebuddy-code-LICENSE.txt"

echo "== installer"
OUT="$DIST/autoMoney-Setup-$VERSION.exe"
LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8 makensis -V2 -DVERSION="$VERSION" -DSTAGE="$STAGE" -DOUTFILE="$OUT" "$ROOT/packaging/windows/autoMoney.nsi"

echo "== sign manifest"
NOTES="${NOTES:-autoMoney $VERSION}"
(cd "$ROOT/HzTechGoBackService" && go run ./tools/release -key "$ROOT/.local/release/signing.key" -installer "$OUT" -version "$VERSION" -notes "$NOTES" -out "$DIST/latest.json")
ls -la "$OUT" "$DIST/latest.json"
echo "update url baked in: $UPDATE_URL"
