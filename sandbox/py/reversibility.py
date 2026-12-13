"""Reversibility of agent tool calls (Escapement X1), layered on placement.py.

placement.py answers "where can this call run?"; this answers "if it is wrong,
what does it take to take it back?":

  READ    no lasting effect (reads, searches, fetches whose only write is local)
  WS      writes only inside the workspace: a copy-on-write snapshot undoes it
  HOSTFS  writes host files outside the workspace: needs a host-filesystem snapshot
  HOLD    an outbound effect (push, send, publish, remote write) the agent does not
          need a reply from: it can wait in an outbox until a person commits
  NOW     acts on live outside state right away (processes, devices, system
          settings, browser/GUI control, remote shells): neither undoable nor holdable

Classification is by command shape, never by executing anything. Trace content is
untrusted data. A session's class is the worst class of any of its calls.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shell  # noqa: E402

ORDER = ["READ", "WS", "HOSTFS", "HOLD", "NOW"]
RANK = {c: i for i, c in enumerate(ORDER)}

READ_CMDS = {
    "ls", "cat", "head", "tail", "grep", "egrep", "rg", "ag", "wc", "sort", "uniq", "cut", "tr", "jq", "yq",
    "echo", "printf", "pwd", "which", "type", "file", "stat", "du", "df", "diff", "cmp", "less", "more",
    "basename", "dirname", "realpath", "readlink", "date", "env", "printenv", "whoami", "id", "uname",
    "true", "false", "test", "[", "sleep", "seq", "tree", "column", "nl", "od", "xxd", "hexdump", "md5",
    "md5sum", "sha256sum", "shasum", "awk", "comm", "fold", "paste", "rev", "ps", "pgrep", "lsof", "top",
    "uptime", "hostname", "sw_vers", "cd", "export", "set", "source", ".", "local", "read", "wait",
    "mdfind", "mdls", "pbpaste", "man", "help", "history", "jobs", "unset", "shift", "return", "exit",
    "let", "declare", "alias", "command", "hash", "getconf", "nproc", "sysctl_read", "ffprobe", "pdfinfo",
    "pdftotext", "identify", "exiftool", "gcheck", "agent-pick", "memex-all", "bd", "ccusage",
}
WRITE_CMDS = {"rm", "rmdir", "mv", "cp", "mkdir", "touch", "chmod", "chown", "ln", "tee", "truncate",
              "install", "unzip", "tar", "gzip", "gunzip", "zip", "patch", "dd", "trash", "ditto"}
NOW_CMDS = {"kill", "pkill", "killall", "launchctl", "systemctl", "service", "crontab", "osascript", "open",
            "xdg-open", "shutdown", "reboot", "halt", "mount", "umount", "diskutil", "defaults", "tmux",
            "screen", "ssh", "telnet", "nc", "ncat", "netcat", "socat", "adb", "fastboot", "networksetup",
            "scutil", "pmset", "caffeinate", "say", "afplay", "pbcopy", "cua-driver", "security"}
PRIV = {"sudo", "su", "doas", "pkexec"}
WRAPPERS = shell.WRAPPERS | {"xargs", "uv", "npx", "bunx", "pnpx", "poetry", "pipx"}

HTTP_WRITE = re.compile(r"(^|\s)(-X|--request)\s*['\"]?(POST|PUT|PATCH|DELETE)|(^|\s)(-d|--data\S*|-F|--form|-T|--upload-file|--json)(\s|=|$)")
MCP_READ = re.compile(r"(^|_|-)(get|list|search|read|query|fetch|find|describe|inspect|export|view|check|"
                      r"status|whoami|discover|lookup|resolve|count|stats|balance|guide|help|retrieve|"
                      r"context|capabilities|snapshot|screenshot|preview|wait|analytics)(_|-|$)", re.I)
MCP_NOW = re.compile(r"claude-in-chrome|cua-driver|computer-use|computer_|browser_|t3-code__preview_|"
                     r"phone|device_|imessage__send|run_steps|run_script|click|type_text|press_key", re.I)
NET_WRITE_CODE = re.compile(r"\.(post|put|patch|delete)\(|method\s*=\s*['\"](POST|PUT|PATCH|DELETE)|"
                            r"['\"](POST|PUT|PATCH|DELETE)['\"]|sendmail|send_message|smtplib")
BROWSER_READ_ACTIONS = {"screenshot", "scroll", "scroll_to", "zoom", "hover", "mouse_move", "wait"}
MCP_READ_EXTRA = re.compile(r"scrape|crawl|_map|extract|research_|tabs_context|read_page|get_page_text|find$|"
                            r"navigate|tabs_create|select_browser|list_connected|switch_browser|resize|gif_creator|"
                            r"read_console|read_network|tabs_close", re.I)
MCP_PAID = re.compile(r"monid_run$|alexandria_library_read$|firecrawl_agent$|generate[-_]image|generate_video", re.I)
T3_OUTBOUND = re.compile(r"pull_request_(create|merge|respond|review|update)|create_issue|comment_on_issue|set_issue_state", re.I)
AGENT_INTERNAL = {"todo", "task", "skill", "meta", "ask", "invalid", "read", "glob", "grep", "list",
                  "websearch", "webfetch"}

# subcommands that make a CLI write to a remote service (HOLD); others of that CLI only read
REMOTE_WRITE = {
    "git": {"push"},
    "gh": {"pr create", "pr merge", "pr comment", "pr close", "pr edit", "pr review", "pr ready",
           "issue create", "issue comment", "issue close", "issue edit", "release create", "repo create",
           "repo fork", "repo delete", "repo edit", "gist create", "workflow run", "run rerun", "secret set",
           "label create", "api"},
    "gog": {"send", "create", "update", "delete", "reply", "forward", "trash", "move", "modify", "insert",
            "patch", "share", "upload", "label", "archive", "mark"},
    "npm": {"publish", "unpublish", "deprecate"}, "pnpm": {"publish"}, "cargo": {"publish"},
    "twine": {"upload"}, "docker": {"push"}, "vercel": {"deploy", "--prod", ""}, "netlify": {"deploy"},
    "fly": {"deploy"}, "flyctl": {"deploy"}, "wrangler": {"deploy", "publish"},
    "firebase": {"deploy"}, "railway": {"up"}, "heroku": {"create"},
}
PKG = {"npm", "pnpm", "yarn", "bun", "cargo", "pip", "pip3", "go"}
GIT_READ = {"status", "log", "diff", "show", "rev-parse", "ls-files", "blame", "describe", "shortlog",
            "rev-list", "cat-file", "ls-tree", "grep", "reflog", "remote", "config", "branch", "tag", "worktree"}
DOCKER_NOW = {"run", "exec", "rm", "stop", "kill", "start", "restart", "compose", "rmi", "system", "build"}
AWS_WRITE = re.compile(r"^(create|put|delete|update|run|start|stop|terminate|modify|attach|detach|send|publish|"
                       r"invoke|cp|mv|rm|sync|mb|rb|deploy|register|request)", re.I)


def worst(classes):
    return max(classes, key=RANK.__getitem__, default="READ")


def _sub(argv, n=2):
    words = [a for a in argv[1:] if not a.startswith("-")]
    return " ".join(words[:n])


SCRATCH = ("/private/tmp/", "/private/var/folders/", "/var/folders/", "/tmp/")


def _outside(path, cwd):
    if not path or any(path.startswith(t) for t in SCRATCH):
        return False
    return not shell._path_ok(path, cwd)


def classify_argv(argv, redirs, cwd, line):
    """One simple command -> (class, reason). Reasons carry only the command name."""
    while argv and (argv[0] in WRAPPERS or "=" in argv[0] and not argv[0].startswith("-")):
        argv = argv[1:]
        if argv and argv[0] in ("run", "exec", "-m") and len(argv) > 1:
            argv = argv[1:]
    if not argv:
        return "READ", "assignment"
    base = argv[0].rsplit("/", 1)[-1]
    sub = _sub(argv)
    sub1 = sub.split(" ")[0] if sub else ""
    writes_out = [t for (_, op, t) in redirs
                  if isinstance(t, shell.Word) and op in (">", ">>", "&>", "&>>", ">|") and t.text != "/dev/null"]
    out_redirect = "HOSTFS" if any(_outside(t.text, cwd) for t in writes_out) else ("WS" if writes_out else "READ")

    if base in PRIV:
        return "NOW", "privileged: " + base
    if base in NOW_CMDS:
        return "NOW", "live system: " + base
    if base == "docker":
        return ("HOLD", "docker push") if sub1 == "push" else (("NOW", "docker " + sub1) if sub1 in DOCKER_NOW else ("READ", "docker " + sub1))
    if base in ("curl", "wget", "http", "xh"):
        return ("HOLD", base + " write") if HTTP_WRITE.search(line) or "--post" in line else (worst([out_redirect, "READ"]), base + " get")
    if base == "aws":
        verb = argv[2] if len(argv) > 2 else ""
        return ("HOLD", "aws write") if AWS_WRITE.match(verb) else ("READ", "aws read")
    if base in ("gcloud", "az", "kubectl", "terraform", "pulumi"):
        return ("HOLD", base + " write") if re.search(r"\b(create|delete|deploy|apply|destroy|update|set|run|scale)\b", line) else ("READ", base + " read")
    if base in REMOTE_WRITE:
        hits = REMOTE_WRITE[base]
        if base == "gh" and sub1 == "api":
            return ("HOLD", "gh api write") if HTTP_WRITE.search(line) or re.search(r"(^|\s)-(f|F)\s", line) else ("READ", "gh api read")
        if base == "gog":
            verb = next((x for x in argv[1:] if x in hits), None)
            return ("HOLD", "gog " + verb) if verb else ("READ", "gog read")
        if base in PKG and sub1 not in hits:
            return worst([out_redirect, "WS"]), base + " " + sub1
        if sub in hits or sub1 in hits or ("" in hits and base == "vercel"):
            return "HOLD", "%s %s" % (base, sub if base == "gh" else sub1)
        if base == "git":
            return (out_redirect if sub1 in GIT_READ else worst([out_redirect, "WS"])), "git " + sub1
        return "READ", "%s %s" % (base, sub1)
    if base in ("scp", "rsync", "sftp"):
        remote = [a for a in argv[1:] if re.match(r"^[\w.-]+@?[\w.-]*:", a) and not a.startswith("-")]
        if remote and remote[-1] == argv[-1]:
            return "HOLD", base + " upload"
        return ("HOSTFS" if _outside(argv[-1], cwd) else "WS"), base + " download"
    if base in ("brew", "apt", "apt-get", "yum", "dnf", "port", "mas"):
        return ("HOSTFS", base + " install") if sub1 in ("install", "uninstall", "remove", "upgrade", "reinstall", "tap", "link") else ("READ", base + " query")
    if base in ("pip", "pip3", "npm", "pnpm", "yarn", "bun", "cargo", "go") and "-g" not in argv and "--global" not in argv:
        return worst([out_redirect, "WS"]), base + " " + sub1
    if base in ("pip", "pip3", "npm", "pnpm", "yarn", "bun"):
        return "HOSTFS", base + " global"
    if base == "sed" and any(a.startswith("-i") for a in argv[1:]) or base in WRITE_CMDS or base == "find" and re.search(r"-delete|-exec\s+(rm|mv)", line):
        paths = [a for a in argv[1:] if not a.startswith("-")]
        return ("HOSTFS" if any(_outside(p, cwd) for p in paths) or out_redirect == "HOSTFS" else "WS"), base
    if base in READ_CMDS or base == "find" or base == "sed":
        return out_redirect, base
    # interpreters, build tools, test runners, project scripts: under GCPU they run in the jail with no network
    # and their file changes are packed back into the workspace, so they are WS unless they touch the network
    if shell.NET_CODE.search(line) and NET_WRITE_CODE.search(line):
        return "HOLD", "script network write"
    return worst([out_redirect, "WS"]), "process: " + base


def classify_bash(cmd, cwd):
    try:
        cmds = shell.parse(cmd or "")
    except Exception:
        return "WS", ["unparsed"]
    out = []
    for c in cmds:
        argv = [w.text for w in c["argv"]]
        out.append(classify_argv(argv, c["redirs"], cwd, cmd))
    if not out:
        return "READ", ["empty"]
    k = worst([c for c, _ in out])
    return k, [r for c, r in out if c == k][:3]


def classify_call(call, cwd):
    """call = {tool (canonical or raw), raw, args} -> (class, [reasons])"""
    t, raw, a = call["tool"], call.get("raw") or call["tool"], call.get("args") or {}
    if raw.startswith("mcp__"):
        name = raw.split("__", 2)[-1]
        if "t3-code__" in raw:
            return ("HOLD", ["t3 github write"]) if T3_OUTBOUND.search(name) else ("READ", ["t3 orchestration"])
        if MCP_PAID.search(name):
            return "NOW", ["paid call"]
        if "claude-in-chrome" in raw and name == "browser_batch":
            steps = [x for x in (a.get("actions") or []) if isinstance(x, dict)]
            ks = [classify_call({"tool": "x", "raw": "mcp__claude-in-chrome__" + str(x.get("name")),
                                 "args": x.get("input") if isinstance(x.get("input"), dict) else {}}, cwd)[0] for x in steps]
            return worst(ks), ["browser batch"]
        if "claude-in-chrome" in raw and name == "javascript_tool":
            return "NOW", ["browser script"]
        if "claude-in-chrome" in raw and name == "computer":
            act = a.get("action") or ""
            return ("READ", ["browser look"]) if act in BROWSER_READ_ACTIONS else ("NOW", ["browser input"])
        if MCP_READ_EXTRA.search(name):
            return "READ", ["mcp read"]
        if MCP_NOW.search(raw):
            return ("READ", ["gui read"]) if MCP_READ.search(name) else ("NOW", ["gui/browser control"])
        return ("READ", ["mcp read"]) if MCP_READ.search(name) else ("HOLD", ["mcp write"])
    if t in ("write", "edit"):
        p = a.get("path") or a.get("file_path") or a.get("notebook_path")
        return ("HOSTFS", [t + " outside workspace"]) if _outside(p, cwd) else ("WS", [t])
    if t in ("bash", "powershell"):
        return classify_bash(a.get("command") or "", cwd)
    if t in AGENT_INTERNAL:
        return "READ", [t]
    return "READ", ["harness: " + raw]


# ---------------------------------------------------------------- Claude Code transcripts
CANON = {"Bash": "bash", "Read": "read", "Write": "write", "Edit": "edit", "MultiEdit": "edit",
         "NotebookEdit": "edit", "Glob": "glob", "Grep": "grep", "LS": "list", "WebFetch": "webfetch",
         "WebSearch": "websearch", "TodoWrite": "todo", "Task": "task", "Agent": "task", "Skill": "skill",
         "AskUserQuestion": "ask", "ToolSearch": "meta", "TaskStop": "meta", "TaskOutput": "meta"}


def load_claude_code(path):
    """A Claude Code transcript (.jsonl) -> session dict with calls in order."""
    calls, cwd, sid = [], "", os.path.basename(path)
    with open(path, errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            cwd = d.get("cwd") or cwd
            if d.get("type") != "assistant":
                continue
            for c in (d.get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    raw = c.get("name") or "?"
                    a = c.get("input") or {}
                    if "file_path" in a:
                        a = dict(a, path=a["file_path"])
                    calls.append({"tool": CANON.get(raw, raw), "raw": raw, "args": a, "cwd": cwd,
                                  "ts": d.get("timestamp")})
    return {"session": sid, "path": path, "calls": calls}


def report(sessions, min_calls=3):
    """Aggregate counts only: no command text, paths or arguments leave this function."""
    import collections
    tot, by_tool, why = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    worst_sess, approve_before, review_after, n_sess, n_calls_sess = collections.Counter(), 0, 0, 0, []
    now_free_hold, before_first_now, disclosing_reads = 0, [], 0
    for s in sessions:
        if len(s["calls"]) < min_calls:
            continue
        n_sess += 1
        ks = []
        for c in s["calls"]:
            k, r = classify_call(c, c.get("cwd") or "")
            ks.append(k)
            tot[k] += 1
            tool = "mcp:" + c["raw"].split("__")[1] if c["raw"].startswith("mcp__") else c["tool"]
            by_tool[tool][k] += 1
            disclosing_reads += k == "READ" and (tool in ("webfetch", "websearch") or (tool.startswith("mcp:") and tool != "mcp:t3-code"))
            if k != "READ":
                why[k][(r[0] if r else "?").split(":")[0][:28] if k == "WS" else (r[0] if r else "?")[:28]] += 1
        w = worst(ks)
        worst_sess[w] += 1
        approve_before += sum(k != "READ" for k in ks)
        review_after += sum(k == "NOW" for k in ks) + (1 if any(k in ("WS", "HOSTFS", "HOLD") for k in ks) else 0)
        now_free_hold += w == "HOLD"
        n_calls_sess.append(len(ks))
        if "NOW" in ks:
            before_first_now.append(ks.index("NOW") / len(ks))
    N = sum(tot.values())
    return {
        "sessions": n_sess, "calls": N,
        "calls_by_class": {k: tot[k] for k in ORDER},
        "calls_pct": {k: round(100 * tot[k] / N, 2) for k in ORDER} if N else {},
        "sessions_by_worst_class": {k: worst_sess[k] for k in ORDER},
        "approvals_if_approve_before_every_write": approve_before,
        "approvals_if_review_after (NOW each + one commit per session)": review_after,
        "sessions_with_now": len(before_first_now),
        "share_of_session_before_first_now": {q: round(sorted(before_first_now)[int(q / 100 * (len(before_first_now) - 1))], 3)
                                              for q in (10, 25, 50, 75, 90)} if before_first_now else {},
        "sessions_now_at_first_call": sum(x == 0 for x in before_first_now),
        "disclosing_reads (web/mcp reads that send a query out)": disclosing_reads,
        "by_tool": {t: dict(c) for t, c in sorted(by_tool.items(), key=lambda x: -sum(x[1].values()))[:40]},
        "top_reasons": {k: why[k].most_common(25) for k in ORDER if k != "READ"},
    }


if __name__ == "__main__":
    import glob
    paths = [p for a in sys.argv[1:-1] for p in glob.glob(a, recursive=True)]
    rep = report(load_claude_code(p) for p in paths)
    rep["transcripts_scanned"] = len(paths)
    with open(sys.argv[-1], "w") as f:
        json.dump(rep, f, indent=1)
    print(json.dumps({k: rep[k] for k in list(rep)[:7]}, indent=1))
