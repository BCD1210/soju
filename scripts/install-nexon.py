#!/usr/bin/env python3
"""Unattended installer for Nexon Plug and Nexon Game Manager (NGM) in a Wine prefix.

Fetches official Nexon packages over HTTPS from platform.nexon.com:
  - Nexon Plug client archive (NexonPlug.nfo -> 65538.z00) -> C:\\Nexon\\NexonPlug
  - Nexon MTK runtime libraries (MTKLibraries.zip) -> C:\\ProgramData\\Nexon\\MTKLibraries
  - NGM 32/64-bit binaries & NexonLauncher helpers (NGMUpdateInfo.json) -> C:\\ProgramData\\Nexon\\NGM
  - Korean/English/Japanese NGM UI resources & NEXON Lv1 Gothic font (NGMResourceInfo.json)

Also configures:
  - Absolute dosdevices/c: symlink so NGM disk-space checks never report 0 bytes
  - HKLM\\SYSTEM\\CurrentControlSet\\Services\\Nexon Launcher Start=4 (avoids 40 s auto-start timeout;
    NexonPlug and NGM spawn NexonLauncher64.exe on demand in ~7 s)
  - URL protocol handlers inside Wine (ngm://, ngmj://, nexonplug://) and IE11 WebBrowser emulation
  - Korean FontSubstitutes (Gulim, Dotum, Batang, Malgun Gothic -> AppleGothic / NEXON Lv1 Gothic)
  - Native d3dcompiler_47 override for EA SPORTS FC ONLINE (fczf.exe / fifazf.exe)
"""
import gzip
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

NEXON_CDN = "https://platform.nexon.com"
PLUG_NFO_URL = f"{NEXON_CDN}/NexonPlug/Install/InstallData/NexonPlug.nfo"
PLUG_FALLBACK_ARCHIVE = "65538.z00"
MTK_ZIP_URL = f"{NEXON_CDN}/NexonPlug/MTKLibraries.zip"
NGM_UPDATE_URL = f"{NEXON_CDN}/NGM/Json/NGMUpdateInfo.json"
NGM_RESOURCE_URL = f"{NEXON_CDN}/NGM/Json/NGMResourceInfo.json"
NEXON_FONT_URL = f"{NEXON_CDN}/NGM/Bin/NEXONLv1GothicRegular.ttf.gz"
APPLE_GOTHIC = Path("/System/Library/Fonts/Supplemental/AppleGothic.ttf")


def _https_url(url: str) -> str:
    url = url.strip()
    if url.startswith("http://platform.nexon.com/"):
        url = "https://" + url[len("http://"):]
    if not url.startswith("https://platform.nexon.com/"):
        raise ValueError(f"Refusing non-Nexon URL: {url}")
    return url


