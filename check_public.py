"""Check what will actually go into a commit. Never print matching contents."""
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
TEMPLATE = "Togashi-LLM/env.local.example"
BLOCKED_DIRS = {
    "data", "docs", "tmp", "build", "dist", "coverage", "node_modules", "web_assets",
    "web_snapshots", "ocr_corpus", "studio-engine", "voices", ".venv", "__pycache__",
}
SENSITIVE = re.compile(
    r"(?:-----BEGIN (?:\w+ )?PRIVATE KEY-----|github_pat_[\w]{32,}|gh[pousr]_[\w]{30,}"
    r"|sk-[\w-]{24,}|AIza[\w-]{33}|AKIA[A-Z0-9]{16}|https?://[^/\s:@]+:[^/\s@]+@"
    r"|[a-z]:[\\/]Users[\\/]|/(?:Users|home)/[^/\s]+/)"
    r"|^[ \t]*(?:export[ \t]+)?(?:\w+_)?(?:API_KEYS?(?:_\d+)?|SECRET|PASSWORD|TOKEN)[ \t]*=[ \t]*['\"]?[\w.-]{16,}",
    re.IGNORECASE | re.MULTILINE,
)


def git(*args, data=None):
    return subprocess.run(["git", *args], cwd=ROOT, input=data, stdout=subprocess.PIPE,
                          check=True).stdout


def inspect(path, mode, content):
    file = PurePosixPath(path)
    if mode not in ("100644", "100755"):
        return "link or special entry"
    if BLOCKED_DIRS.intersection(part.lower() for part in file.parts[:-1]):
        return "local data"
    if path == TEMPLATE:
        for line in content.decode("utf-8-sig").splitlines():
            if line.strip() and not line.startswith("#") and not re.fullmatch(
                    r"SARASHINA_API_KEYS?(?:_\d+)?=", line.strip()):
                return "non-empty or unexpected template setting"
    elif file.name.startswith((".env", "env.")):
        return "environment settings"
    if len(content) > 1_000_000 or b"\x00" in content:
        return "binary or unusually large file"
    if SENSITIVE.search(content.decode("utf-8-sig")):
        return "possible credential or local path"
    return None


def main():
    if Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve() != ROOT:
        sys.exit("Run inside the standalone publication repository.")
    entries = {}
    for row in git("ls-files", "--stage", "-z").split(b"\0"):
        if not row:
            continue
        info, name = row.split(b"\t", 1)
        mode, oid, stage = info.decode().split()
        if stage != "0":
            sys.exit("Resolve index conflicts first.")
        entries[name.decode("utf-8")] = mode, oid
    if not entries:
        sys.exit("No files in the Git index. Stage the files first.")

    # Also check force-added files. Read indexed bytes even if the worktree differs.
    names = b"".join(s.encode() + b"\0" for s in entries)
    result = subprocess.run(["git", "check-ignore", "--no-index", "--stdin", "-z"],
                            cwd=ROOT, input=names, stdout=subprocess.PIPE)
    if result.returncode not in (0, 1):
        sys.exit("Cannot check ignore rules.")
    ignored = set(result.stdout.decode().split("\0"))
    errors = []
    blobs = git("cat-file", "--batch", data=b"".join(oid.encode()+b"\n" for _, oid in entries.values()))
    pos = 0
    for name, (mode, oid) in entries.items():
        end = blobs.index(b"\n", pos)
        actual, kind, size = blobs[pos:end].decode().split()
        if actual != oid or kind != "blob":
            sys.exit("Unexpected index object.")
        pos = end + 1 + int(size) + 1
        try:
            problem = "ignored file in index" if name in ignored else inspect(name, mode, blobs[end+1:pos-1])
        except UnicodeError:
            problem = "not UTF-8 text"
        if problem:
            errors.append(f"{name} ({problem})")
    if errors:
        sys.exit("\n".join(errors))
    print(f"Checked {len(entries)} indexed files.")


if __name__ == "__main__":
    main()
