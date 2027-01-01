#!/usr/bin/env bash
# Build the launcher-support component: what turns a copy of the CX engine into
# the engine the EA app, the Rockstar Games Launcher, Ubisoft Connect and Nexon
# Plug run on (scripts/launcher-engine.sh). Nothing installed is touched.
#
#   winemac.so      the engine's Mac driver (scripts/build-engine.sh, with
#                   patches/engine/0007-remote-child-layers.patch): these launchers
#                   draw their browser UI from a GPU process into a window another
#                   process owns, which the driver now shows in the owner's window.
#   wineserver      the engine's server with patches/engine/0010-wineserver-fd-poll-guard.patch
#                   so unpolled pseudo-fd device probes never trip assert(poll_users[user] == fd).
#   winegstreamer/  64/32-bit winegstreamer.dll + winegstreamer.so linked against Soju's
#                   x86_64 GStreamer runtime (scripts/fetch-gstreamer.py) for game video & audio.
#   icu/            64/32-bit pure-PE icu.dll, icuuc.dll, icuin.dll + icudtl.dat from upstream
#                   Wine (wine-11.23) for Windows 10 1903+ / UE5 games that import icu.dll.
#   dxmt/           DXMT (d3d10core, d3d11, dxgi, winemetal) built from 3Shain/dxmt
#                   with patches/dxmt-cross-process-window.patch, so the GPU process may
#                   create a swapchain on that window.
#
# Needs the engine build tree from scripts/build-engine.sh ($WORK/sources/wine and
# $WORK/wine-build). Prints the manifest for resources/launcher-support.json.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${SOJU_BASE:-$HOME/.battlenet-macos}"
WORK="${WORK:-$BASE/build}"
WINE="$WORK/sources/wine"
VERSION="${1:-launcher-support-v7}"
OUT="${OUT:-$WORK/$VERSION}"
WINE_ICU_TAG="wine-11.23"
# DXMT master after v0.80: v0.80 lacks ID3D11DeviceContext1::SwapDeviceContextState, which the
# Rockstar Games Launcher calls at start.
DXMT_COMMIT="0df86108348bab2aaa5c4610a5eb63a9de9047ac"
# DXMT's toolchains (x86_64 LLVM 15 and the v8.16-3shain Wine tools), as scripts/build-steam-support.sh sets them up.
DXMT_TOOLCHAINS="${DXMT_TOOLCHAINS:-${SOJU_STEAM_BUILD:-$BASE/steam-build}/dxmt/toolchains}"
MESON="${MESON:-${SOJU_STEAM_BUILD:-$BASE/steam-build}/venv/bin/meson}"
LLVM_LICENSE_URL="https://raw.githubusercontent.com/llvm/llvm-project/llvmorg-15.0.7/llvm/LICENSE.TXT"
export PATH="/opt/homebrew/opt/bison/bin:/opt/homebrew/bin:$PATH"

[ -d "$WINE" ] && [ -f "$WORK/wine-build/Makefile" ] \
  || { echo "Engine build tree not found in $WORK; run scripts/build-engine.sh first" >&2; exit 1; }

grep -q WM_MACDRV_PLACE_REMOTE_LAYER "$WINE/dlls/winemac.drv/macdrv.h" \
  || { echo "The engine tree lacks patches/engine/0007-remote-child-layers.patch; rerun scripts/build-engine.sh" >&2; exit 1; }
if ! patch -p1 -R -s -f --dry-run -d "$WINE" < "$ROOT/patches/engine/0010-wineserver-fd-poll-guard.patch" >/dev/null 2>&1; then
  echo "==> Applying patches/engine/0010-wineserver-fd-poll-guard.patch" >&2
  patch -p1 -s -d "$WINE" < "$ROOT/patches/engine/0010-wineserver-fd-poll-guard.patch"
fi
if ! patch -p1 -R -s -f --dry-run -d "$WINE" < "$ROOT/patches/engine/0011-httpapi-initialize-and-cancel.patch" >/dev/null 2>&1; then
  echo "==> Applying patches/engine/0011-httpapi-initialize-and-cancel.patch" >&2
  patch -p1 -s -d "$WINE" < "$ROOT/patches/engine/0011-httpapi-initialize-and-cancel.patch"
fi