def _fetch(url: str, timeout: int = 120) -> bytes:
    safe_url = _https_url(url)
    req = urllib.request.Request(safe_url, headers={"User-Agent": "NexonPlugInstaller/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _safe_join(root: Path, raw_rel: str) -> Path:
    parts = [p for p in raw_rel.replace("\\", "/").split("/") if p and p != "."]
    if not parts or any(p == ".." or ":" in p for p in parts):
        raise ValueError(f"Unsafe archive path: {raw_rel}")
    dest = (root / Path(*parts)).resolve()
    root_resolved = root.resolve()
    if dest != root_resolved and not str(dest).startswith(str(root_resolved) + os.sep):
        raise ValueError(f"Path escapes target directory: {raw_rel}")
    return dest


def _extract_zip_bytes(payload: bytes, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        for info in zf.infolist():
            if info.is_dir() or info.filename.endswith(("/", "\\")):
                continue
            dest = _safe_join(target_dir, info.filename)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(info))


def _plug_archive_name() -> str:
    try:
        nfo = _fetch(PLUG_NFO_URL, timeout=20).decode("utf-8", "replace")
        match = re.search(r'"([A-Za-z0-9_.-]+\.z00)"', nfo)
        if match:
            return match.group(1)
    except Exception:
        pass
    return PLUG_FALLBACK_ARCHIVE


def fix_dosdevices_c(prefix: Path) -> None:
    c_link = prefix / "dosdevices/c:"
    drive_c = (prefix / "drive_c").resolve()
    if c_link.is_symlink() and os.readlink(c_link) != str(drive_c):
        c_link.unlink()
        c_link.symlink_to(drive_c)


def install_files(prefix: Path) -> None:
    drive_c = prefix / "drive_c"
    plug_dir = drive_c / "Nexon/NexonPlug"
    nexon_data = drive_c / "ProgramData/Nexon"
    ngm_dir = nexon_data / "NGM"
    mtk_dir = nexon_data / "MTKLibraries"
    fonts_dir = drive_c / "windows/Fonts"
    for d in (plug_dir, ngm_dir, mtk_dir, fonts_dir):
        d.mkdir(parents=True, exist_ok=True)

    archive = _plug_archive_name()
    print(f"==> Downloading Nexon Plug ({archive})…", flush=True)
    _extract_zip_bytes(_fetch(f"{NEXON_CDN}/NexonPlug/Install/InstallData/{archive}", timeout=300), plug_dir)

    print("==> Downloading Nexon runtime libraries…", flush=True)
    _extract_zip_bytes(_fetch(MTK_ZIP_URL, timeout=120), mtk_dir)

    print("==> Downloading Nexon Game Manager (NGM 32/64-bit)…", flush=True)
    manifest = json.loads(_fetch(NGM_UPDATE_URL, timeout=30).decode("utf-8-sig"))
    for section in ("NGM_update_list", "NGM64_update_list", "NGM_Service_32", "NGM_Service_64"):
        for item in manifest.get(section, []):
            raw_name = item["name"]
            url = item["url"]
            if raw_name.startswith("$NexonRoot$\\"):
                dest = _safe_join(nexon_data, raw_name[len("$NexonRoot$\\"):])
            else:
                dest = _safe_join(ngm_dir, raw_name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = _fetch(url, timeout=120)
            if url.lower().endswith(".gz"):
                data = gzip.decompress(data)
            dest.write_bytes(data)

    resources = json.loads(_fetch(NGM_RESOURCE_URL, timeout=30).decode("utf-8-sig")).get("NGMResource_info", {})
    for locale in ("ko-KR", "en-US", "ja-JP"):
        entry = resources.get(locale)
        if not entry or not entry.get("url"):
            continue
        dll = gzip.decompress(_fetch(entry["url"], timeout=60))
        _safe_join(ngm_dir, f"NGMResource_{locale}.dll").write_bytes(dll)
        if locale == "ko-KR":
            _safe_join(ngm_dir, "NGMResource.dll").write_bytes(dll)

    try:
        font_bytes = gzip.decompress(_fetch(NEXON_FONT_URL, timeout=60))
        (fonts_dir / "NEXONLv1GothicRegular.ttf").write_bytes(font_bytes)
    except Exception:
        pass

    if APPLE_GOTHIC.is_file():
        target = fonts_dir / "AppleGothic.ttf"
        if not target.exists():
            try:
                target.symlink_to(APPLE_GOTHIC)
            except OSError:
                pass


REGISTRY_CONTENT = r"""Windows Registry Editor Version 5.00

[HKEY_LOCAL_MACHINE\Software\Nexon\Shared]
"Region"=dword:00000001

[HKEY_LOCAL_MACHINE\Software\Wow6432Node\Nexon\Shared]
"Region"=dword:00000001

[HKEY_LOCAL_MACHINE\Software\Nexon\NexonPlug]
"RootPath"="C:\\Nexon\\NexonPlug"
"Executable"="C:\\Nexon\\NexonPlug\\NexonPlug.exe"

[HKEY_LOCAL_MACHINE\Software\Wow6432Node\Nexon\NexonPlug]
"RootPath"="C:\\Nexon\\NexonPlug"
"Executable"="C:\\Nexon\\NexonPlug\\NexonPlug.exe"

[HKEY_LOCAL_MACHINE\Software\Classes\nexonplug]
@="URL:nexonplug protocol"
"URL Protocol"=""

[HKEY_LOCAL_MACHINE\Software\Classes\nexonplug\Shell\Open\Command]
@="\"C:\\Nexon\\NexonPlug\\NexonPlug.exe\" \"%1\""

[HKEY_LOCAL_MACHINE\Software\Classes\ngm]
@="URL:ngm protocol"
"URL Protocol"=""

[HKEY_LOCAL_MACHINE\Software\Classes\ngm\Shell\Open\Command]
@="\"C:\\ProgramData\\Nexon\\NGM\\NGM64.exe\" \"%1\""

[HKEY_LOCAL_MACHINE\Software\Classes\ngmj]
@="URL:ngmj protocol"
"URL Protocol"=""

[HKEY_LOCAL_MACHINE\Software\Classes\ngmj\Shell\Open\Command]
@="\"C:\\ProgramData\\Nexon\\NGM\\NGM64.exe\" \"%1\""

[HKEY_LOCAL_MACHINE\Software\Microsoft\Internet Explorer\Main\FeatureControl\FEATURE_BROWSER_EMULATION]
"NGM.exe"=dword:00002af8
"NGM64.exe"=dword:00002af8
"NexonPlug.exe"=dword:00002af8

[HKEY_LOCAL_MACHINE\Software\Wow6432Node\Microsoft\Internet Explorer\Main\FeatureControl\FEATURE_BROWSER_EMULATION]
"NGM.exe"=dword:00002af8
"NGM64.exe"=dword:00002af8
"NexonPlug.exe"=dword:00002af8

[HKEY_LOCAL_MACHINE\Software\Microsoft\Internet Explorer\ProtocolExecute\ngm]
"WarnOnOpen"=dword:00000000

[HKEY_LOCAL_MACHINE\Software\Microsoft\Internet Explorer\ProtocolExecute\ngmj]
"WarnOnOpen"=dword:00000000

[HKEY_LOCAL_MACHINE\Software\Microsoft\Internet Explorer\ProtocolExecute\nexonplug]
"WarnOnOpen"=dword:00000000

[HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\Nexon Launcher]
"Start"=dword:00000004

[HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\Fonts]
"AppleGothic (TrueType)"="AppleGothic.ttf"
"NEXON Lv1 Gothic (TrueType)"="NEXONLv1GothicRegular.ttf"

[HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\FontSubstitutes]
"Gulim"="AppleGothic"
"GulimChe"="AppleGothic"
"Dotum"="AppleGothic"
"DotumChe"="AppleGothic"
"Batang"="AppleGothic"
"Malgun Gothic"="AppleGothic"
"NEXON Lv1 Gothic"="NEXON Lv1 Gothic"

[HKEY_CURRENT_USER\Software\Wine\AppDefaults\fczf.exe\DllOverrides]
"d3dcompiler_47"="native,builtin"
"d3dcompiler_43"="native,builtin"

[HKEY_CURRENT_USER\Software\Wine\AppDefaults\fifazf.exe\DllOverrides]
"d3dcompiler_47"="native,builtin"
"d3dcompiler_43"="native,builtin"
"""


def apply_registry(prefix: Path, engine: Path) -> None:
    wine = engine / "bin/wine"
    wineserver = engine / "bin/wineserver"
    env = dict(os.environ, WINEPREFIX=str(prefix), WINEDEBUG="fixme-all", WINEMSYNC="1",
               DYLD_FALLBACK_LIBRARY_PATH=f"{engine / 'lib'}:/usr/lib",
               WINEDLLOVERRIDES="winemenubuilder.exe=")
    with tempfile.NamedTemporaryFile("w", suffix=".reg", encoding="utf-8", delete=False) as tf:
        tf.write(REGISTRY_CONTENT)
        reg_path = Path(tf.name)
    try:
        subprocess.run([str(wine), "regedit", str(reg_path)], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        subprocess.run([str(wineserver), "-w"], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    finally:
        reg_path.unlink(missing_ok=True)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: install-nexon.py <WINEPREFIX> <ENGINE>", file=sys.stderr)
        return 64
    prefix = Path(args[0]).expanduser().resolve()
    engine = Path(args[1]).expanduser().resolve()
    fix_dosdevices_c(prefix)
    install_files(prefix)
    apply_registry(prefix, engine)
    plug_exe = prefix / "drive_c/Nexon/NexonPlug/NexonPlug.exe"
    ngm_exe = prefix / "drive_c/ProgramData/Nexon/NGM/NGM64.exe"
    if not (plug_exe.is_file() and ngm_exe.is_file()):
        print("soju: Nexon Plug or NGM files were not installed completely.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
