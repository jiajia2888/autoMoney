#!/usr/bin/env bash
# Download the official Windows runtimes into build/cache (idempotent) and
# verify them against the publishers' checksums where published.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CACHE="$ROOT/build/cache"; mkdir -p "$CACHE/wheels" "$CACHE/sdist"; cd "$CACHE"
get(){ [ -s "$1" ] || { echo "GET $1"; curl -fL --retry 3 -o "$1.part" "$2" && mv "$1.part" "$1"; }; }
get python-3.12.10-embed-amd64.zip https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip
get node-v22.19.0-win-x64.zip https://nodejs.org/dist/v22.19.0/node-v22.19.0-win-x64.zip
get whisper-blas-bin-x64.zip https://github.com/ggml-org/whisper.cpp/releases/download/b5454/whisper-blas-bin-x64.zip
get ffmpeg-release-essentials.zip https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip
get SourceHanSerifCN-Heavy.otf https://github.com/adobe-fonts/source-han-serif/raw/release/SubsetOTF/CN/SourceHanSerifCN-Heavy.otf
get SourceHanSansCN-Bold.otf https://github.com/adobe-fonts/source-han-sans/raw/release/SubsetOTF/CN/SourceHanSansCN-Bold.otf
get SourceHanSerif-LICENSE.txt https://raw.githubusercontent.com/adobe-fonts/source-han-serif/release/LICENSE.txt
get SourceHanSans-LICENSE.txt https://raw.githubusercontent.com/adobe-fonts/source-han-sans/release/LICENSE.txt
check(){ [ "$(shasum -a 256 "$1" | awk '{print $1}')" = "$2" ] || { echo "CHECKSUM MISMATCH $1"; exit 1; }; }
check node-v22.19.0-win-x64.zip "$(curl -fsL https://nodejs.org/dist/v22.19.0/SHASUMS256.txt | awk '/node-v22.19.0-win-x64.zip/{print $1}')"
check ffmpeg-release-essentials.zip "$(curl -fsL https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip.sha256 | awk '{print $1}')"
check whisper-blas-bin-x64.zip b1158bd10edf92c9799149a6fc5d3e58da3f495241d6fb3423088130e88ffbf3
# Python wheels for Windows (cp312). pyexecjs/tos ship only as source: build pure wheels.
python3 -m pip wheel -q --no-deps -w wheels pyexecjs==1.5.1 "tos>=2.8,<3"
python3 -m pip download -q -d wheels --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 --only-binary=:all: --find-links wheels -r "$ROOT/packaging/windows/requirements-win.txt"
python3 -m pip download -q -d sdist --no-binary=:all: --no-deps crcmod==1.7
# Full WorkBuddy CLI (npm @tencent-ai/codebuddy-code). The WorkBuddy app's own Lite
# entry cannot read the desktop login, so autoMoney ships the full package.
rm -rf workbuddy-win && mkdir workbuddy-win
printf '{"name":"automoney-workbuddy-runtime","private":true}\n' > workbuddy-win/package.json
(cd workbuddy-win && npm install -q --no-audit --no-fund --ignore-scripts --os=win32 --cpu=x64 @tencent-ai/codebuddy-code@2.184.0)
test -d workbuddy-win/node_modules/@tencent-ai/sandbox-cli-win32-x64 || { echo "missing win32 sandbox-cli"; exit 1; }
echo FETCH-DONE
