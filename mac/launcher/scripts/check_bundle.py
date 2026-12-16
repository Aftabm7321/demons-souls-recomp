#!/usr/bin/env python3
"""Fail when a launcher bundle carries anything from the game.

    python3 mac/launcher/scripts/check_bundle.py [--max-mb N] <bundle.app | .dmg | .AppImage | folder | file> ...

The launcher ships no game code or data: it finds the player's own disc and
builds at runtime. This walks each bundle (a .dmg is attached read-only
first, an .AppImage is unpacked with its own --appimage-extract into a temp
folder, a bare file such as DemonsSoulsLauncher.exe is checked on its own)
and rejects, by name: executables and archives of the game (EBOOT*,
*.self, *.sprx, *.prx, *.elf, *.pkg, *.psarc, *.pup, *.iso, PARAM.SFO,
BLUS30443*, BLES00932*, BCJS30022*), keys and licences (*.rap, *.rif, act.dat, *.edat, *keys*.txt, *.dkey), the game's
art and sound (ICON0*, PIC0*, PIC1*, PIC2*, SND0*), saves (*.sav), lifted
output (recompiled/, jobmods/, spu_recomp.*); by content: SCE/PSF/PKG/PSAR
headers and PowerPC or SPU ELF files; and any file over 16 MB (--max-mb N
changes that for the arguments after it: the launcher binary itself is larger).
Standard library only.
"""
import fnmatch, os, shutil, subprocess, sys, tempfile

NAMES = ["eboot*", "*.self", "*.sprx", "*.prx", "*.elf", "*.pkg", "*.psarc", "*.pup", "*.iso",
         "param.sfo", "blus30443*", "bles00932*", "bcjs30022*", "*.dkey", "*.rap", "*.rif", "act.dat", "*.edat", "*keys*.txt", "data.bin", "icon0*", "pic0*",
         "pic1*", "pic2*", "snd0*", "*.sav", "spu_recomp.*", "ppu_recomp*"]
DIRS = ["recompiled", "jobmods", "dev_hdd0", "dev_flash", "ps3_game", "usrdir", "keys", "savedata"]
MAGIC = [b"SCE\0", b"\0PSF", b"\x7fPKG", b"PSAR"]
EM_PPC64, EM_SPU = 21, 23
MAX = 16 << 20


def file_problems(p, n, max_bytes):
    low = n.lower()
    if any(fnmatch.fnmatch(low, pat) for pat in NAMES):
        yield p, "file name"
        return
    try:
        size = os.path.getsize(p)
        with open(p, "rb") as f:
            head = f.read(64)
    except OSError:
        return
    if size > max_bytes:
        yield p, f"{size >> 20} MB"
    if any(head.startswith(m) for m in MAGIC):
        yield p, "PS3 file header"
    if head.startswith(b"\x7fELF") and len(head) >= 20:
        be = head[5] == 2
        em = int.from_bytes(head[18:20], "big" if be else "little")
        if em in (EM_PPC64, EM_SPU):
            yield p, "PowerPC/SPU ELF"


def problems(root, max_bytes=MAX):
    if os.path.isfile(root):
        yield from file_problems(root, os.path.basename(root), max_bytes)
        return
    for d, dirs, files in os.walk(root):
        for n in dirs:
            if n.lower() in DIRS:
                yield os.path.join(d, n), "folder name"
        for n in files:
            yield from file_problems(os.path.join(d, n), n, max_bytes)


def check(path, max_bytes=MAX):
    if path.endswith(".dmg"):
        mnt = tempfile.mkdtemp()
        subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mnt, path], check=True, capture_output=True)
        try:
            return list(problems(mnt, max_bytes))
        finally:
            subprocess.run(["hdiutil", "detach", mnt], capture_output=True)
    if path.endswith(".AppImage"):
        # its own runtime unpacks it (squashfs-root in the current folder): in a temp folder, then the
        # AppImage file itself is checked too
        tmp = tempfile.mkdtemp()
        try:
            subprocess.run([os.path.abspath(path), "--appimage-extract"], cwd=tmp, check=True, capture_output=True)
            found = list(problems(os.path.join(tmp, "squashfs-root"), max_bytes))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return found + list(file_problems(path, os.path.basename(path), max_bytes))
    return list(problems(path, max_bytes))


def main(args):
    if not args:
        print(__doc__)
        return 2
    bad = 0
    max_bytes = MAX
    it = iter(args)
    for a in it:
        if a == "--max-mb":
            max_bytes = int(next(it)) << 20
            continue
        found = check(a, max_bytes)
        for p, why in found:
            print(f"REJECT {p}: {why}")
        bad += len(found)
        print(f"{a}: {'clean' if not found else f'{len(found)} problem(s)'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
