#!/usr/bin/env python3
"""Move an install made under the theme's first name, my-kde, to the name it has since 3.0.0, asya-kde.

    rename.py begin OLD_STATE STATE    the state folder and every marked file, before anything is installed
    rename.py panels APPLETSRC         the widgets on the panels; the shell must be stopped (it saves on quit)
    rename.py stale MANIFEST           print the installed files of the old name that can go now
    rename.py forget MANIFEST PATH...  take paths out of the manifest

install.sh runs these once (migrate_* there). Nothing the user set is lost: the state folder (the
settings to put back on --uninstall, the manifest) moves whole, the panels keep their widgets with
their settings, and the marks by which the other scripts know their own blocks and files change in
place. The settings themselves (colour scheme, icons, decoration...) are written by the components, as on
every run. Old files stay until the new ones are in use. Every step may run again: a run cut short is
finished by the next one (STATE/renaming says it is not done).
"""
import glob
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, os.pardir, "common"), os.path.join(HERE, os.pardir, "apps")]
from safe_write import write_text  # noqa: E402

OLD, NEW = "my-kde", "asya-kde"
# longest first where one holds another; each is a name only the theme used
NAMES = (("org.mykde.", "org.asyakde."), ("X-MyKDE-", "X-AsyaKDE-"), ("myKde", "asyaKde"))
OLD_PLUGIN = "org.mykde.theme"          # the JetBrains plugin's id
OLD_FILE = re.compile(r"(^|[/.-])my-kde|(^|/)org\.mykde\.")

HOME = os.path.expanduser("~")
CONF = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
DATA = os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share")


def new_name(text):
    for a, b in NAMES:
        text = text.replace(a, b)
    return text.replace(OLD, NEW)


def read(path):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except (FileNotFoundError, IsADirectoryError, UnicodeDecodeError):
        return None


def edit(path, change):
    old = read(path)
    if old is None:
        return False
    new = change(old)
    if new == old:
        return False
    write_text(path, new, newline="")
    return True


def marks(text):
    """Only the lines that mark a block or a file as ours; the user's own lines are not touched."""
    out = []
    for line in text.splitlines(True):
        t = line.strip()
        if (t.startswith(("/* my-kde: ", "/* my-kde begin", "/* my-kde end", "// my-kde begin", "// my-kde end",
                          "<!-- my-kde: ", "X-MyKDE-"))):
            line = new_name(line)
        out.append(line)
    return "".join(out)


def marked_files():
    yield from (os.path.join(CONF, d, "gtk.css") for d in ("gtk-3.0", "gtk-4.0"))
    yield from glob.glob(os.path.join(glob.escape(DATA), "kxmlgui5", "konsole", "*.rc"))
    yield from (os.path.join(DATA, "applications", n)
                for n in ("org.kde.dolphin.desktop", "org.keepassxc.KeePassXC.desktop"))
    from apps import firefox_profiles
    for prof in firefox_profiles():
        yield os.path.join(prof, "user.js")
        yield os.path.join(prof, "chrome", "userChrome.css")


def begin(old_state, state):
    if os.path.isdir(old_state):
        # the flag goes in before the move, so there is no moment at which a cut run is forgotten
        with open(os.path.join(old_state, "renaming"), "w", encoding="utf-8"):
            pass
        if os.path.isdir(state):
            left = [n for n in os.listdir(state) if n != "lock" and os.path.getsize(os.path.join(state, n))]
            if left:
                sys.exit("both %s and %s hold an install (%s): keep one of them" % (old_state, state, ", ".join(sorted(left))))
            for n in os.listdir(state):
                os.remove(os.path.join(state, n))
            os.rmdir(state)
        os.rename(old_state, state)
    # the release tool's private words
    a, b = os.path.join(CONF, OLD), os.path.join(CONF, NEW)
    if os.path.isdir(a) and not os.path.exists(b):
        os.rename(a, b)
    for path in marked_files():
        edit(path, marks)
    # Plasma's copy of the active global theme's defaults: it writes it only when a theme is applied
    for path in glob.glob(os.path.join(glob.escape(CONF), "kdedefaults", "*")):
        # (a pointer of our own drawing, dropped on 2026-12-11, has no new name)
        edit(path, lambda t: new_name(t.replace(OLD + "-cursors", "breeze_cursors")))
    # the pointer is chosen once (STATE/cursor): forgotten, c_cursors chooses it again under its new
    # name; where the user has picked another one since, it only counts as chosen
    cursor = os.path.join(state, "cursor")
    if (read(cursor) or "").strip() == OLD + "-macos":
        now = re.search(r"(?m)^cursorTheme=(.*)$", read(os.path.join(CONF, "kcminputrc")) or "")
        if now and now.group(1).strip() != OLD + "-macos":
            write_text(cursor, NEW + "-macos\n")
        else:
            os.remove(cursor)
    # the old plugin's line in each JetBrains IDE; the new one gets its own (jetbrains.py)
    for top in (os.path.join(glob.escape(CONF), "JetBrains", "*"),
                os.path.join(glob.escape(HOME), ".var", "app", "*", "config", "JetBrains", "*")):
        for path in glob.glob(os.path.join(top, "options", "pluginUpdateSources.xml")):
            try:
                root = ET.parse(path).getroot()
            except ET.ParseError:
                continue
            gone = False
            for box in root.iter("sources"):
                for e in box.findall("entry[@pluginId='%s']" % OLD_PLUGIN):
                    box.remove(e)
                    gone = True
            if gone:
                ET.indent(root, "  ")
                write_text(path, ET.tostring(root, encoding="unicode") + "\n")


def panels(path):
    """Our widgets' ids, our own keys, and our files' paths; nothing else on a line changes."""
    def change(text):
        out = []
        for line in text.split("\n"):
            key, eq, value = line.partition("=")
            if eq:
                key = re.sub(r"^myKde", "asyaKde", key)
                if key == "plugin" and value.startswith("org.mykde."):
                    value = new_name(value)
                elif "/wallpapers/my-kde" in value:
                    value = value.replace("/wallpapers/my-kde", "/wallpapers/asya-kde")
                line = key + eq + value
            out.append(line)
        return "\n".join(out)
    edit(path, change)


def relative(path):
    """The part of an installed path the theme chose: a my-kde in the user's own folders does not count."""
    for base in (DATA, CONF, HOME):
        if path.startswith(base.rstrip("/") + "/"):
            return path[len(base.rstrip("/")) + 1:]
    return ""


def freelens_waits():
    """Freelens was running and still has the old theme chosen: its file stays until a later run."""
    try:
        with open(os.path.join(CONF, "Freelens", "lens-user-store.json"), encoding="utf-8") as f:
            return json.load(f).get("preferences", {}).get("theme") == OLD
    except (OSError, ValueError, AttributeError):
        return False


def stale(manifest):
    waits = freelens_waits()
    for line in (read(manifest) or "").splitlines():
        if OLD_FILE.search(relative(line)) and not (waits and "/Freelens/" in line):
            print(line)


def forget(manifest, paths):
    gone = set(paths)
    edit(manifest, lambda t: "".join(l for l in t.splitlines(True) if l.rstrip("\n") not in gone))


def main(argv):
    if len(argv) == 3 and argv[0] == "begin":
        begin(argv[1], argv[2])
    elif len(argv) == 2 and argv[0] == "panels":
        panels(argv[1])
    elif len(argv) == 2 and argv[0] == "stale":
        stale(argv[1])
    elif len(argv) >= 2 and argv[0] == "forget":
        forget(argv[1], argv[2:])
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
