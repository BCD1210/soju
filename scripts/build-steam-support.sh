#!/usr/bin/env bash
# Build redistribution-safe Steam components without touching installed Wine or bottles.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="${SOJU_STEAM_BUILD:-$HOME/.battlenet-macos/steam-build}"
export PATH="/opt/homebrew/opt/bison/bin:/opt/homebrew/opt/flex/bin:/opt/homebrew/bin:$PATH"
JOBS="${SOJU_BUILD_JOBS:-8}"
mkdir -p "$BUILD"
cd "$BUILD"
# Download $1 to $2 (kept between runs) and use it only when its SHA-256 is $3.
fetch_checked(){   # url, dest, sha256
  local got
  if [ ! -f "$2" ]; then
    curl -fL --retry 3 "$1" -o "$2.part" || { rm -f "$2.part"; echo "Download failed: $1" >&2; return 1; }
    mv -f "$2.part" "$2"
  fi
  got=$(shasum -a 256 "$2" | awk '{print $1}')
  if [ "$got" != "$3" ]; then
    rm -f "$2"
    printf 'Checksum mismatch for %s\n  expected %s\n  got      %s\n' "$1" "$3" "$got" >&2
    return 1
  fi
}
clone(){
  if [ "${SOJU_SOURCE_ARCHIVE:-0}" = 1 ]; then [ -d "$2" ] || { echo "Extract $2 from the source release first"; exit 1; }
  else [ -d "$2/.git" ] || git clone --depth 1 --branch "$3" "$1" "$2"; fi
}
clone https://github.com/notpop/dxmt.git dxmt debug/present-path-tracing
if [ "${SOJU_SOURCE_ARCHIVE:-0}" != 1 ]; then
  # The pinned commit by name: the shallow clone only has the branch tip, which moves when the fork is pushed to.
  git -C dxmt cat-file -e 924a607e3eee06fad5be6f176d8510bb08bc418d 2>/dev/null || git -C dxmt fetch -q --depth 1 origin 924a607e3eee06fad5be6f176d8510bb08bc418d
  git -C dxmt checkout --detach 924a607e3eee06fad5be6f176d8510bb08bc418d
  git -C dxmt submodule update --init --recursive
fi
clone https://github.com/llvm/llvm-project.git llvm-project llvmorg-15.0.7
clone https://github.com/wine-mirror/wine.git wine wine-11.0
clone https://github.com/wine-mirror/wine.git wine-icu wine-11.23
apply_once(){
  git -C "$1" apply --reverse --check "$2" 2>/dev/null || git -C "$1" apply "$2"
}
apply_once wine "$ROOT/patches/steam-winemac.patch"
apply_once wine "$ROOT/patches/steam-precise-scrolling.patch"
# Surround audio on stereo Macs and short dropouts at 48 kHz (#93).
apply_once wine "$ROOT/patches/steam-wine-audio.patch"
# 32-bit games: return to 32-bit code with lretq under Rosetta 2 (CrossOver hack 20760), and accept the
# low fullscreen modes macOS does not mark "safe" (CrossOver hack 18576); GoldSrc games crashed or stayed black (#153).
apply_once wine "$ROOT/patches/wow64cpu-rosetta2-far-jump.patch"
apply_once wine "$ROOT/patches/winemac-unsafe-display-modes.patch"
# 32-bit OpenGL games: queue immediate-mode calls and cross to 64-bit code once per batch (#153).
apply_once wine "$ROOT/patches/opengl32-wow64-batch.patch"
# Prefix init crash when getaddrinfo() returns a NULL ai_canonname (Wine 11.1 fix, #285).
apply_once wine "$ROOT/patches/wineboot-null-canonname.patch"
apply_once wine "$ROOT/patches/steam-mouse-in-pointer.patch"
apply_once wine "$ROOT/patches/steam-wineserver-priority.patch"
apply_once dxmt "$ROOT/patches/steam-dxmt-build.patch"
apply_once dxmt "$ROOT/patches/dxmt-max-tess-factor.patch"
apply_once dxmt "$ROOT/patches/dxmt-nonfatal-pure-virtual.patch"
export MACOSX_DEPLOYMENT_TARGET=26.0
[ -x venv/bin/meson ] || { python3 -m venv venv; venv/bin/pip install 'meson==1.10.2'; }
mkdir -p dxmt/toolchains/wine
if [ ! -x dxmt/toolchains/wine/bin/winebuild ]; then
  # GitHub records no digest for this asset; the SHA-256 is the archive used for steam-support-v2.
  fetch_checked https://github.com/3Shain/wine/releases/download/v8.16-3shain/wine.tar.gz wine-toolchain.tar.gz \
    289c7f19e270a3d3d0a6fdb07691b176c70a0795f6811e5255cba82425de4f10
  tar -xzf wine-toolchain.tar.gz -C dxmt/toolchains/wine
