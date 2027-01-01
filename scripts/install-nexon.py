#!/usr/bin/env python3
"""Unattended installer and in-place upgrader for Nexon Plug & NGM in a Wine prefix.

Fetches official Nexon and Microsoft runtime packages over HTTPS:
  - Nexon Plug client archive (NexonPlug.nfo -> 65538.z00) -> C:\\Nexon\\NexonPlug
  - Nexon MTK runtime libraries (MTKLibraries.zip) -> C:\\ProgramData\\Nexon\\MTKLibraries
  - NGM 32/64-bit binaries & NexonLauncher helpers (NGMUpdateInfo.json) -> C:\\ProgramData\\Nexon\\NGM
  - NGM 2FA/launch extension binaries: SIG.exe, torbjorn.dll, torbjorn64.dll (NGMExtensionInfo.json)
  - NGM external download libraries: nxDownload*.dll, nxDownloadV5u*.dll (ExternalDll.xml)
  - Korean/English/Japanese NGM UI resources & NEXON Lv1 Gothic font (NGMResourceInfo.json)
  - Wine Mono .NET support MSI from the engine's bundled wine-mono package
  - Microsoft Edge WebView2 Runtime 109 (pinned via Win7 bootstrapper mode + EdgeUpdate freeze)

Also provides:
  - install-nexon.py --check <WINEPREFIX>           verify v3 Nexon runtime readiness
  - install-nexon.py --prepare-offline <WINEPREFIX> pre-boot offline registry, service & WebView2 repair
    (enables Wine's http.sys at Start=1 so NexonLauncher64.exe's HttpInitialize(1.0, 0x3) binds
    TCP 29999 in ~0.2s without hitting a 60s service timeout, keeps Nexon Launcher at Start=2 with
    DependOnService=HTTP, keeps EdgeUpdate at Start=4 disabled, removes stale v1 fixed-version
    webview_x64/webview_x86 folders, fixes dosdevices/c: symlink, and disables WPAD auto-detect)
"""
import gzip
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

NEXON_STAMP_VERSION = "4"
NEXON_CDN = "https://platform.nexon.com"
PLUG_NFO_URL = f"{NEXON_CDN}/NexonPlug/Install/InstallData/NexonPlug.nfo"
PLUG_FALLBACK_ARCHIVE = "65538.z00"
MTK_ZIP_URL = f"{NEXON_CDN}/NexonPlug/MTKLibraries.zip"
NGM_UPDATE_URL = f"{NEXON_CDN}/NGM/Json/NGMUpdateInfo.json"
NGM_EXTENSION_URL = f"{NEXON_CDN}/NGM/Json/NGMExtensionInfo.json"
NGM_EXTERNAL_XML_URL = f"{NEXON_CDN}/NGM/XML/ExternalDll.xml"
NGM_RESOURCE_URL = f"{NEXON_CDN}/NGM/Json/NGMResourceInfo.json"
MESSENGER_XML_URL = f"{NEXON_CDN}/Messenger/version_ngm.xml"
NEXONLINK_JSON_URL = f"{NEXON_CDN}/Messenger/version_nexonlink.json"
NEXON_FONT_URL = f"{NEXON_CDN}/NGM/Bin/NEXONLv1GothicRegular.ttf.gz"

WV2_APPGUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WV2_BOOTSTRAP_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
WV2_ALLOWED_HOSTS = (
    "https://go.microsoft.com/",
    "https://msedge.sf.dl.delivery.mp.microsoft.com/",
    "https://download.microsoft.com/",
)
WEBVIEW2_GL_FLAGS = "--use-gl=swiftshader --use-angle=swiftshader --in-process-gpu --no-sandbox --disable-gpu-sandbox"
PLUG_GL_FLAGS = "--no-first-run --disable-gpu-sandbox"

APPLE_GOTHIC = Path("/System/Library/Fonts/Supplemental/AppleGothic.ttf")
ARIAL_UNICODE = Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf")

NO_PROXY_HEX = "46,00,00,00,00,00,00,00,01,00,00,00,00,00,00,00,00,00,00,00,00,00,00,00"


def _https_url(url: str, allow_microsoft: bool = False) -> str:
    url = url.strip()
    if url.startswith("http://platform.nexon.com/"):
        url = "https://" + url[len("http://"):]
    if url.startswith("https://platform.nexon.com/"):
        return url
    if allow_microsoft and any(url.startswith(prefix) for prefix in WV2_ALLOWED_HOSTS):
        return url
    raise ValueError(f"Refusing untrusted URL: {url}")


