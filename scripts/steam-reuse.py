"""Keep Wine's native code warm while staging a private Steam update."""
import ctypes
import filecmp
import os
from pathlib import Path
import stat
import sys


def identical(source, clone):
    a, b = source.lstat(), clone.lstat()
    if (a.st_mode, a.st_uid, a.st_gid) != (b.st_mode, b.st_uid, b.st_gid):
        return False
    if stat.S_ISDIR(a.st_mode):
        names = set(os.listdir(source))
        return names == set(os.listdir(clone)) and all(
            identical(source / name, clone / name) for name in names)
    if a.st_nlink != 1 or b.st_nlink != 1:
        return False
    if stat.S_ISLNK(a.st_mode):
        # Wine ships versioned dylib aliases. Only accept links to sibling files.
        target = os.readlink(source)
        return "/" not in target and target == os.readlink(clone) and source.is_file()
    return stat.S_ISREG(a.st_mode) and filecmp.cmp(source, clone, shallow=False)


def reuse(old, new):
    # Renaming individual executables or libraries invalidates Rosetta's
    # cache. Exchange each directory with its verified, independent clone.
    swap = getattr(ctypes.CDLL(None), "renamex_np", None)
    if swap is None:
        return
    try:
        if old.resolve() != old or new.resolve() != new or not identical(old, new):
            return
    except (OSError, RuntimeError):
        return
    # An unsupported filesystem leaves the ordinary clone in place.
    swap.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    RENAME_SWAP = 0x00000002
    swap(os.fsencode(old), os.fsencode(new), RENAME_SWAP)


if __name__ == "__main__":
    # Read large Wine libraries in fewer calls, still comparing every byte.
    filecmp.BUFSIZE = 256 * 1024
    source, stage = (Path(arg).resolve() for arg in sys.argv[1:])
    for folder in ("bin", "lib"):
        reuse(source / folder, stage / folder)
