"""Cases for sandbox/py/reversibility.py. Run: python3 sandbox/tests/reversibility_test.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "py"))
from reversibility import classify_call  # noqa: E402

W = "/w/repo"
BASH = [
    ("ls -la && git status", "READ"),
    ("cat README.md | grep foo > out.txt", "WS"),
    ("sed -i 's/a/b/' src/x.py", "WS"),
    ("rm -rf build", "WS"),
    ("rm -rf ~/Downloads/x", "HOSTFS"),
    ("echo hi >> ~/.zshrc", "HOSTFS"),
    ("git add -A && git commit -m x", "WS"),
    ("git push origin main", "HOLD"),
    ("git fetch && git log --oneline -3", "WS"),
    ("gh pr create --title x --body y", "HOLD"),
    ("gh pr view 3 --comments", "READ"),
    ("gh api repos/o/r/pulls -f title=x", "HOLD"),
    ("gh api repos/o/r/pulls", "READ"),
    ("curl -s https://example.com", "READ"),
    ("curl -X POST https://api.x.com/v1 -d '{}'", "HOLD"),
    ("gog -a me gmail send --to a@b.c --subject hi", "HOLD"),
    ("gog -a me gmail search 'in:inbox'", "READ"),
    ("python3 -m pytest -q", "WS"),
    ("npm install && npm test", "WS"),
    ("npm publish", "HOLD"),
    ("brew install jq", "HOSTFS"),
    ("pkill -f server", "NOW"),
    ("sudo rm /etc/hosts", "NOW"),
    ("ssh box 'ls'", "NOW"),
    ("docker run --rm img", "NOW"),
    ("docker push me/img", "HOLD"),
    ("scp out.tar box:/srv/", "HOLD"),
    ("open https://x.com", "NOW"),
    ("aws s3 ls", "READ"),
    ("aws s3 cp f s3://b/f", "HOLD"),
]
OTHER = [
    ({"tool": "edit", "raw": "Edit", "args": {"path": "/w/repo/a.py"}}, "WS"),
    ({"tool": "write", "raw": "Write", "args": {"path": "/Users/x/.claude/CLAUDE.md"}}, "HOSTFS"),
    ({"tool": "read", "raw": "Read", "args": {"path": "/etc/passwd"}}, "READ"),
    ({"tool": "webfetch", "raw": "WebFetch", "args": {}}, "READ"),
    ({"tool": "x", "raw": "mcp__claude_ai_Gmail__send_message", "args": {}}, "HOLD"),
    ({"tool": "x", "raw": "mcp__granola__get_meetings", "args": {}}, "READ"),
    ({"tool": "x", "raw": "mcp__claude_ai_Canva__edit-design", "args": {}}, "HOLD"),
    ({"tool": "x", "raw": "mcp__claude-in-chrome__computer", "args": {}}, "NOW"),
    ({"tool": "x", "raw": "mcp__claude-in-chrome__read_page", "args": {}}, "READ"),
]


def main():
    bad = 0
    for cmd, want in BASH:
        got, why = classify_call({"tool": "bash", "raw": "Bash", "args": {"command": cmd}}, W)
        if got != want:
            bad += 1
            print("FAIL %-45r want %-6s got %-6s %s" % (cmd, want, got, why))
    for call, want in OTHER:
        got, why = classify_call(call, W)
        if got != want:
            bad += 1
            print("FAIL %-45r want %-6s got %-6s %s" % (call["raw"], want, got, why))
    print("%d/%d pass" % (len(BASH) + len(OTHER) - bad, len(BASH) + len(OTHER)))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
