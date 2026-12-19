#!/usr/bin/env python3
"""Lockr: explain a lockfile diff in plain English.

Supports package-lock.json, pnpm-lock.yaml, yarn.lock, Cargo.lock, poetry.lock
and requirements.txt. Standard library only.
"""

import argparse
import json
import os
import re
import unicodedata
import subprocess
import sys

__version__ = "1.0.0"

FORMATS = ("npm", "pnpm", "yarn", "cargo", "poetry", "requirements")
FILENAMES = {
    "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
    "cargo.lock": "cargo",
    "poetry.lock": "poetry",
}


# ---------------------------------------------------------------- parsers
# Every parser returns {package name: {version: source}}. "source" is a string made from the
# resolved URL, integrity hash, registry or checksum when the lockfile has them, else "".

def _add(result, name, version, source=""):
    """Record name@version. Every distinct source seen for it is kept, empty ones too, so one changed copy cannot hide."""
    if not (name and version):
        return
    sources = result.setdefault(name, {}).setdefault(version, [])
    if source not in sources:
        sources.append(source)
        sources.sort()


def _src(info):
    return " ".join(filter(None, [info.get("resolved"), info.get("integrity")]))


def parse_npm(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("not a package-lock.json (top level is not an object)")
    result = {}
    packages = data.get("packages")
    if isinstance(packages, dict):
        for key, info in packages.items():
            if not key or not isinstance(info, dict) or "node_modules/" not in key:
                continue
            if info.get("link"):
                continue
            # The name comes from the path, never from the "name" field, which a lockfile can fake.
            name = key.rsplit("node_modules/", 1)[1]
            _add(result, name, info.get("version"), _src(info))
    else:
        def walk(deps):
            for name, info in (deps if isinstance(deps, dict) else {}).items():
                if isinstance(info, dict):
                    _add(result, name, info.get("version"), _src(info))
                    walk(info.get("dependencies"))
        walk(data.get("dependencies"))
    return result


_PNPM_AT = re.compile(r"^(@[^/@]+/[^/@]+|[^/@]+)@([^(\s]+)")
_PNPM_SLASH = re.compile(r"^(@[^/]+/[^/]+|[^/]+)/(\d[^/_(\s]*)")


def parse_pnpm(text):
    result = {}
    section = None
    pending = None

    def flush():
        if pending:
            _add(result, pending[0], pending[1], pending[2])

    for line in text.splitlines():
        if line and not line.startswith(" "):
            flush()
            pending = None
            section = line.rstrip(":").strip()
            continue
        if section != "packages":
            continue
        if re.match(r"^  \S", line) and line.rstrip().endswith(":"):
            flush()
            key = line.strip()[:-1].strip("'\"")
            key = key[1:] if key.startswith("/") else key
            m = _PNPM_AT.match(key) or _PNPM_SLASH.match(key)
            pending = [m.group(1), m.group(2), ""] if m else None
            continue
        m = re.match(r"^    resolution:\s*(.*)$", line)
        if m and pending:
            pending[2] = m.group(1).strip()
    flush()
    return result


def parse_yarn(text):
    result = {}
    cur = None

    def flush():
        if cur and cur["name"] and cur["version"]:
            _add(result, cur["name"], cur["version"], " ".join(cur["src"]))

    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        if not line.startswith(" ") and line.rstrip().endswith(":"):
            flush()
            name = None
            for spec in line.rstrip()[:-1].split(","):
                spec = spec.strip().strip('"')
                at = spec.find("@", 1)
                if at > 0:
                    name = spec[:at]
                    break
            cur = {"name": name, "version": None, "src": []}
            continue
        if cur is None:
            continue
        m = re.match(r'^\s+version:?\s+"?([^"\s]+)"?\s*$', line)
        if m:
            cur["version"] = m.group(1)
            continue
        m = re.match(r'^\s+(resolved|integrity|checksum|resolution):?\s+"?(.+?)"?\s*$', line)
        if m:
            cur["src"].append(m.group(2))
    flush()
    return result


def _toml_blocks(text):
    for block in re.split(r"^\[\[package\]\]\s*$", text, flags=re.MULTILINE)[1:]:
        head = re.split(r"^\[", block, maxsplit=1, flags=re.MULTILINE)[0]
        name = re.search(r'^name\s*=\s*"([^"]+)"', head, re.MULTILINE)
        version = re.search(r'^version\s*=\s*"([^"]+)"', head, re.MULTILINE)
        if name and version:
            yield name.group(1), version.group(1), head, block


def parse_cargo(text):
    result = {}
    for name, version, head, _ in _toml_blocks(text):
        parts = []
        for key in ("source", "checksum"):
            m = re.search(r'^%s\s*=\s*"([^"]*)"' % key, head, re.MULTILINE)
            if m:
                parts.append(m.group(1))
        _add(result, name, version, " ".join(parts))
    return result


def parse_poetry(text):
    result = {}
    for name, version, _, block in _toml_blocks(text):
        parts = sorted(set(re.findall(r'hash\s*=\s*"([^"]+)"', block)))
        src = re.search(r"^\[package\.source\](.*?)(?=^\[|\Z)", block, re.MULTILINE | re.DOTALL)
        if src:
            parts += re.findall(r'^(?:url|reference|resolved_reference)\s*=\s*"([^"]*)"', src.group(1), re.MULTILINE)
        _add(result, name, version, " ".join(parts))
    return result


def normalize_py_name(name):
    return re.sub(r"[-_.]+", "-", name).lower()


_NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*")
_DIRECT_REF = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*@\s*(\S.*)$")
_SPECIFIER = re.compile(r"^(?:(?:~=|===|==|!=|<=|>=|<|>)\s*[\w.*+!-]+\s*,?\s*)+$")
_OPTION = re.compile(r"^(--?[A-Za-z][\w-]*)(?:[=\s]+(.*))?$")
_URL_LINE = re.compile(r"^(?:[A-Za-z][\w+.-]*://|git\+)")


def _join_continuations(text):
    """Join "\\" continuation lines (pip-compile writes each --hash on its own line).

    Like pip, a comment line never continues onto the next line, so a trailing backslash
    in a comment cannot hide the requirement below it.
    """
    lines, pending = [], ""
    for raw in text.splitlines():
        body = raw.rstrip()
        is_comment = body.lstrip().startswith("#") or re.search(r"\s#", body.rstrip("\\").rstrip()) is not None
        if body.endswith("\\") and not is_comment:
            pending += body[:-1].rstrip() + " "
            continue
        lines.append(pending + raw.lstrip() if pending else raw)
        pending = ""
    if pending:
        lines.append(pending)
    return lines


def parse_requirements(text):
    """Pinned versions, plus option lines (-i, --index-url, -e ...), URL lines and direct refs as their own entries."""
    result = {}
    for raw in _join_continuations(text):
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        m = _OPTION.match(line)
        if m:
            _add(result, "option " + m.group(1), (m.group(2) or "").strip() or "(set)")
            continue
        if _URL_LINE.match(line):
            egg = re.search(r"[#&]egg=([\w.-]+)", line)
            _add(result, "url " + (egg.group(1) if egg else line.split("#")[0]), line)
            continue
        opts = ""
        om = re.search(r"\s(--[A-Za-z][\w-]*)", line)
        if om:
            opts = line[om.start():].strip()
            line = line[:om.start()].strip()
        marker = ""
        mm = re.search(r"\s;\s*(.*)$", line)  # a marker needs whitespace before ';' (a URL may contain ';')
        if mm:
            marker = mm.group(1).strip()
            line = line[:mm.start()].strip()
        source = " ".join(filter(None, ["; " + marker if marker else "", opts]))
        m = _DIRECT_REF.match(line)
        if m:
            _add(result, "url " + normalize_py_name(m.group(1)), m.group(2).strip(), source)
            continue
        m = _NAME.match(line)
        if not m:
            _add(result, "unparsed " + line, line, source)
            continue
        name = normalize_py_name(m.group(1))
        rest = line[m.end():].strip()
        exact = re.match(r"^===?\s*([^\s,]+)$", rest)
        if not rest:
            _add(result, name, "unpinned", source)
        elif exact:
            _add(result, name, exact.group(1), source)
        elif _SPECIFIER.match(rest):
            _add(result, name, re.sub(r"\s+", "", rest), source)
        else:
            _add(result, "url " + name, rest, source)
    return result


PARSERS = {
    "npm": parse_npm,
    "pnpm": parse_pnpm,
    "yarn": parse_yarn,
    "cargo": parse_cargo,
    "poetry": parse_poetry,
    "requirements": parse_requirements,
}


def detect_format(name, text):
    base = os.path.basename(name or "").lower()
    if base in FILENAMES:
        return FILENAMES[base]
    if base.endswith(".txt") or base.startswith("requirements"):
        return "requirements"
    if base.endswith(".json"):
        return "npm"
    head = text.lstrip()[:600]
    if head.startswith("{"):
        return "npm"
    if "lockfileVersion:" in head:
        return "pnpm"
    if "yarn lockfile" in head or "__metadata:" in text[:2000]:
        return "yarn"
    if "[[package]]" in text:
        return "poetry" if "Poetry" in head or "content-hash" in text else "cargo"
    return "requirements"


# ---------------------------------------------------------------- versions

def version_key(version):
    """Sort key for a version string, or None if it is not a plain version."""
    m = re.match(r"^v?(\d+(?:\.\d+)*)(.*)$", version)
    if not m:
        return None
    nums = tuple(int(n) for n in m.group(1).split("."))
    nums = nums + (0,) * (3 - len(nums))
    rest = m.group(2)
    pre = rest.startswith("-") or bool(re.match(r"^\.?(a|b|c|rc|alpha|beta|dev|pre)\d*", rest, re.IGNORECASE))
    return (nums, 0 if pre else 1, rest)


def classify(old, new):
    """Return (kind, is_major, note) for a version change."""
    ko, kn = version_key(old), version_key(new)
    if ko is None or kn is None:
        return "changed", False, ""
    if ko == kn:
        return "changed", False, ""
    kind = "upgraded" if kn > ko else "downgraded"
    no, nn = ko[0], kn[0]
    major = no[0] != nn[0]
    note = ""
    if not major and no[0] == 0 and nn[0] == 0 and no[1] != nn[1]:
        note = "0.x minor bump, may be breaking"
    return kind, major, note


# ---------------------------------------------------------------- diff

def _escape_char(ch):
    o = ord(ch)
    if o < 0x100:
        return "\\x%02x" % o
    return "\\u%04x" % o if o < 0x10000 else "\\U%08x" % o


def clean(value, keep=""):
    """Escape control, bidi, zero-width and line-separator characters.

    Untrusted text must not be able to rewrite the terminal or hide content.
    Characters listed in `keep` are left alone.
    """
    out = []
    for ch in str(value):
        o = ord(ch)
        bad = o < 0x20 or 0x7F <= o <= 0x9F or o in (0x2028, 0x2029) or unicodedata.category(ch) == "Cf"
        out.append(_escape_char(ch) if bad and ch not in keep else ch)
    return "".join(out)


def _as_map(packages):
    """Accept {name: set of versions} as well as {name: {version: source}}."""
    return {n: (v if isinstance(v, dict) else dict.fromkeys(v, [""])) for n, v in packages.items()}


def _sources(value):
    """Sorted list of distinct sources; accepts a list or a single string."""
    return sorted(set([value] if isinstance(value, str) else value))


def _vkey(v):
    return version_key(v) or ((0,), 0, v)


KINDS = ("added", "removed", "upgraded", "downgraded", "changed", "source_changed")


def diff_locks(old, new):
    """Compare two package maps and return a result dict."""
    old, new = _as_map(old), _as_map(new)
    out = {k: [] for k in KINDS}
    for name in sorted(set(old) | set(new)):
        o, n = old.get(name, {}), new.get(name, {})
        if not o:
            for v in sorted(n):
                out["added"].append({"name": name, "version": v})
            continue
        if not n:
            for v in sorted(o):
                out["removed"].append({"name": name, "version": v})
            continue
        for v in sorted(set(o) & set(n)):
            old_s, new_s = _sources(o[v]), _sources(n[v])
            if old_s != new_s:
                out["source_changed"].append({
                    "name": name, "version": v, "old_sources": old_s, "new_sources": new_s,
                    "removed_sources": [x for x in old_s if x not in new_s],
                    "added_sources": [x for x in new_s if x not in old_s],
                    "risk": "high",
                })
        gone = sorted(set(o) - set(n), key=_vkey)
        came = sorted(set(n) - set(o), key=_vkey)
        pairs = min(len(gone), len(came))
        for i in range(pairs):
            frm, to = gone[i], came[i]
            kind, major, note = classify(frm, to)
            out[kind].append({"name": name, "from": frm, "to": to, "major": major, "note": note})
        for v in gone[pairs:]:
            out["removed"].append({"name": name, "version": v, "note": "extra copy"})
        for v in came[pairs:]:
            out["added"].append({"name": name, "version": v, "note": "extra copy"})
    out["summary"] = {k: len(out[k]) for k in KINDS}
    out["summary"]["major"] = sum(1 for k in ("upgraded", "downgraded") for e in out[k] if e["major"])
    return out


def render_text(result, label):
    label = clean(label)
    s = result["summary"]
    total = sum(s[k] for k in KINDS)
    if total == 0:
        return "%s: no package changes.\n" % label
    parts = []
    for key in ("source_changed",) + KINDS[:5]:
        if s[key]:
            parts.append("%d %s" % (s[key], key.replace("_", " ")))
    head = "%s: %s" % (label, ", ".join(parts))
    if s["major"]:
        head += " (%d major)" % s["major"]
    lines = [head, ""]

    def section(title, entries, fmt):
        if entries:
            lines.append(title)
            lines.extend("  " + fmt(e) for e in entries)
            lines.append("")

    def move(e):
        tag = "  MAJOR" if e.get("major") else ""
        note = "  (%s)" % clean(e["note"]) if e.get("note") else ""
        return "%s %s -> %s%s%s" % (clean(e["name"]), clean(e["from"]), clean(e["to"]), tag, note)

    def plain(e):
        note = "  (%s)" % clean(e["note"]) if e.get("note") else ""
        return "%s %s%s" % (clean(e["name"]), clean(e["version"]), note)

    if result["source_changed"]:
        lines.append("SOURCE CHANGED at the same version (high risk, check this first):")
        for e in result["source_changed"]:
            lines.append("  %s %s" % (clean(e["name"]), clean(e["version"])))
            for x in e["removed_sources"]:
                lines.append("    removed: %s" % (clean(x) or "(none)"))
            for x in e["added_sources"]:
                lines.append("    added:   %s" % (clean(x) or "(none)"))
        lines.append("")
    majors_up = [e for e in result["upgraded"] if e["major"]]
    minors_up = [e for e in result["upgraded"] if not e["major"]]
    section("Major upgrades (read the changelog):", majors_up, move)
    section("Upgraded:", minors_up, move)
    section("Downgraded:", result["downgraded"], move)
    section("Changed:", result["changed"], lambda e: "%s %s -> %s" % (clean(e["name"]), clean(e["from"]), clean(e["to"])))
    section("Added:", result["added"], plain)
    section("Removed:", result["removed"], plain)
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- input

def git_show(repo, rev, path):
    proc = subprocess.run(
        ["git", "-C", repo, "show", "%s:%s" % (rev, path)], capture_output=True, text=True, errors="replace"
    )
    if proc.returncode != 0:
        raise RuntimeError("git show %s:%s failed: %s" % (rev, path, proc.stderr.strip()))
    return proc.stdout


def read_file(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="lockr",
        description="Explain a lockfile diff in plain English.",
        epilog="Examples:\n  lockr old/package-lock.json new/package-lock.json\n"
        "  lockr --rev HEAD~1 package-lock.json",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("files", nargs="+", help="OLD NEW, or just FILE together with --rev")
    p.add_argument("--rev", help="compare FILE at this git revision (old) against the working copy (new)")
    p.add_argument("--new-rev", help="with --rev, compare against this revision instead of the working copy")
    p.add_argument("--repo", default=".", help="git repository for --rev (default: current directory)")
    p.add_argument("--format", choices=FORMATS, help="force the lockfile format")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.add_argument("--version", action="version", version="lockr " + __version__)
    return p.parse_args(argv)


def load_sources(args):
    if args.rev:
        if len(args.files) != 1:
            raise ValueError("with --rev, give exactly one FILE")
        path = args.files[0]
        old = git_show(args.repo, args.rev, path)
        if args.new_rev:
            new = git_show(args.repo, args.new_rev, path)
            label = "%s (%s -> %s)" % (path, args.rev, args.new_rev)
        else:
            new = read_file(path if os.path.isabs(path) else os.path.join(args.repo, path))
            label = "%s (%s -> working copy)" % (path, args.rev)
        return path, old, new, label
    if len(args.files) != 2:
        raise ValueError("give two files (OLD NEW), or one FILE with --rev")
    old_path, new_path = args.files
    return new_path, read_file(old_path), read_file(new_path), "%s -> %s" % (old_path, new_path)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        name, old_text, new_text, label = load_sources(args)
        fmt = args.format or detect_format(name, new_text or old_text)
        parser = PARSERS[fmt]
        try:
            result = diff_locks(parser(old_text), parser(new_text))
        except ValueError:
            raise
        except Exception as exc:  # a malformed file must give one clear line, never a traceback
            raise ValueError("cannot read this as a %s lockfile (%s)" % (fmt, type(exc).__name__))
    except (OSError, RuntimeError, ValueError) as exc:
        print("lockr: %s" % exc, file=sys.stderr)
        return 1
    if args.json:
        result["format"] = fmt
        result["compared"] = label
        out = json.dumps(result, indent=2) + "\n"
    else:
        out = render_text(result, "%s [%s]" % (label, fmt))
    try:
        sys.stdout.write(out)
        sys.stdout.flush()
    except BrokenPipeError:
        # The reader (head, less) went away. Stop quietly and keep Python from complaining at exit.
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("lockr: interrupted", file=sys.stderr)
        sys.exit(130)
