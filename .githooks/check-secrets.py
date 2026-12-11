"""Check staged content without printing any credential values."""

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath


KNOWN_SECRET = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{30,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}|sk-(?:proj-)?[A-Za-z0-9_-]{24,}"
    r"|xox[baprs]-[A-Za-z0-9-]{12,}|AIza[A-Za-z0-9_-]{35})\b"
    r"|-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"
)
CREDENTIAL = re.compile(
    r"""(?ix) ^[ \t]*(?:export[ \t]+)?["']?[\w.-]*
    (?:password|passwd|pwd|api[_-]?key|access[_-]?token|client[_-]?secret|secret[_-]?key)
    ["']?[ \t]*[:=][ \t]*(?:"([^"\r\n]+)"|'([^'\r\n]+)'|([^\s#;,]+))"""
)
ACCOUNT = re.compile(r"""(?i)(?<![\w-])(?:login|account[_-]?(?:id|login))["']?[ \t]*[:=][ \t]*["']?[1-9][0-9]{5,19}\b""")
PLACEHOLDER = re.compile(
    r"(?i)^(?:none|null|true|false|redacted|placeholder|example|changeme"
    r"|(?:your|example|dummy|replace[_-]?me|test)[_-][\w-]+|\$\{[\w]+\}|<[\w -]+>)$"
)


def git(*args):
    return subprocess.check_output(["git", *args])


def private_path(name):
    path = PurePosixPath(name.lower())
    basename = path.name
    return (
        path.parts[0] == ".local"
        or path.parts[-2:] == (".aws", "credentials")
        or basename in {
            ".env", ".git-credentials", ".netrc", "_netrc", "credentials.json",
            "secrets.json", "accounts.dat", "id_rsa", "id_ed25519",
        }
        or basename.startswith(".env.") and basename not in {
            ".env.example", ".env.sample", ".env.template",
        }
        or path.suffix in {".pem", ".key", ".p12", ".pfx"}
    )


def staged_text(blob):
    if blob.startswith((b"\xff\xfe", b"\xfe\xff")):
        return blob.decode("utf-16", errors="replace")
    if b"\x00" in blob:
        return ""
    return blob.decode("utf-8-sig", errors="replace")


def main():
    staged = git("diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z", "--")
    local_login_path = Path(__file__).resolve().parents[1] / ".local" / "mt5-demo-login.txt"
    local_login = local_login_path.read_bytes().strip() if local_login_path.is_file() else b""
    login_pattern = None
    if re.fullmatch(rb"[1-9][0-9]{0,19}", local_login):
        login_pattern = re.compile(r"(?<![0-9])" + local_login.decode("ascii") + r"(?![0-9])")

    blocked = False
    for encoded_name in filter(None, staged.split(b"\0")):
        name = encoded_name.decode("utf-8")
        safe_name = KNOWN_SECRET.sub("[redacted]", name)
        if login_pattern:
            safe_name = login_pattern.sub("[redacted]", safe_name)
        if private_path(name):
            print(f"{safe_name!r}: private credential file", file=sys.stderr)
            blocked = True
            continue
        contents = staged_text(git("cat-file", "blob", ":" + name))
        for line_number, line in enumerate(contents.splitlines(), 1):
            if KNOWN_SECRET.search(line):
                reason = "known secret format"
            elif ACCOUNT.search(line) or (login_pattern and login_pattern.search(line)):
                reason = "literal account number"
            else:
                match = CREDENTIAL.match(line)
                value = next((part for part in match.groups() if part is not None), "") if match else ""
                if not value or PLACEHOLDER.fullmatch(value):
                    continue
                if not match.group(1) and not match.group(2) and not re.fullmatch(r"[\w+/!@.$%=-]+", value):
                    continue
                reason = "possible literal credential"
            print(f"{safe_name!r}:{line_number}: {reason}", file=sys.stderr)
            blocked = True
    if blocked:
        print("Commit blocked by the staged secret check.", file=sys.stderr)
    return int(blocked)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        sys.exit("Secret check could not read the Git index or local settings. Commit blocked.")
