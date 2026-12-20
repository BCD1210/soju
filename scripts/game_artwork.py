"""Find artwork already on disk. Never downloads images."""
import hashlib
import os
from pathlib import Path
import re
from stat import S_ISREG
import struct


def newest_image(paths):
    """Skip links, incomplete files and error pages saved under an image name."""
    newest, modified = None, None
    for path in paths:
        try: info = path.lstat()
        except OSError: continue
        if not S_ISREG(info.st_mode) or not 12 <= info.st_size < 16 * 1024 * 1024: continue
        if modified is not None and info.st_mtime_ns <= modified: continue
        try:
            with path.open('rb', buffering=0) as stream: head = stream.read(12)
        except OSError: continue
        if head.startswith((b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n')) or (head[:4] == b'RIFF' and head[8:] == b'WEBP'):
            newest, modified = str(path), info.st_mtime_ns
    return newest


def steam_artwork(cache, uid):
    """Steam stores art under <appid>/<asset hash>, <appid>, or an <appid>_ prefix."""
    if not re.fullmatch(r'[0-9]{1,10}', uid): return None
    app = cache / uid
    try:
        if cache.is_symlink(): return None
        entries = [] if app.is_symlink() else sorted(app.iterdir())
    except OSError: entries = []
    # Only descend one level into asset hashes. Never search the whole cache by title.
    for path in entries.copy():
        if not re.fullmatch(r'[0-9a-fA-F]{40}', path.name): continue
        try:
            if not path.is_symlink(): entries.extend(sorted(path.iterdir()))
        except OSError: continue
    # Prefer a portrait across all layouts before falling back to a wide header.
    portraits = ('library_capsule.jpg', 'library_capsule_2x.jpg', 'library_600x900.jpg',
                 'library_600x900_2x.jpg', 'portrait.png')
    headers = ('library_header.jpg', 'library_header_2x.jpg', 'header.jpg', 'header_2x.jpg')
    for names in (portraits, headers):
        paths = [path for path in entries if path.name in names]
        art = newest_image(paths + [cache / (uid + '_' + name) for name in names])
        if art: return art
    return None


def steam_cached_ids(cache):
    """Most games in a large account may never have been installed on this Mac."""
    try:
        if cache.is_symlink(): return set()
        return {name.partition('_')[0] for name in os.listdir(cache)}
    except OSError: return set()


def galaxy_covers(drive, ids):
    """Galaxy keeps its vertical covers under webcache/<user>/gog/<product>."""
    if not ids: return {}
    found = {}
    try:
        resolved_drive = drive.resolve()
        roots = [drive / 'ProgramData']
        if not (drive / 'users').is_symlink():
            roots.extend(p / 'AppData/Local' for p in (drive / 'users').glob('*'))
    except (OSError, RuntimeError): return {}
    for root in roots:
        cache = root / 'GOG.com/Galaxy/webcache'
        try:
            if not cache.is_dir() or cache.resolve() != resolved_drive / cache.relative_to(drive): continue
            for user in cache.iterdir():
                store = user / 'gog'
                if not re.fullmatch('[0-9]+', user.name) or user.is_symlink() or store.is_symlink(): continue
                for game in store.glob('*'):
                    if game.name not in ids or game.is_symlink(): continue
                    for path in game.glob('*_glx_vertical_cover.*'):
                        if re.fullmatch(r'[a-fA-F0-9]{32,64}_glx_vertical_cover\.(webp|png|jpe?g)', path.name):
                            found.setdefault(game.name, []).append(path)
        except (OSError, RuntimeError): continue
    return {uid: newest_image(sorted(paths)) for uid, paths in found.items()}


def executable_icon(executable, cache):
    try:
        stat = executable.stat()
        key = hashlib.sha256((str(executable) + str(stat.st_mtime_ns) + str(stat.st_size)).encode()).hexdigest()
        output = Path(cache) / (key + '.ico')
        if output.is_file(): return str(output)
        with executable.open('rb') as stream:
            def read(at, size):
                if at < 0 or size < 0 or size > 8 * 1024 * 1024 or at + size > stat.st_size:
                    raise ValueError('invalid PE offset')
                stream.seek(at); data = stream.read(size)
                if len(data) != size: raise ValueError('truncated executable')
                return data
            def number(at, form='<I'):
                return struct.unpack(form, read(at, struct.calcsize(form)))[0]
            if read(0, 2) != b'MZ': return None
            pe = number(0x3c)
            if read(pe, 4) != b'PE\x00\x00': return None
            sections, optional_size = number(pe + 6, '<H'), number(pe + 20, '<H')
            if not 1 <= sections <= 96: return None
            optional = pe + 24
            magic = number(optional, '<H')
            directory = 112 if magic == 0x20b else 96 if magic == 0x10b else None
            if directory is None or optional_size < directory + 24: return None
            resource_rva = number(optional + directory + 16)
            segments = []
            for i in range(sections):
                section = optional + optional_size + i * 40
                virtual_size, address, raw_size, raw = struct.unpack('<IIII', read(section + 8, 16))
                segments.append((address, raw_size, raw))
            def offset(rva):
                for address, size, raw in segments:
                    if address <= rva < address + size: return raw + rva - address
                raise ValueError('resource outside file sections')
            base = offset(resource_rva)
            def entries(relative):
                named, ids = struct.unpack('<HH', read(base + relative + 12, 4))
                if named + ids > 4096: raise ValueError('too many resources')
                return [struct.unpack('<II', read(base + relative + 16 + i * 8, 8)) for i in range(named + ids)]
            types = dict(entries(0))
            def resource(kind, identity=None):
                node = types[kind]
                if not node & 0x80000000: raise ValueError('expected resource directory')
                choices = dict(entries(node & 0x7fffffff))
                node = choices[identity] if identity is not None else next(iter(choices.values()))
                for _ in range(4):
                    if not node & 0x80000000:
                        rva, size = struct.unpack('<II', read(base + node, 8))
                        return read(offset(rva), size)
                    children = entries(node & 0x7fffffff)
                    node = children[0][1]
                raise ValueError('resource nesting too deep')
            group = resource(14)
            reserved, kind, count = struct.unpack_from('<HHH', group)
            if reserved != 0 or kind != 1 or not 1 <= count <= 128 or len(group) < 6 + count * 14:
                return None
            header = bytearray(struct.pack('<HHH', 0, 1, count))
            payload = bytearray(); start = 6 + count * 16
            for i in range(count):
                entry = group[6 + i * 14:20 + i * 14]
                identity = struct.unpack_from('<H', entry, 12)[0]
                icon = resource(3, identity)
                header.extend(entry[:8] + struct.pack('<II', len(icon), start + len(payload)))
                payload.extend(icon)
                if len(payload) > 8 * 1024 * 1024: raise ValueError('icon too large')
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(header + payload)
        return str(output)
    except (OSError, ValueError, KeyError, IndexError, StopIteration, struct.error):
        return None