fi
if [ ! -f dxmt/toolchains/llvm/lib/libLLVMCore.a ]; then
  cmake -G Ninja -S llvm-project/llvm -B llvm-build \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_OSX_ARCHITECTURES=x86_64 -DCMAKE_OSX_DEPLOYMENT_TARGET=14.0 \
    -DLLVM_ENABLE_PROJECTS='' -DLLVM_TARGETS_TO_BUILD='X86;AArch64' \
    -DLLVM_BUILD_TOOLS=OFF -DLLVM_BUILD_EXAMPLES=OFF -DLLVM_INCLUDE_TESTS=OFF \
    -DLLVM_INCLUDE_EXAMPLES=OFF -DLLVM_ENABLE_RTTI=ON \
    -DLLVM_ENABLE_ZSTD=OFF -DLLVM_ENABLE_ZLIB=OFF -DLLVM_ENABLE_LIBXML2=OFF \
    -DCMAKE_INSTALL_PREFIX="$BUILD/dxmt/toolchains/llvm"
  cmake --build llvm-build --parallel "$JOBS"
  cmake --install llvm-build
fi
cd dxmt
[ -f build/build.ninja ] || ../venv/bin/meson setup build --cross-file build-win64.txt \
  -Dnative_llvm_path=toolchains/llvm -Dwine_install_path=toolchains/wine --buildtype release
../venv/bin/meson compile -C build -j "$JOBS"
cd ../wine
mkdir -p build
cd build
[ -f Makefile ] || arch -x86_64 ../configure --enable-win64 --disable-tests --without-freetype \
  CC='clang -arch x86_64' CXX='clang++ -arch x86_64' \
  CFLAGS='-fvisibility=default -O2 -Wno-error -mmacosx-version-min=14.0' \
  CXXFLAGS='-fvisibility=default -O2 -Wno-error -mmacosx-version-min=14.0'
arch -x86_64 make -j"$JOBS" dlls/winemac.drv/winemac.so dlls/winecoreaudio.drv/winecoreaudio.so \
  dlls/mmdevapi/x86_64-windows/mmdevapi.dll dlls/wow64cpu/x86_64-windows/wow64cpu.dll \
  programs/wineboot/x86_64-windows/wineboot.exe
# The 32-bit opengl32.dll needs an i386 PE build, which the directory above (64-bit only) does not have.
# A second build directory makes it and the Unix side that replays its batches.
mkdir -p ../build-wow64
cd ../build-wow64
[ -f Makefile ] || arch -x86_64 ../configure --enable-archs=i386,x86_64 --disable-tests --without-freetype \
  CFLAGS='-fvisibility=default -O2 -Wno-error -mmacosx-version-min=14.0'
arch -x86_64 make -j"$JOBS" dlls/opengl32/i386-windows/opengl32.dll dlls/opengl32/opengl32.so
# win32u loads the private runtime's FreeType and MoltenVK. Keep Wine's default symbol visibility.
mkdir -p ../build-win32u
cd ../build-win32u
FREETYPE=$(brew --prefix --installed freetype)
[ -f Makefile ] || arch -x86_64 ../configure --enable-win64 --with-freetype --with-vulkan --without-fontconfig --without-x \
  CC='clang -arch x86_64' CXX='clang++ -arch x86_64' \
  FREETYPE_CFLAGS="-I$FREETYPE/include/freetype2" ac_cv_lib_soname_freetype=libfreetype.6.dylib \
  ac_cv_lib_soname_vulkan=libMoltenVK.dylib LDFLAGS='-Wl,-rpath,@loader_path/../../' \
  CFLAGS='-O2 -Wno-error -mmacosx-version-min=14.0'
arch -x86_64 make -j"$JOBS" dlls/win32u/win32u.so
cd "$BUILD/wine-icu"
mkdir -p build
cd build
[ -f Makefile ] || arch -x86_64 ../configure --enable-archs=i386,x86_64 --without-x --without-freetype \
  --without-gnutls --without-vulkan --without-gstreamer --disable-tests \
  CC='clang -arch x86_64' CXX='clang++ -arch x86_64' \
  CFLAGS='-O2 -Wno-error -mmacosx-version-min=14.0' \
  CXXFLAGS='-O2 -Wno-error -mmacosx-version-min=14.0'
arch -x86_64 make -j"$JOBS" \
  dlls/icu/x86_64-windows/icu.dll dlls/icu/i386-windows/icu.dll \
  dlls/icuuc/x86_64-windows/icuuc.dll dlls/icuuc/i386-windows/icuuc.dll \
  dlls/icuin/x86_64-windows/icuin.dll dlls/icuin/i386-windows/icuin.dll