echo "==> Ensuring GStreamer runtime ($BASE/gstreamer)" >&2
GST=$(SOJU_BASE="$BASE" python3 "$ROOT/scripts/fetch-gstreamer.py")
GST_LINK="$WORK/gst-link"
rm -rf "$GST_LINK"; mkdir -p "$GST_LINK"
for pair in \
  "libgstreamer-1.0.dylib:libgstreamer-1.0.0.dylib" \
  "libgstbase-1.0.dylib:libgstbase-1.0.0.dylib" \
  "libgstvideo-1.0.dylib:libgstvideo-1.0.0.dylib" \
  "libgstaudio-1.0.dylib:libgstaudio-1.0.0.dylib" \
  "libgsttag-1.0.dylib:libgsttag-1.0.0.dylib" \
  "libgstapp-1.0.dylib:libgstapp-1.0.0.dylib" \
  "libgobject-2.0.dylib:libgobject-2.0.0.dylib" \
  "libglib-2.0.dylib:libglib-2.0.0.dylib" \
  "libintl.dylib:libintl.8.dylib"; do
  ln -sf "$GST/lib/${pair#*:}" "$GST_LINK/${pair%%:*}"
done
GST_CFLAGS="$(pkg-config --cflags gstreamer-1.0 gstreamer-video-1.0 gstreamer-audio-1.0 gstreamer-tag-1.0)"
GST_LIBS="-L$GST_LINK -lgstvideo-1.0 -lgstaudio-1.0 -lgsttag-1.0 -lgstbase-1.0 -lgstreamer-1.0 -lgobject-2.0 -lglib-2.0 -lintl"

if ! grep -q '^dlls/winegstreamer/winegstreamer\.so:' "$WORK/wine-build/Makefile" 2>/dev/null; then
  echo "==> Enabling winegstreamer in $WORK/wine-build" >&2
  DEPS="$WORK/deps"
  ( cd "$WORK/wine-build" && arch -x86_64 "$WINE/configure" \
      --enable-archs=i386,x86_64 --without-x --disable-tests \
      FREETYPE_CFLAGS="-I$DEPS/include/freetype2" FREETYPE_LIBS="-L$DEPS/lib -lfreetype" \
      GNUTLS_CFLAGS="-I/opt/homebrew/include" GNUTLS_LIBS="-L$DEPS/lib -lgnutls" \
      INOTIFY_CFLAGS="-I$ROOT/third_party/libinotify-kqueue" INOTIFY_LIBS="-L$DEPS/lib -linotify" \
      GSTREAMER_CFLAGS="$GST_CFLAGS" GSTREAMER_LIBS="$GST_LIBS" \
      LDFLAGS="-L$DEPS/lib" CC="clang -arch x86_64" CXX="clang++ -arch x86_64" \
    && sed -i '' 's|#define SONAME_LIBGNUTLS.*|#define SONAME_LIBGNUTLS "libgnutls.30.dylib"|' include/config.h ) >&2
fi

echo "==> Building winemac.so, wineserver, httpapi and winegstreamer" >&2
JOBS="$(sysctl -n hw.ncpu)"
( cd "$WORK/wine-build" && arch -x86_64 make -j"$JOBS" \
    GSTREAMER_CFLAGS="$GST_CFLAGS" GSTREAMER_LIBS="$GST_LIBS" \
    dlls/winemac.drv/winemac.so \
    server/wineserver \
    dlls/httpapi/x86_64-windows/httpapi.dll \
    dlls/httpapi/i386-windows/httpapi.dll \
    dlls/winegstreamer/winegstreamer.so \
    dlls/winegstreamer/x86_64-windows/winegstreamer.dll \
    dlls/winegstreamer/i386-windows/winegstreamer.dll ) >&2

echo "==> DXMT $DXMT_COMMIT" >&2
DX="$WORK/dxmt-${DXMT_COMMIT:0:10}"
if [ ! -d "$DX/.git" ]; then
  git init -q "$DX" && git -C "$DX" remote add origin https://github.com/3Shain/dxmt.git
  git -C "$DX" fetch -q --depth 1 origin "$DXMT_COMMIT" && git -C "$DX" checkout -q FETCH_HEAD
  git -C "$DX" submodule update --init --depth 1 include/native/directx
fi
[ "$(git -C "$DX" rev-parse HEAD)" = "$DXMT_COMMIT" ] || { echo "DXMT checkout is not $DXMT_COMMIT" >&2; exit 1; }
git -C "$DX" apply --reverse --check "$ROOT/patches/dxmt-cross-process-window.patch" 2>/dev/null \
  || git -C "$DX" apply "$ROOT/patches/dxmt-cross-process-window.patch"