def _fetch(url: str, timeout: int = 120, allow_microsoft: bool = False) -> bytes:
    safe_url = _https_url(url, allow_microsoft=allow_microsoft)
    req = urllib.request.Request(safe_url, headers={"User-Agent": "NexonPlugInstaller/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        final_url = resp.geturl()
        _https_url(final_url, allow_microsoft=allow_microsoft)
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


DEFAULT_SERVICE_STARTS = {
    "HTTP": 1,            # SERVICE_SYSTEM_START: Wine's HttpInitialize(1.0, 0x3) skips starting http.sys
    "Nexon Launcher": 2,  # SERVICE_AUTO_START: binds 127.0.0.1:29999 immediately once http.sys is up
    "edgeupdate": 4,      # SERVICE_DISABLED: keeps WebView2 pinned on 109
    "edgeupdatem": 4,
}


def remove_stale_fixed_webview2(prefix: Path) -> None:
    """Remove leftover v1 fixed-version Chromium 130+/143 folders so NGM uses WebView2 109."""
    ngm_dir = prefix / "drive_c/ProgramData/Nexon/NGM"
    if not ngm_dir.is_dir():
        return
    for name in ("webview_x64", "webview_x86"):
        stale = ngm_dir / name
        if stale.is_symlink() or stale.is_file():
            stale.unlink(missing_ok=True)
        elif stale.is_dir():
            shutil.rmtree(stale, ignore_errors=True)
    for archive in ngm_dir.glob("webview*.zip*"):
        archive.unlink(missing_ok=True)


def disable_services_offline(system_reg: Path, services=None) -> bool:
    """Configure HTTP (Start=1), Nexon Launcher (Start=2 + DependOnService=HTTP), and EdgeUpdate (Start=4) offline."""
    if not system_reg.is_file():
        return False
    try:
        text = system_reg.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError:
        return False
    if services is None:
        targets = DEFAULT_SERVICE_STARTS
    elif isinstance(services, dict):
        targets = services
    else:
        targets = {svc: DEFAULT_SERVICE_STARTS.get(svc, 4) for svc in services}
    updated = text
    for svc, start_val in targets.items():
        dword_line = f'"Start"=dword:{int(start_val):08x}'
        need_http_dep = svc.lower() == "nexon launcher" and int(start_val) in (2, 3)
        pattern = re.compile(
            r'(\[System\\\\(?:ControlSet\d+|CurrentControlSet)\\\\Services\\\\'
            + re.escape(svc)
            + r'\][^\n]*\n)(.*?)(?=\n\[|\Z)',
            re.IGNORECASE | re.DOTALL,
        )

        def _patch_block(match, desired=dword_line, add_dep=need_http_dep):
            header, body = match.group(1), match.group(2)
            if re.search(r'^"Start"=dword:[0-9a-fA-F]{8}$', body, flags=re.MULTILINE):
                new_body = re.sub(
                    r'^"Start"=dword:[0-9a-fA-F]{8}$',
                    desired,
                    body,
                    flags=re.MULTILINE,
                )
            else:
                suffix = "" if body.endswith("\n") or not body else "\n"
                new_body = body + suffix + desired + "\n"
            if add_dep:
                # Write Wine's native MULTI_SZ representation directly; importing hex(7)
                # via ASCII .reg files leaves embedded NULs between characters.
                dependency = '"DependOnService"=str(7):"HTTP\\0"'
                dep_pat = r'^"DependOnService"=[^\n]*(?:\n[ \t]+[0-9a-fA-F,\\]+[ \t]*)*'
                if re.search(dep_pat, new_body, flags=re.MULTILINE):
                    new_body = re.sub(dep_pat, lambda _: dependency, new_body, flags=re.MULTILINE)
                else:
                    suffix = "" if new_body.endswith("\n") or not new_body else "\n"
                    new_body = new_body + suffix + dependency + "\n"
            return header + new_body

        updated = pattern.sub(_patch_block, updated)

    if updated != text:
        tmp = system_reg.with_suffix(".reg.soju-tmp")
        tmp.write_text(updated, encoding="utf-8", errors="surrogateescape")
        os.replace(tmp, system_reg)
        return True
    return False


def ensure_no_proxy_offline(user_reg: Path) -> bool:
    """Write DefaultConnectionSettings (direct, no WPAD auto-detect) when absent while wineserver is down."""
    if not user_reg.is_file():
        return False
    try:
        text = user_reg.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError:
        return False
    if '"DefaultConnectionSettings"=' in text:
        return False
    addition = (
        "\n[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Internet Settings\\\\Connections]\n"
        f'"DefaultConnectionSettings"=hex:{NO_PROXY_HEX}\n'
    )
    tmp = user_reg.with_suffix(".reg.soju-tmp")
    tmp.write_text(text + addition, encoding="utf-8", errors="surrogateescape")
    os.replace(tmp, user_reg)
    return True


def prepare_nexon_prefix_offline(prefix: Path) -> None:
    fix_dosdevices_c(prefix)
    remove_stale_fixed_webview2(prefix)
    disable_services_offline(prefix / "system.reg")
    ensure_no_proxy_offline(prefix / "user.reg")


def find_webview2_version(prefix: Path) -> str:
    app_dir = prefix / "drive_c/Program Files (x86)/Microsoft/EdgeWebView/Application"
    if not app_dir.is_dir():
        return ""
    versions = []
    for child in app_dir.iterdir():
        if child.is_dir() and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", child.name):
            if (child / "msedgewebview2.exe").is_file():
                versions.append(tuple(int(part) for part in child.name.split(".")))
    if not versions:
        return ""
    best = max(versions)
    return ".".join(str(x) for x in best)


def is_nexon_ready(prefix: Path) -> bool:
    stamp = prefix / ".soju-nexon-version"
    try:
        if not stamp.is_file() or stamp.read_text(encoding="utf-8").strip() != NEXON_STAMP_VERSION:
            return False
    except OSError:
        return False
    drive_c = prefix / "drive_c"
    required = [
        drive_c / "Nexon/NexonPlug/NexonPlug.exe",
        drive_c / "ProgramData/Nexon/NGM/NGM.exe",
        drive_c / "ProgramData/Nexon/NGM/NGM64.exe",
        drive_c / "ProgramData/Nexon/NGM/SIG.exe",
        drive_c / "ProgramData/Nexon/NGM/torbjorn64.dll",
        drive_c / "ProgramData/Nexon/NGM/nxDownload64.dll",
        drive_c / "ProgramData/Nexon/NGM/nxDownloadV5u_64.dll",
        drive_c / "ProgramData/Nexon/NexonLauncher/x64/NexonLauncher64.exe",
        drive_c / "ProgramData/Nexon/Common/nmconew.dll",
        drive_c / "ProgramData/Nexon/Common/nmconew64.dll",
        drive_c / "ProgramData/Nexon/Common/NMService.exe",
        drive_c / "ProgramData/Nexon/Common/nexonlink-sdk64.dll",
        drive_c / "ProgramData/Nexon/NGS/NGService.exe",
    ]
    if not all(p.is_file() and p.stat().st_size > 0 for p in required):
        return False
    for stale in ("webview_x64", "webview_x86"):
        if (drive_c / "ProgramData/Nexon/NGM" / stale).exists():
            return False
    if not (drive_c / "windows/Microsoft.NET/Framework64").is_dir():
        return False
    if not find_webview2_version(prefix):
        return False
    return True


def _wine_env(prefix: Path, engine: Path) -> dict:
    base = Path(os.environ.get("SOJU_BASE", str(Path.home() / ".battlenet-macos")))
    gst = base / "gstreamer"
    dyld = f"{engine / 'lib'}:{gst / 'lib'}:/usr/lib" if (gst / ".soju-gstreamer").is_file() else f"{engine / 'lib'}:/usr/lib"
    env = dict(
        os.environ,
        WINEPREFIX=str(prefix),
        WINEDEBUG="fixme-all",
        WINEMSYNC="1",
        ROSETTA_ADVERTISE_AVX="1",
        WINE_SIMULATE_WRITECOPY="1",
        DYLD_FALLBACK_LIBRARY_PATH=dyld,
        WINEDLLOVERRIDES="winemenubuilder.exe=",
        WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=WEBVIEW2_GL_FLAGS,
    )
    if (gst / ".soju-gstreamer").is_file():
        env["GST_PLUGIN_SYSTEM_PATH_1_0"] = str(gst / "lib/gstreamer-1.0")
        env["GST_PLUGIN_SCANNER_1_0"] = str(gst / "libexec/gstreamer-1.0/gst-plugin-scanner")
        env["GST_REGISTRY_1_0"] = str(gst / "registry.x86_64.bin")
    return env


def install_files(prefix: Path) -> None:
    drive_c = prefix / "drive_c"
    plug_dir = drive_c / "Nexon/NexonPlug"
    dl_dir = drive_c / "Nexon/Download"
    nexon_data = drive_c / "ProgramData/Nexon"
    ngm_dir = nexon_data / "NGM"
    mtk_dir = nexon_data / "MTKLibraries"
    fonts_dir = drive_c / "windows/Fonts"
    for d in (plug_dir, dl_dir, ngm_dir, mtk_dir, fonts_dir):
        d.mkdir(parents=True, exist_ok=True)
    remove_stale_fixed_webview2(prefix)

    if not ((plug_dir / "NexonPlug.exe").is_file() and (plug_dir / "libcef.dll").is_file()):
        archive = _plug_archive_name()
        print(f"==> Downloading Nexon Plug ({archive})…", flush=True)
        _extract_zip_bytes(_fetch(f"{NEXON_CDN}/NexonPlug/Install/InstallData/{archive}", timeout=300), plug_dir)
    else:
        print("==> Nexon Plug client files present (preserving existing session)", flush=True)

    if not any(mtk_dir.iterdir()):
        print("==> Downloading Nexon runtime libraries…", flush=True)
        _extract_zip_bytes(_fetch(MTK_ZIP_URL, timeout=120), mtk_dir)

    print("==> Downloading Nexon Game Manager (NGM 32/64-bit, SIG & extensions)…", flush=True)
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
            if raw_name.lower() == "webview2loader.dll":
                sub = "WebView2_x86" if section == "NGM_update_list" else "WebView2_x64"
                arch_dest = _safe_join(ngm_dir, f"{sub}/WebView2Loader.dll")
                arch_dest.parent.mkdir(parents=True, exist_ok=True)
                arch_dest.write_bytes(data)
            dest.write_bytes(data)

    ext_manifest = json.loads(_fetch(NGM_EXTENSION_URL, timeout=30).decode("utf-8-sig"))
    ext_targets = {
        "Torbjorn": "torbjorn.dll",
        "Torbjorn64": "torbjorn64.dll",
        "SIG": "SIG.exe",
    }
    for key, filename in ext_targets.items():
        entry = ext_manifest.get(key) or {}
        url = entry.get("url")
        if not url:
            continue
        data = _fetch(url, timeout=120)
        if url.lower().endswith(".gz"):
            data = gzip.decompress(data)
        _safe_join(ngm_dir, filename).write_bytes(data)

    ext_xml = _fetch(NGM_EXTERNAL_XML_URL, timeout=30).decode("utf-8-sig")
    root = ET.fromstring(ext_xml)
    for lib in root.findall(".//LibraryInfo"):
        host = lib.attrib.get("host", "").strip()
        if not host:
            continue
        base_name = host.rsplit("/", 1)[-1]
        if base_name.lower().endswith(".gz"):
            base_name = base_name[:-3]
        data = _fetch(host, timeout=120)
        if host.lower().endswith(".gz"):
            data = gzip.decompress(data)
        _safe_join(ngm_dir, base_name).write_bytes(data)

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

    for src_font, dst_name in ((APPLE_GOTHIC, "AppleGothic.ttf"), (ARIAL_UNICODE, "ARIALUNI.TTF")):
        if src_font.is_file():
            target = fonts_dir / dst_name
            if not target.exists():
                try:
                    target.symlink_to(src_font)
                except OSError:
                    pass

    install_messenger_common(prefix)


def install_messenger_common(prefix: Path) -> None:
    """Pre-install Nexon Messenger Common SSO modules (nmconew/nmconew64/NMService/nexonlink-sdk64)."""
    drive_c = prefix / "drive_c"
    nexon_data = drive_c / "ProgramData/Nexon"
    common_dir = nexon_data / "Common"
    common_dir.mkdir(parents=True, exist_ok=True)
    for stale_tmp in common_dir.glob("*.tmp"):
        stale_tmp.unlink(missing_ok=True)

    print("==> Downloading Nexon Messenger Common & NexonLink SSO libraries…", flush=True)
    msg_xml = _fetch(MESSENGER_XML_URL, timeout=30).decode("utf-8-sig")
    msg_root = ET.fromstring(msg_xml)
    for elem in list(msg_root):
        remote = (elem.attrib.get("RemoteFilePath") or "").strip()
        local_rel = (elem.attrib.get("LocalPath") or "").strip()
        if not remote or not local_rel:
            continue
        if not remote.startswith(("http://", "https://")):
            remote = f"{NEXON_CDN}/{remote.lstrip('/')}"
        dest = _safe_join(drive_c / "ProgramData", local_rel)
        expected_size = int(elem.attrib.get("size") or 0)
        if dest.is_file() and expected_size > 0 and dest.stat().st_size == expected_size:
            continue
        data = _fetch(remote, timeout=120)
        if remote.lower().endswith(".gz"):
            data = gzip.decompress(data)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    plug_nmco = drive_c / "Nexon/NexonPlug/nmconew.dll"
    common_nmco = common_dir / "nmconew.dll"
    if common_nmco.is_file() and plug_nmco.parent.is_dir() and not plug_nmco.is_file():
        shutil.copy2(common_nmco, plug_nmco)

    link_manifest = json.loads(_fetch(NEXONLINK_JSON_URL, timeout=30).decode("utf-8-sig"))
    for item in link_manifest.get("nexonlink-sdk", []):
        remote = (item.get("RemoteFilePath") or "").strip()
        local_rel = (item.get("LocalPath") or "").strip()
        if not remote or not local_rel:
            continue
        if not remote.startswith(("http://", "https://")):
            remote = f"{NEXON_CDN}/{remote.lstrip('/')}"
        dest = _safe_join(drive_c / "ProgramData", local_rel)
        expected_size = int(item.get("size") or 0)
        if dest.is_file() and expected_size > 0 and dest.stat().st_size == expected_size:
            continue
        data = _fetch(remote, timeout=180)
        if remote.lower().endswith(".gz"):
            data = gzip.decompress(data)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


def install_ngs_service(prefix: Path, engine: Path) -> None:
    """Run Nexon's official grap\\NGService.exe -install (as NGService_Install.bat does)."""
    grap_svc = prefix / "drive_c/Nexon/NexonPlug/grap/NGService.exe"
    if not grap_svc.is_file():
        return
    env = _wine_env(prefix, engine)
    print("==> Registering official Nexon Game Security Windows service (NGService)…", flush=True)
    subprocess.run([str(engine / "bin/wine"), r"C:\Nexon\NexonPlug\grap\NGService.exe", "-install"],
                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    subprocess.run([str(engine / "bin/wineserver"), "-w"],
                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def install_wine_mono(prefix: Path, engine: Path) -> None:
    if (prefix / "drive_c/windows/Microsoft.NET/Framework64").is_dir():
        return
    mono_root = engine / "share/wine/mono"
    msis = sorted(mono_root.glob("wine-mono-*/support/winemono-support.msi")) if mono_root.is_dir() else []
    if not msis:
        return
    print("==> Installing Wine Mono (.NET support for Nexon helpers)…", flush=True)
    msi_win = "Z:" + str(msis[-1]).replace("/", "\\")
    env = _wine_env(prefix, engine)
    subprocess.run([str(engine / "bin/wine"), "msiexec", "/i", msi_win, "/qn"],
                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    subprocess.run([str(engine / "bin/wineserver"), "-w"],
                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def _find_cached_webview2_109() -> Path | None:
    candidates = []
    co_bottles = Path.home() / "Library/Application Support/CrossOver/Bottles"
    if co_bottles.is_dir():
        candidates.extend(sorted(co_bottles.glob("*/drive_c/Program Files (x86)/Microsoft/EdgeWebView")))
    base = Path(os.environ.get("SOJU_BASE", str(Path.home() / ".battlenet-macos")))
    if base.is_dir():
        candidates.extend(sorted(base.glob("*-bottle/drive_c/Program Files (x86)/Microsoft/EdgeWebView")))
    for edge_dir in candidates:
        app = edge_dir / "Application"
        if not app.is_dir():
            continue
        for child in sorted(app.iterdir()):
            if child.name.startswith("109.") and (child / "msedgewebview2.exe").is_file():
                return edge_dir
    return None


def install_webview2(prefix: Path, engine: Path) -> None:
    existing = find_webview2_version(prefix)
    wine = engine / "bin/wine"
    wineserver = engine / "bin/wineserver"
    env = _wine_env(prefix, engine)
    client_key = f"HKLM\\Software\\Wow6432Node\\Microsoft\\EdgeUpdate\\Clients\\{WV2_APPGUID}"

    if not existing:
        cached = _find_cached_webview2_109()
        dest = prefix / "drive_c/Program Files (x86)/Microsoft/EdgeWebView"
        if cached and cached.resolve() != dest.resolve():
            print("==> Cloning cached Microsoft Edge WebView2 Runtime 109…", flush=True)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(dest, ignore_errors=True)
            res = subprocess.run(["/bin/cp", "-cR", str(cached), str(dest)],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            if res.returncode != 0:
                shutil.copytree(cached, dest)
            ver = find_webview2_version(prefix)
            if ver:
                for cmd in (
                    [str(wine), "reg", "add", client_key, "/v", "location", "/t", "REG_SZ",
                     "/d", r"C:\Program Files (x86)\Microsoft\EdgeWebView\Application", "/f"],
                    [str(wine), "reg", "add", client_key, "/v", "name", "/t", "REG_SZ",
                     "/d", "Microsoft Edge WebView2 Runtime", "/f"],
                    [str(wine), "reg", "add", client_key, "/v", "pv", "/t", "REG_SZ", "/d", ver, "/f"],
                ):
                    subprocess.run(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                existing = ver

    if not existing:
        print("==> Installing Microsoft Edge WebView2 Runtime 109 (official, ~150 MB, 1-3 min)…", flush=True)
        temp_dir = prefix / "drive_c/windows/temp"
        temp_dir.mkdir(parents=True, exist_ok=True)
        setup_exe = temp_dir / "MicrosoftEdgeWebview2Setup.exe"
        payload = _fetch(WV2_BOOTSTRAP_URL, timeout=120, allow_microsoft=True)
        if len(payload) < 65536 or payload[:2] != b"MZ" or b"Microsoft" not in payload:
            raise RuntimeError("Downloaded WebView2 bootstrapper failed PE/Microsoft sanity check")
        setup_exe.write_bytes(payload)

        # Pin Windows version to win7 ONLY during bootstrapper execution so Microsoft
        # delivers WebView2 109 (last Win7-compatible Chromium build, avoiding Chromium 130+
        # loader_section deadlocks and IDXCoreAdapter GPU init hangs on Wine).
        subprocess.run([str(wine), "reg", "add", r"HKCU\Software\Wine", "/v", "Version",
                        "/t", "REG_SZ", "/d", "win7", "/f"],
                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        try:
            subprocess.run([str(wine), r"C:\windows\temp\MicrosoftEdgeWebview2Setup.exe", "/silent", "/install"],
                           env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            deadline = time.monotonic() + 360
            while time.monotonic() < deadline:
                ver = find_webview2_version(prefix)
                if ver:
                    q = subprocess.run([str(wine), "reg", "query", client_key, "/v", "pv"],
                                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                    if q.returncode == 0:
                        existing = ver
                        break
                time.sleep(3)
        finally:
            subprocess.run([str(wineserver), "-k"], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            subprocess.run([str(wineserver), "-w"], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            setup_exe.unlink(missing_ok=True)
            subprocess.run([str(wine), "reg", "delete", r"HKCU\Software\Wine", "/v", "Version", "/f"],
                           env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            subprocess.run([str(wineserver), "-w"], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    if not existing:
        raise RuntimeError("Microsoft Edge WebView2 Runtime could not be installed in nexon-bottle")
    print(f"==> Microsoft Edge WebView2 Runtime {existing} ready", flush=True)


def sync_native_d3dcompiler(prefix: Path) -> None:
    """Provide native Microsoft d3dcompiler_47.dll for 64-bit games (fczf.exe) and 32-bit helpers."""
    drive_c = prefix / "drive_c"
    ver = find_webview2_version(prefix)
    if ver:
        wv_app = drive_c / "Program Files (x86)/Microsoft/EdgeWebView/Application" / ver
        for cand64 in (wv_app / "EBWebView/x64/d3dcompiler_47.dll", wv_app / "d3dcompiler_47.dll"):
            if cand64.is_file():
                # Verify PE32+ x86_64 machine (0x8664) before copying to system32
                data = cand64.read_bytes()
                if len(data) > 0x100 and data[:2] == b"MZ":
                    pe_off = int.from_bytes(data[0x3C:0x40], "little")
                    if pe_off + 6 <= len(data) and int.from_bytes(data[pe_off + 4:pe_off + 6], "little") == 0x8664:
                        dst64 = drive_c / "windows/system32/d3dcompiler_47.dll"
                        if dst64.parent.is_dir():
                            shutil.copy2(cand64, dst64)
                        break
    plug_d3d32 = drive_c / "Nexon/NexonPlug/d3dcompiler_47.dll"
    if plug_d3d32.is_file():
        data = plug_d3d32.read_bytes()
        if len(data) > 0x100 and data[:2] == b"MZ":
            pe_off = int.from_bytes(data[0x3C:0x40], "little")
            if pe_off + 6 <= len(data) and int.from_bytes(data[pe_off + 4:pe_off + 6], "little") == 0x014C:
                dst32 = drive_c / "windows/syswow64/d3dcompiler_47.dll"
                if dst32.parent.is_dir():
                    shutil.copy2(plug_d3d32, dst32)


REGISTRY_CONTENT = f"""Windows Registry Editor Version 5.00

[HKEY_LOCAL_MACHINE\\Software\\Nexon\\Shared]
"Region"=dword:00000001

[HKEY_LOCAL_MACHINE\\Software\\Wow6432Node\\Nexon\\Shared]
"Region"=dword:00000001

[HKEY_LOCAL_MACHINE\\Software\\Nexon\\NGM]
"NxDownload"="C:\\\\Nexon\\\\Download"

[HKEY_LOCAL_MACHINE\\Software\\Wow6432Node\\Nexon\\NGM]
"NxDownload"="C:\\\\Nexon\\\\Download"

[HKEY_LOCAL_MACHINE\\Software\\Nexon\\NexonPlug]
"RootPath"="C:\\\\Nexon\\\\NexonPlug"
"Executable"="C:\\\\Nexon\\\\NexonPlug\\\\NexonPlug.exe"

[HKEY_LOCAL_MACHINE\\Software\\Wow6432Node\\Nexon\\NexonPlug]
"RootPath"="C:\\\\Nexon\\\\NexonPlug"
"Executable"="C:\\\\Nexon\\\\NexonPlug\\\\NexonPlug.exe"

[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\NexonPlug]
"DisplayName"="NexonPlug"
"InstallLocation"="C:\\\\Nexon\\\\NexonPlug"
"Publisher"="NEXON Korea Corp."

[HKEY_LOCAL_MACHINE\\Software\\Classes\\nexonplug]
@="URL:nexonplug protocol"
"URL Protocol"=""

[HKEY_LOCAL_MACHINE\\Software\\Classes\\nexonplug\\Shell\\Open\\Command]
@="\\"C:\\\\Nexon\\\\NexonPlug\\\\NexonPlug.exe\\" \\"%1\\" {PLUG_GL_FLAGS}"

[HKEY_LOCAL_MACHINE\\Software\\Classes\\ngm]
@="URL:ngm protocol"
"URL Protocol"=""

[HKEY_LOCAL_MACHINE\\Software\\Classes\\ngm\\Shell\\Open\\Command]
@="\\"C:\\\\ProgramData\\\\Nexon\\\\NGM\\\\NGM64.exe\\" \\"%1\\""

[HKEY_LOCAL_MACHINE\\Software\\Classes\\ngmj]
@="URL:ngmj protocol"
"URL Protocol"=""

[HKEY_LOCAL_MACHINE\\Software\\Classes\\ngmj\\Shell\\Open\\Command]
@="\\"C:\\\\ProgramData\\\\Nexon\\\\NGM\\\\NGM64.exe\\" \\"%1\\""

[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Internet Explorer\\Main\\FeatureControl\\FEATURE_BROWSER_EMULATION]
"NGM.exe"=dword:00002af9
"NGM64.exe"=dword:00002af9
"NexonPlug.exe"=dword:00002af9

[HKEY_LOCAL_MACHINE\\Software\\Wow6432Node\\Microsoft\\Internet Explorer\\Main\\FeatureControl\\FEATURE_BROWSER_EMULATION]
"NGM.exe"=dword:00002af9
"NGM64.exe"=dword:00002af9
"NexonPlug.exe"=dword:00002af9

[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Internet Explorer\\ProtocolExecute\\ngm]
"WarnOnOpen"=dword:00000000

[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Internet Explorer\\ProtocolExecute\\ngmj]
"WarnOnOpen"=dword:00000000

[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Internet Explorer\\ProtocolExecute\\nexonplug]
"WarnOnOpen"=dword:00000000

[HKEY_LOCAL_MACHINE\\Software\\Policies\\Microsoft\\EdgeUpdate]
"UpdateDefault"=dword:00000000
"Update{WV2_APPGUID}"=dword:00000000

[HKEY_LOCAL_MACHINE\\Software\\Wow6432Node\\Policies\\Microsoft\\EdgeUpdate]
"UpdateDefault"=dword:00000000
"Update{WV2_APPGUID}"=dword:00000000

[HKEY_CURRENT_USER\\Software\\Policies\\Microsoft\\Edge\\WebView2\\AdditionalBrowserArguments]
"*"="{WEBVIEW2_GL_FLAGS}"
"NGM.exe"="{WEBVIEW2_GL_FLAGS}"
"NGM64.exe"="{WEBVIEW2_GL_FLAGS}"
"SIG.exe"="{WEBVIEW2_GL_FLAGS}"
"NexonPlug.exe"="{WEBVIEW2_GL_FLAGS}"
"NexonLauncher32.exe"="{WEBVIEW2_GL_FLAGS}"
"NexonLauncher64.exe"="{WEBVIEW2_GL_FLAGS}"

[HKEY_LOCAL_MACHINE\\Software\\Policies\\Microsoft\\Edge\\WebView2\\AdditionalBrowserArguments]
"*"="{WEBVIEW2_GL_FLAGS}"
"NGM.exe"="{WEBVIEW2_GL_FLAGS}"
"NGM64.exe"="{WEBVIEW2_GL_FLAGS}"
"SIG.exe"="{WEBVIEW2_GL_FLAGS}"
"NexonPlug.exe"="{WEBVIEW2_GL_FLAGS}"
"NexonLauncher32.exe"="{WEBVIEW2_GL_FLAGS}"
"NexonLauncher64.exe"="{WEBVIEW2_GL_FLAGS}"

[HKEY_LOCAL_MACHINE\\Software\\Wow6432Node\\Policies\\Microsoft\\Edge\\WebView2\\AdditionalBrowserArguments]
"*"="{WEBVIEW2_GL_FLAGS}"
"NGM.exe"="{WEBVIEW2_GL_FLAGS}"
"NGM64.exe"="{WEBVIEW2_GL_FLAGS}"
"SIG.exe"="{WEBVIEW2_GL_FLAGS}"
"NexonPlug.exe"="{WEBVIEW2_GL_FLAGS}"
"NexonLauncher32.exe"="{WEBVIEW2_GL_FLAGS}"
"NexonLauncher64.exe"="{WEBVIEW2_GL_FLAGS}"

[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment]
"WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"="{WEBVIEW2_GL_FLAGS}"

[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Services\\HTTP]
"Start"=dword:00000001

[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Services\\Nexon Launcher]
"DisplayName"="Nexon Launcher"
"ErrorControl"=dword:00000001
"ImagePath"="\\"C:\\\\ProgramData\\\\Nexon\\\\NexonLauncher\\\\x64\\\\NexonLauncher64.exe\\""
"ObjectName"="LocalSystem"
"Start"=dword:00000002
"Type"=dword:00000010

[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Services\\edgeupdate]
"Start"=dword:00000004

[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Services\\edgeupdatem]
"Start"=dword:00000004

[HKEY_CURRENT_USER\\Software\\Wine\\WineDbg]
"ShowCrashDialog"=dword:00000000

[HKEY_CURRENT_USER\\Software\\Wine\\Mac Driver]
"WindowsFloatWhenInactive"="none"

[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts]
"AppleGothic (TrueType)"="AppleGothic.ttf"
"NEXON Lv1 Gothic (TrueType)"="NEXONLv1GothicRegular.ttf"
"Arial Unicode MS (TrueType)"="ARIALUNI.TTF"

[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\FontSubstitutes]
"Gulim"="AppleGothic"
"GulimChe"="AppleGothic"
"Dotum"="AppleGothic"
"DotumChe"="AppleGothic"
"Batang"="AppleGothic"
"BatangChe"="AppleGothic"
"Malgun Gothic"="AppleGothic"
"NEXON Lv1 Gothic"="NEXON Lv1 Gothic"

[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\fczf.exe\\DllOverrides]
"d3dcompiler_47"="native,builtin"
"d3dcompiler_43"="native,builtin"

[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\fifazf.exe\\DllOverrides]
"d3dcompiler_47"="native,builtin"
"d3dcompiler_43"="native,builtin"
"""


def apply_registry(prefix: Path, engine: Path) -> None:
    wine = engine / "bin/wine"
    wineserver = engine / "bin/wineserver"
    env = _wine_env(prefix, engine)
    with tempfile.NamedTemporaryFile("w", suffix=".reg", encoding="utf-8", delete=False) as tf:
        tf.write(REGISTRY_CONTENT)
        reg_path = Path(tf.name)
    try:
        subprocess.run([str(wine), "regedit", str(reg_path)], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        no_proxy = Path(__file__).resolve().parent / "no-proxy-autodetect.sh"
        if no_proxy.is_file():
            subprocess.run(["/bin/bash", str(no_proxy)],
                           env=dict(env, ENGINE=str(engine), WINEPREFIX=str(prefix)),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        subprocess.run([str(wineserver), "-w"], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    finally:
        reg_path.unlink(missing_ok=True)
    prepare_nexon_prefix_offline(prefix)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 2 and args[0] == "--check":
        return 0 if is_nexon_ready(Path(args[1]).expanduser().resolve()) else 1
    if len(args) == 2 and args[0] == "--prepare-offline":
        prepare_nexon_prefix_offline(Path(args[1]).expanduser().resolve())
        return 0
    if len(args) != 2:
        print("usage: install-nexon.py <WINEPREFIX> <ENGINE> | --check <WINEPREFIX> | --prepare-offline <WINEPREFIX>",
              file=sys.stderr)
        return 64

    prefix = Path(args[0]).expanduser().resolve()
    engine = Path(args[1]).expanduser().resolve()
    fix_dosdevices_c(prefix)
    install_files(prefix)
    install_wine_mono(prefix, engine)
    install_webview2(prefix, engine)
    install_ngs_service(prefix, engine)
    sync_native_d3dcompiler(prefix)
    apply_registry(prefix, engine)

    (prefix / ".soju-nexon-version").write_text(NEXON_STAMP_VERSION + "\n", encoding="utf-8")
    if not is_nexon_ready(prefix):
        print("soju: Nexon Plug, NGM or WebView2 runtime components were not installed completely.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