cd "$BUILD"
mkdir -p output/dxmt-x64 output/icu/x86_64-windows output/icu/i386-windows output/licenses
# Build the server against the same libinotify as the pinned Steam runtime.
# A separate configure keeps directory notifications even with a cached DLL build.
SOJU_BASE="$BUILD" python3 "$ROOT/scripts/fetch-steam-wine.py"
mkdir -p wine/build-server
(
  cd wine/build-server
  export MACOSX_DEPLOYMENT_TARGET=14.0
  [ -f Makefile ] || arch -x86_64 ../configure --enable-win64 --disable-tests --without-freetype \
    --without-x --with-inotify --without-vulkan --without-gstreamer --without-ffmpeg --without-sane \
    CC='clang -arch x86_64' CXX='clang++ -arch x86_64' \
    CFLAGS='-fvisibility=default -O2 -Wno-error -mmacosx-version-min=14.0 -arch x86_64' \
    CPPFLAGS="-I$ROOT/third_party/libinotify-kqueue" \
    LDFLAGS="-arch x86_64 -L$BUILD/steam-wine/lib -Wl,-rpath,@executable_path/../lib -Wl,-headerpad_max_install_names"
  arch -x86_64 make -j"$JOBS" server/wineserver
)
strip -x -o output/wineserver wine/build-server/server/wineserver
install_name_tool -change libinotify.dylib @rpath/libinotify.0.dylib output/wineserver
otool -L output/wineserver | grep -F '@rpath/libinotify.0.dylib'
codesign --force --sign - --identifier org.winehq.wineserver --timestamp=none output/wineserver
for dll in d3d11 dxgi d3d10core winemetal; do
  f=$(find dxmt/build -name "$dll.dll" -type f | head -1)
  [ -n "$f" ]; cp "$f" "output/dxmt-x64/$dll.dll"
done
cp dxmt/build/src/winemetal/unix/winemetal.so output/dxmt-x64/
cp wine/build/dlls/winemac.drv/winemac.so output/winemac-patched.so
cp wine/build-win32u/dlls/win32u/win32u.so output/win32u-patched.so
codesign --force --sign - output/win32u-patched.so
cp wine/build/dlls/winecoreaudio.drv/winecoreaudio.so output/winecoreaudio-patched.so
x86_64-w64-mingw32-strip -o output/mmdevapi-x64.dll wine/build/dlls/mmdevapi/x86_64-windows/mmdevapi.dll
x86_64-w64-mingw32-strip -o output/wow64cpu-x64.dll wine/build/dlls/wow64cpu/x86_64-windows/wow64cpu.dll
x86_64-w64-mingw32-strip -o output/wineboot-x64.exe wine/build/programs/wineboot/x86_64-windows/wineboot.exe
i686-w64-mingw32-strip -o output/opengl32-i386.dll wine/build-wow64/dlls/opengl32/i386-windows/opengl32.dll
cp wine/build-wow64/dlls/opengl32/opengl32.so output/opengl32-unix.so
for dll in icu icuuc icuin; do
  x86_64-w64-mingw32-strip --strip-unneeded -o "output/icu/x86_64-windows/$dll.dll" "wine-icu/build/dlls/$dll/x86_64-windows/$dll.dll"
  i686-w64-mingw32-strip --strip-unneeded -o "output/icu/i386-windows/$dll.dll" "wine-icu/build/dlls/$dll/i386-windows/$dll.dll"
done
cp wine-icu/nls/icudtl.dat output/icu/icudtl.dat
x86_64-w64-mingw32-gcc -O2 -Wall -municode -DUNICODE -D_UNICODE \
  -o output/steamwebhelper-wrapper.exe "$ROOT/third_party/steam-on-m1-wine/steamwebhelper-wrapper.c" -static -lshell32 -mwindows
cp "$ROOT/third_party/steam-on-m1-wine/LICENSE" output/licenses/wrapper-MIT.txt
cp wine/COPYING.LIB output/licenses/Wine-LGPL.txt
cp wine-icu/libs/icucommon/LICENSE output/licenses/Unicode-ICU.txt
cp dxmt/LICENSE output/licenses/DXMT-MIT.txt
cp llvm-project/llvm/LICENSE.TXT output/licenses/LLVM.txt
cp dxmt/include/native/directx/COPYING.MinGW-w64.txt output/licenses/DirectX-headers.txt
if [ "${SOJU_SOURCE_ARCHIVE:-0}" = 1 ]; then
  cp SOURCE-REVISIONS.txt output/SOURCES.txt
else
  {
    printf 'DXMT: '; git -C dxmt rev-parse HEAD
    printf 'Wine: '; git -C wine rev-parse HEAD
    printf 'Wine ICU: '; git -C wine-icu rev-parse HEAD
    printf 'LLVM: '; git -C llvm-project rev-parse HEAD
    printf 'Soju scripts and patches: '; git -C "$ROOT" rev-parse HEAD
  } > output/SOURCES.txt
fi
printf 'Artifacts: %s/output\n' "$BUILD"