if [ ! -f "$DX/install64/x86_64-unix/winemetal.so" ] || [ ! -d "$DX/install32/i386-windows" ]; then
  [ -x "$MESON" ] && [ -d "$DXMT_TOOLCHAINS/llvm" ] && [ -d "$DXMT_TOOLCHAINS/wine" ] \
    || { echo "DXMT toolchains not found ($DXMT_TOOLCHAINS); run scripts/build-steam-support.sh first" >&2; exit 1; }
  mkdir -p "$DX/toolchains"; ln -sfn "$DXMT_TOOLCHAINS/llvm" "$DX/toolchains/llvm"; ln -sfn "$DXMT_TOOLCHAINS/wine" "$DX/toolchains/wine"
  ( cd "$DX" && export MACOSX_DEPLOYMENT_TARGET=14.0 \
    && { [ -f build64/build.ninja ] || "$MESON" setup --cross-file build-win64.txt -Dnative_llvm_path=toolchains/llvm \
           -Dwine_install_path=toolchains/wine build64 --buildtype release --prefix "$DX/install64" --strip; } \
    && "$MESON" compile -C build64 && "$MESON" install -C build64 \
    && { [ -f build32/build.ninja ] || "$MESON" setup --cross-file build-win32.txt -Dwine_install_path=toolchains/wine \
           build32 --buildtype release --prefix "$DX/install32" --strip; } \
    && "$MESON" compile -C build32 && "$MESON" install -C build32 ) >&2
fi

echo "==> Wine ICU ($WINE_ICU_TAG)" >&2
WINE_ICU="$WORK/wine-icu"
if [ ! -d "$WINE_ICU/.git" ]; then
  git clone --depth 1 --branch "$WINE_ICU_TAG" https://github.com/wine-mirror/wine.git "$WINE_ICU" >&2
fi
mkdir -p "$WORK/wine-icu-build"
if [ ! -f "$WORK/wine-icu-build/Makefile" ]; then
  ( cd "$WORK/wine-icu-build" && arch -x86_64 "$WINE_ICU/configure" \
      --enable-archs=i386,x86_64 --without-x --without-freetype --without-gnutls \
      --without-vulkan --without-gstreamer --disable-tests \
      CC="clang -arch x86_64" CXX="clang++ -arch x86_64" \
      CFLAGS="-O2 -Wno-error -mmacosx-version-min=14.0" \
      CXXFLAGS="-O2 -Wno-error -mmacosx-version-min=14.0" ) >&2
fi
( cd "$WORK/wine-icu-build" && arch -x86_64 make -j"$JOBS" \
    dlls/icu/x86_64-windows/icu.dll dlls/icu/i386-windows/icu.dll \
    dlls/icuuc/x86_64-windows/icuuc.dll dlls/icuuc/i386-windows/icuuc.dll \
    dlls/icuin/x86_64-windows/icuin.dll dlls/icuin/i386-windows/icuin.dll ) >&2

rm -rf "$OUT"
mkdir -p "$OUT/dxmt/x86_64-windows" "$OUT/dxmt/i386-windows" "$OUT/dxmt/x86_64-unix" \
         "$OUT/winegstreamer/x86_64-unix" "$OUT/winegstreamer/x86_64-windows" "$OUT/winegstreamer/i386-windows" \
         "$OUT/httpapi/x86_64-windows" "$OUT/httpapi/i386-windows" \
         "$OUT/icu/x86_64-windows" "$OUT/icu/i386-windows" \
         "$OUT/licenses"
x86_64-w64-mingw32-strip --strip-unneeded -o "$OUT/httpapi/x86_64-windows/httpapi.dll" "$WORK/wine-build/dlls/httpapi/x86_64-windows/httpapi.dll"
i686-w64-mingw32-strip --strip-unneeded -o "$OUT/httpapi/i386-windows/httpapi.dll" "$WORK/wine-build/dlls/httpapi/i386-windows/httpapi.dll"
for dll in icu icuuc icuin; do
  x86_64-w64-mingw32-strip --strip-unneeded -o "$OUT/icu/x86_64-windows/$dll.dll" "$WORK/wine-icu-build/dlls/$dll/x86_64-windows/$dll.dll"
  i686-w64-mingw32-strip --strip-unneeded -o "$OUT/icu/i386-windows/$dll.dll" "$WORK/wine-icu-build/dlls/$dll/i386-windows/$dll.dll"
done
cp "$WINE_ICU/nls/icudtl.dat" "$OUT/icu/icudtl.dat"
for f in d3d10core d3d11 dxgi winemetal; do
  cp "$(find "$DX/install64" -name "$f.dll" | head -1)" "$OUT/dxmt/x86_64-windows/"
  cp "$(find "$DX/install32" -name "$f.dll" | head -1)" "$OUT/dxmt/i386-windows/"
done
cp "$(find "$DX/install64" -name winemetal.so | head -1)" "$OUT/dxmt/x86_64-unix/"
cp "$WORK/wine-build/dlls/winemac.drv/winemac.so" "$OUT/winemac.so"

