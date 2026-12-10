"""The published package must not contain secrets, private hosts or local paths."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = [p for p in ROOT.rglob("*") if p.is_file() and p.suffix in {".py", ".md", ".toml", ".txt", ".cfg"}
         and not any(part in {".git", ".venv", "dist", "build", ".pytest_cache"} for part in p.parts)
         and p.name != Path(__file__).name]

FORBIDDEN = [
    (re.compile(r"sk-agione-[A-Za-z0-9]{8,}"), "real-looking API key"),
    (re.compile(r"\bek_[A-Za-z0-9_-]{16,}"), "real-looking client secret"),
    (re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{20,}"), "third-party API key"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "cloud access key"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
    (re.compile(r"/Users/|/home/[a-z]|C:\\\\Users"), "local path"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "IP address"),
    (re.compile(r"/internal/"), "internal endpoint"),
    (re.compile(r"sslip\.io|\.run\.app|\.onrender\.com"), "non-public host"),
    (re.compile(r"(?i)elevenlabs|anthropic|deepgram|dashscope|vertex"), "backend vendor name"),
]
ALLOWED_IPS = {"127.0.0.1", "0.0.0.0"}


def test_no_sensitive_content():
    problems = []
    for path in FILES:
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern, what in FORBIDDEN:
            for m in pattern.finditer(text):
                if what == "IP address" and m.group(0) in ALLOWED_IPS:
                    continue
                problems.append(f"{path.relative_to(ROOT)}: {what}: {m.group(0)[:12]}…")
    assert not problems, "\n".join(problems)


def test_only_public_hosts():
    hosts = set()
    for path in FILES:
        hosts.update(re.findall(r"(?:https?|wss?)://([A-Za-z0-9.-]+)", path.read_text(encoding="utf-8", errors="replace")))
    allowed = {"realtime.agioneos.com", "127.0.0.1", "localhost", "example.test", "staging.example.com",
               "example.com", "docs.livekit.io", "docs.pipecat.ai", "pypi.org"}
    hosts = {h for h in hosts if h.strip(".")}  # skip placeholders such as https://...
    assert hosts <= allowed, sorted(hosts - allowed)
