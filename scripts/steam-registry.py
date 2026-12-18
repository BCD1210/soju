"""Read the few Wine HKCU strings Soju checks before starting Steam."""
from pathlib import Path
import re
import sys


def matches(path, settings):
    # Triples of HKCU key, name and expected string (or present/absent).
    if path.is_symlink() or not path.is_file() or not settings or len(settings) % 3:
        return False
    wanted = {}
    for i in range(0, len(settings), 3):
        key, name, expected = settings[i:i + 3]
        if not key.startswith("HKCU\\"):
            return False
        section = key[5:].replace("\\", "\\\\").casefold()
        wanted.setdefault(section, {})[name.casefold()] = expected

    # Only trust unambiguous, Wine-written sections. Let reg.exe handle the rest.
    found = {}
    current = None
    with path.open(encoding="utf-8", errors="surrogateescape") as stream:
        if stream.readline() != "WINE REGISTRY Version 2\n":
            return False
        for line in stream:
            if line.startswith("["):
                current = line[1:].partition("]")[0].casefold()
                if current in wanted:
                    if current in found or not re.fullmatch(r"\[[^\]]+\](?: \d+)?\n?", line):
                        return False
                    found[current] = {}
            elif current in wanted and line.strip() and not line.startswith(("#", ";", "@=")):
                entry = re.fullmatch(r'"([^"]+)"=(.*)\n?', line)
                if not entry:
                    return False
                name, value = entry[1].casefold(), entry[2]
                if name in wanted[current]:
                    if name in found[current] or not re.fullmatch(r'"[^"]*"', value):
                        return False
                    found[current][name] = value[1:-1]

    for section, names in wanted.items():
        if section not in found:
            if all(expected == "absent" for expected in names.values()):
                continue
            return False
        for name, expected in names.items():
            value = found[section].get(name)
            if expected in ("present", "absent"):
                if (value is not None) != (expected == "present"):
                    return False
            elif value != expected:
                return False
    return True


if __name__ == "__main__":
    try:
        sys.exit(0 if matches(Path(sys.argv[1]), sys.argv[2:]) else 1)
    except OSError:
        sys.exit(1)