cp "$WORK/wine-build/server/wineserver" "$OUT/wineserver"
chmod +x "$OUT/wineserver"
install_name_tool -add_rpath "@loader_path/../lib" "$OUT/wineserver" 2>/dev/null || true
install_name_tool -change libinotify.dylib @rpath/libinotify.0.dylib "$OUT/wineserver" 2>/dev/null || true
cat > "$WORK/launcher-ent.plist" <<'PL'
<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>com.apple.security.cs.allow-unsigned-executable-memory</key><true/>
<key>com.apple.security.cs.disable-executable-page-protection</key><true/>
<key>com.apple.security.cs.disable-library-validation</key><true/>
<key>com.apple.security.cs.allow-jit</key><true/>
</dict></plist>
PL
codesign -f -s - --entitlements "$WORK/launcher-ent.plist" "$OUT/wineserver" >/dev/null
otool -L "$OUT/wineserver" | grep -qF '@rpath/libinotify.0.dylib'

cp "$WORK/wine-build/dlls/winegstreamer/winegstreamer.so" "$OUT/winegstreamer/x86_64-unix/winegstreamer.so"
cp "$WORK/wine-build/dlls/winegstreamer/x86_64-windows/winegstreamer.dll" "$OUT/winegstreamer/x86_64-windows/winegstreamer.dll"
cp "$WORK/wine-build/dlls/winegstreamer/i386-windows/winegstreamer.dll" "$OUT/winegstreamer/i386-windows/winegstreamer.dll"
codesign -f -s - "$OUT/winegstreamer/x86_64-unix/winegstreamer.so" "$OUT/winemac.so" "$OUT/dxmt/x86_64-unix/winemetal.so" >/dev/null
if otool -L "$OUT/winegstreamer/x86_64-unix/winegstreamer.so" | grep -E '/opt/homebrew|gst-link'; then
  echo "winegstreamer.so carries a build-machine path instead of @rpath" >&2
  exit 1
fi

cp "$WINE/COPYING.LIB" "$OUT/licenses/Wine-LGPL.txt"
cp "$WINE_ICU/libs/icucommon/LICENSE" "$OUT/licenses/Unicode-ICU.txt"
cp "$DX/LICENSE" "$OUT/licenses/DXMT.txt"
curl -fsSL "$LLVM_LICENSE_URL" -o "$OUT/licenses/LLVM.txt"
WINE_ICU_REV="$(git -C "$WINE_ICU" rev-parse HEAD)"
cat > "$OUT/SOURCES.txt" <<EOF
winemac.so, wineserver, httpapi/, winegstreamer/: Wine from CodeWeavers' crossover-sources-26.3.0.tar.gz
  with the patches scripts/build-engine.sh, patches/engine/0010-wineserver-fd-poll-guard.patch and
  patches/engine/0011-httpapi-initialize-and-cancel.patch apply (https://github.com/BCD1210/soju).
  Built by scripts/build-launcher-support.sh.
icu/: Wine $WINE_ICU_TAG ($WINE_ICU_REV), https://gitlab.winehq.org/wine/wine,
  dlls/{icu,icuuc,icuin}, libs/{icucommon,icui18n} and nls/icudtl.dat (LGPL-2.1-or-later and Unicode-3.0).
dxmt/: DXMT, https://github.com/3Shain/dxmt at $DXMT_COMMIT, with
  patches/dxmt-cross-process-window.patch. LLVM 15.0.7 is linked into winemetal.so.
EOF

echo "==> Packing" >&2
ARCHIVE="$WORK/soju-$VERSION.tar.gz"
( cd "$OUT" && COPYFILE_DISABLE=1 tar --uid 0 --gid 0 -czf "$ARCHIVE" \
    SOURCES.txt winemac.so wineserver httpapi winegstreamer icu licenses dxmt )
python3 - "$OUT" "$ARCHIVE" "$VERSION" <<'PY'
import hashlib, json, pathlib, sys
out, archive, version = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
files = {str(p.relative_to(out)): sha(p) for p in sorted(out.rglob("*")) if p.is_file()}
print(json.dumps({"version": version,
                  "url": "https://github.com/BCD1210/soju/releases/download/%s/%s" % (version, archive.name),
                  "sha256": sha(archive),
                  "files": files,
                  "notes": "Mac driver (0007-remote-child-layers.patch), wineserver (0010-wineserver-fd-poll-guard.patch), winegstreamer (64/32-bit), Windows ICU (64/32-bit icu/icuuc/icuin.dll + icudtl.dat) and DXMT for Steam GPTK, EA app, Rockstar Games Launcher, Ubisoft Connect and Nexon Plug. Built by scripts/build-launcher-support.sh."}, indent=2))
PY
