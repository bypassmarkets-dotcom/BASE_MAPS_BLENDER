#!/usr/bin/env python3
"""Sync a local git repo with GitHub through the Lovable connector gateway (no git credentials needed).

  python3 ghsync.py pull  <dir> [--branch B]   # snapshot of remote branch -> new local repo, tag 'remote-base'
  python3 ghsync.py push  <dir> [--branch B]   # replay local commits after 'remote-base' onto remote branch
"""
import base64, json, os, subprocess, sys, tempfile, argparse

CONN = os.environ.get("GH_CONN", "std_01manm52m1ezbsnvd5g5b519v9")
REPO = os.environ.get("GH_REPO", "bypassmarkets-dotcom/BASE_MAPS_BLENDER")

def api(path, method="GET", body=None):
    cmd = ["lovable", "connections", "call", CONN, path, "-X", method, "--json",
           "-H", "Accept: application/vnd.github+json"]
    tmp = None
    if body is not None:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(body, tmp); tmp.close()
        cmd += ["--data-binary", "@" + tmp.name, "-H", "Content-Type: application/json"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if tmp: os.unlink(tmp.name)
    try:
        d = json.loads(r.stdout)
    except Exception:
        sys.exit(f"gateway error ({r.returncode}): {r.stdout[:500]} {r.stderr[:500]}")
    if r.returncode == 6 or d.get("status") == 403 and "approval" in json.dumps(d.get("body")):
        print(json.dumps(d, ensure_ascii=False)); sys.exit("APPROVAL_REQUIRED: ask the user, then retry")
    return d["status"], d["body"]

def git(d, *a, inp=None):
    return subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, input=inp, check=True).stdout

def branch_head(branch):
    s, b = api(f"/repos/{REPO}/git/ref/heads/{branch}")
    return b["object"]["sha"] if s == 200 else None

def pull(d, branch):
    head = branch_head(branch)
    if not head: sys.exit(f"branch {branch} not found")
    _, c = api(f"/repos/{REPO}/git/commits/{head}")
    _, t = api(f"/repos/{REPO}/git/trees/{c['tree']['sha']}?recursive=1")
    if t.get("truncated"): sys.exit("tree truncated")
    os.makedirs(d, exist_ok=True)
    for e in t["tree"]:
        if e["type"] != "blob": continue
        _, b = api(f"/repos/{REPO}/git/blobs/{e['sha']}")
        p = os.path.join(d, e["path"]); os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        open(p, "wb").write(base64.b64decode(b["content"]))
        if e["mode"] == "100755": os.chmod(p, 0o755)
    if not os.path.isdir(os.path.join(d, ".git")):
        subprocess.run(["git", "init", "-q", "-b", branch, d], check=True)
        git(d, "config", "user.email", "agent@lovable.dev"); git(d, "config", "user.name", "Lovable Agent")
    git(d, "add", "-A"); git(d, "commit", "-q", "--allow-empty", "-m", f"snapshot of {branch}@{head[:7]}")
    git(d, "tag", "-f", "remote-base"); git(d, "notes", "add", "-f", "-m", head, "HEAD")
    print(f"pulled {branch}@{head[:7]} into {d}")

def push(d, branch):
    remote = git(d, "notes", "show", "remote-base").strip()
    cur = branch_head(branch)
    if cur != remote:
        sys.exit(f"remote {branch} moved ({remote[:7]} -> {(cur or 'none')[:7]}); pull again and rebase")
    commits = git(d, "rev-list", "--reverse", "remote-base..HEAD").split()
    if not commits: print("nothing to push"); return
    parent = remote
    _, pc = api(f"/repos/{REPO}/git/commits/{parent}"); base_tree = pc["tree"]["sha"]
    for sha in commits:
        entries = []
        raw = git(d, "diff-tree", "--no-commit-id", "-r", "--name-status", "--no-renames", sha).splitlines()
        for ln in raw:
            st, path = ln.split("\t", 1)
            if st == "D":
                entries.append({"path": path, "mode": "100644", "type": "blob", "sha": None}); continue
            data = subprocess.run(["git", "-C", d, "show", f"{sha}:{path}"], capture_output=True, check=True).stdout
            mode = git(d, "ls-tree", sha, "--", path).split()[0]
            s_, b = api(f"/repos/{REPO}/git/blobs", "POST", {"content": base64.b64encode(data).decode(), "encoding": "base64"})
            if s_ != 201: sys.exit(f"blob {path} failed {s_} {str(b)[:300]}")
            print(f"  blob {path} {len(data)} bytes", flush=True)
            entries.append({"path": path, "mode": mode, "type": "blob", "sha": b["sha"]})
        s, t = api(f"/repos/{REPO}/git/trees", "POST", {"base_tree": base_tree, "tree": entries})
        if s != 201: sys.exit(f"tree failed {s} {t}")
        msg = git(d, "log", "-1", "--format=%B", sha).strip()
        s, c = api(f"/repos/{REPO}/git/commits", "POST", {"message": msg, "tree": t["sha"], "parents": [parent]})
        if s != 201: sys.exit(f"commit failed {s} {c}")
        parent, base_tree = c["sha"], t["sha"]
        print(f"pushed {sha[:7]} -> {parent[:7]} {msg.splitlines()[0]}")
    s, r = api(f"/repos/{REPO}/git/refs/heads/{branch}", "PATCH", {"sha": parent, "force": False})
    if s != 200: sys.exit(f"ref update failed {s} {r}")
    git(d, "tag", "-f", "remote-base"); git(d, "notes", "add", "-f", "-m", parent, "HEAD")
    print(f"{branch} now at {parent[:7]}")

def create_branch(branch, from_branch):
    s, b = api(f"/repos/{REPO}/git/refs", "POST", {"ref": f"refs/heads/{branch}", "sha": branch_head(from_branch)})
    print(s, b.get("ref"))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("dir", nargs="?")
    ap.add_argument("--branch", default="feature/base-maps"); ap.add_argument("--from", dest="frm", default="main")
    a = ap.parse_args()
    {"pull": lambda: pull(a.dir, a.branch), "push": lambda: push(a.dir, a.branch),
     "branch": lambda: create_branch(a.branch, a.frm)}[a.cmd]()
