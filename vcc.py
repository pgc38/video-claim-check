#!/usr/bin/env python3
"""video-claim-check: one model watches a video and lists what it read on screen,
a second model checks every claim against still frames before anyone relies on it.

  vcc.py run VIDEO OUT          all steps
  vcc.py describe VIDEO OUT     Gemini watches the video -> report.md, claims.json
  vcc.py prepare VIDEO OUT      claims -> two stills per claim cluster, batch files
  vcc.py verify OUT [--pass 2]  Claude judges each claim from the stills only
  vcc.py merge VIDEO OUT        fold pass 1, cut more stills for unsettled claims
  vcc.py finish OUT             fold pass 2 -> final.json, corrections.md
"""
import argparse
import concurrent.futures as cf
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
GEMINI_MODEL = os.environ.get("VCC_GEMINI_MODEL", "gemini-3.8-flash")
AGY_MODEL = os.environ.get("VCC_AGY_MODEL", "gemini-4-hydrogen-high")
CLAUDE_MODEL = os.environ.get("VCC_CLAUDE_MODEL", "claude-sonnet-5-5")

PIECE_S = 300                       # long videos are described in 5 minute pieces
CLUSTER_S = 2                       # claims this close together share one pair of stills
PASS1_OFFSETS = (0.4, 1.5)          # seconds after the claimed time
PASS2_OFFSETS = (-1.5, 3.0, 5.5, 10.0)  # models stamp animated elements too early
BATCH_CLUSTERS = 18                 # clusters per verifier
PASS2_BATCH = 36                    # claims per verifier in pass 2
CLAIMS_HEADING = "Claims To Verify"
VERDICTS = {"confirmed", "corrected", "animated", "not_in_frame", "not_in_frames", "unreadable"}
UNSETTLED = ("not_in_frame", "unreadable", "missing")


# ---------- small helpers ----------

def secs(ts):
    """'MM:SS' or 'H:MM:SS' -> seconds."""
    parts = [int(x) for x in str(ts).strip().split(":")]
    if len(parts) not in (2, 3):
        raise ValueError(f"bad timestamp: {ts!r}")
    total = 0
    for p in parts:
        total = total * 60 + p
    return total


def stamp(s):
    s = int(s)
    return f"{s // 60:02d}:{s % 60:02d}"


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def prompt(name):
    with open(os.path.join(HERE, "prompts", name), encoding="utf-8") as f:
        return f.read()


def still(video, t, dest):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.2f}", "-i", video,
                    "-frames:v", "1", "-q:v", "2", dest], check=False, timeout=120)
    return os.path.exists(dest)


# ---------- step 1: describe ----------

def split_claims(markdown, offset_s=0):
    """Pull the claims JSON out of a report. Returns (report without it, claims),
    with piece-relative timestamps shifted to whole-video time.

    Raises ValueError when the list is missing or broken: a report without claims
    would otherwise look like a video with nothing to check."""
    m = re.search(r"(?:\A|\n)## " + re.escape(CLAIMS_HEADING) + r"\s*\n(.*?)(?=\n## |\Z)", markdown, re.S)
    if not m:
        raise ValueError("the report has no claims section")
    jm = re.search(r"```json\s*(.*?)```", m.group(1), re.S) or re.search(r"(\[.*\])", m.group(1), re.S)
    if not jm:
        raise ValueError("the claims section has no JSON")
    claims = json.loads(jm.group(1))
    if not isinstance(claims, list):
        raise ValueError("the claims JSON is not a list")
    out = []
    for c in claims:
        if not isinstance(c, dict) or "value" not in c:
            continue
        c["ts"] = stamp(secs(c.get("ts", "0:00")) + int(offset_s))
        out.append(c)
    return (markdown[:m.start()] + markdown[m.end():]).strip() + "\n", out


def describe_gemini(path, task):
    """Gemini API. Needs GEMINI_API_KEY and `pip install google-genai`."""
    from google import genai
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    up = client.files.upload(file=path)
    deadline = time.time() + 300
    while up.state.name == "PROCESSING":
        if time.time() > deadline:
            raise TimeoutError("Gemini did not finish processing the upload in 5 minutes")
        time.sleep(3)
        up = client.files.get(name=up.name)
    if up.state.name != "ACTIVE":
        raise RuntimeError(f"Gemini could not process the video: {up.state.name}")
    return client.models.generate_content(model=GEMINI_MODEL, contents=[up, task]).text or ""


def describe_agy(path, task):
    """Antigravity CLI, for people who have a Gemini subscription and no API key."""
    ask = (f"Call read_file on {os.path.abspath(path)}. Do not run any commands or use any other tool, "
           f"read_file only.\n\n{task}\n\nIf read_file does not give you the video frames, "
           f"reply with exactly NO_MEDIA and nothing else.")
    p = subprocess.run(["agy", "-p", ask, "--model", AGY_MODEL, "--output-format", "json",
                        "--print-timeout", "900s"], capture_output=True, text=True, timeout=960,
                       cwd=os.path.dirname(os.path.abspath(path)))
    try:
        text = (json.loads(p.stdout).get("response") or "").strip()
    except ValueError:
        raise RuntimeError(f"agy returned no JSON (exit {p.returncode}): {p.stderr[-300:]}")
    if not text or text.startswith("NO_MEDIA"):
        raise RuntimeError("agy could not read the video")
    return text


def describe(video, out, backend):
    os.makedirs(out, exist_ok=True)
    run = {"gemini": describe_gemini, "agy": describe_agy}[backend]
    task = prompt("describe.md")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-map", "0:v:0", "-c", "copy", "-f", "segment",
                        "-segment_time", str(PIECE_S), "-reset_timestamps", "1",
                        os.path.join(tmp, "piece_%03d.mp4")], check=True, timeout=600)
        pieces = sorted(glob.glob(os.path.join(tmp, "piece_*.mp4")))
        # stream copy cuts on keyframes, so a piece rarely starts exactly on the 5 minute mark
        starts, t = [], 0.0
        for p in pieces:
            starts.append(t)
            t += float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                       "csv=p=0", p], capture_output=True, text=True, check=True).stdout)

        def one(i):
            for attempt in (1, 2):
                try:
                    return split_claims(run(pieces[i], task), starts[i])
                except Exception as e:  # noqa: BLE001  retry once, then fail the whole step
                    print(f"  piece {i + 1}, try {attempt}: {e}", file=sys.stderr)
                    err = e
            raise RuntimeError(f"piece {i + 1} of {len(pieces)} failed twice, so the report would be incomplete") from err

        with cf.ThreadPoolExecutor(4) as ex:
            parts = list(ex.map(one, range(len(pieces))))
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(p[0] for p in parts))
    claims = [c for p in parts for c in p[1]]
    save(os.path.join(out, "claims.json"), claims)
    print(f"described: {len(pieces)} piece(s), {len(claims)} claims")


# ---------- step 2: stills ----------

def cluster(claims):
    """Group claims that sit within CLUSTER_S of each other, in time order."""
    items = sorted(((secs(c["ts"]), i, c) for i, c in enumerate(claims)), key=lambda x: x[:2])
    out = []
    for s, i, c in items:
        if not out or s - out[-1]["t0"] > CLUSTER_S:
            out.append({"cluster": len(out), "t0": s, "ts": stamp(s), "claims": []})
        out[-1]["claims"].append(dict(c, _i=i))
    return out


def prepare(video, out):
    frames = os.path.join(out, "frames")
    os.makedirs(frames, exist_ok=True)
    clusters = cluster(load(os.path.join(out, "claims.json")))
    for cl in clusters:
        cl["frames"] = []
        for off in PASS1_OFFSETS:
            name = f"c{cl['cluster']:03d}_{off}.jpg"
            if still(video, cl["t0"] + off, os.path.join(frames, name)):
                cl["frames"].append(name)
    for old in glob.glob(os.path.join(out, "*batch_*.json")) + glob.glob(os.path.join(out, "*verdicts_*.json")):
        os.remove(old)
    for b in range(0, len(clusters), BATCH_CLUSTERS):
        save(os.path.join(out, f"batch_{b // BATCH_CLUSTERS:02d}.json"), clusters[b:b + BATCH_CLUSTERS])
    print(f"prepared: {len(clusters)} clusters, {sum(len(c['frames']) for c in clusters)} stills")


# ---------- step 3: verify ----------

def batch_ids(batch):
    """Claim numbers in a batch, for both the clustered and the flat layout."""
    return {c["_i"] for e in batch for c in e.get("claims", [e])}


def check_verdicts(batch, verdicts):
    """The verifier must answer every claim once, with a known verdict. Returns the problems."""
    want = batch_ids(batch)
    rows = [v for v in verdicts if v.get("_i") is not None and v.get("verdict") != "missing_item"]
    got = [v["_i"] for v in rows]
    bad = []
    if set(got) - want:
        bad.append(f"unknown claims {sorted(set(got) - want)}")
    if want - set(got):
        bad.append(f"no verdict for {sorted(want - set(got))}")
    if len(got) != len(set(got)):
        bad.append("a claim was judged twice")
    if {v.get("verdict") for v in rows} - VERDICTS:
        bad.append(f"unknown verdicts {sorted({str(v.get('verdict')) for v in rows} - VERDICTS)}")
    return bad


def verify(out, pass_no=1, jobs=4):
    """One headless Claude Code run per batch. It may only read and write files."""
    tag = "batch_" if pass_no == 1 else "p2batch_"
    frames = os.path.abspath(os.path.join(out, "frames"))
    template = prompt(f"verify-pass{pass_no}.md")

    def one(path):
        dest = os.path.join(os.path.dirname(path), os.path.basename(path).replace("batch_", "verdicts_"))
        ask = template.replace("{BATCH_FILE}", path).replace("{FRAMES_DIR}", frames).replace("{OUT_FILE}", dest)
        for attempt in (1, 2):
            if os.path.exists(dest):
                os.remove(dest)
            p = subprocess.run(["claude", "-p", ask, "--model", CLAUDE_MODEL, "--allowedTools", "Read,Write",
                                "--permission-mode", "acceptEdits"], capture_output=True, text=True,
                               timeout=1800, cwd=os.path.abspath(out))
            try:
                problems = check_verdicts(load(path), load(dest))
            except (OSError, ValueError) as e:
                problems = [f"no usable verdict file ({e}); {p.stderr[-200:]}"]
            if not problems:
                return
            print(f"  {os.path.basename(path)}, try {attempt}: {'; '.join(problems)}", file=sys.stderr)
        raise RuntimeError(f"{os.path.basename(path)} failed twice")

    batches = [os.path.abspath(p) for p in sorted(glob.glob(os.path.join(out, tag + "*.json")))]
    with cf.ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, batches))
    print(f"verified: pass {pass_no}, {len(batches)} batch(es)")


# ---------- step 4: merge and finish ----------

def read_verdicts(pattern):
    by_claim, extra = {}, []
    for path in sorted(glob.glob(pattern)):
        for v in load(path):
            if v.get("_i") is None or v.get("verdict") == "missing_item":
                extra.append(v)
            else:
                by_claim[v["_i"]] = v
    return by_claim, extra


def fold(claims, pass1, pass2):
    """Final verdict per claim. A claim no frame could settle ends as 'unverified', never 'confirmed'."""
    rows = []
    for i, c in enumerate(claims):
        v = pass1.get(i, {"verdict": "missing"})
        row = {"i": i, "ts": c["ts"], "type": c.get("type"), "claimed": str(c["value"]),
               "verdict": v["verdict"], "observed": v.get("observed"), "note": v.get("note")}
        if row["verdict"] in UNSETTLED and i in pass2:
            row.update({k: pass2[i].get(k) for k in ("verdict", "observed", "note")})
        if row["verdict"] in ("not_in_frame", "not_in_frames", "missing"):
            row["verdict"] = "unverified"
        rows.append(row)
    return rows


def merge(video, out):
    claims = load(os.path.join(out, "claims.json"))
    pass1, _ = read_verdicts(os.path.join(out, "verdicts_*.json"))
    todo = [i for i in range(len(claims)) if pass1.get(i, {"verdict": "missing"})["verdict"] in UNSETTLED]
    for old in glob.glob(os.path.join(out, "p2*.json")):
        os.remove(old)
    entries = []
    for i in todo:
        names = []
        for off in PASS2_OFFSETS:
            name = f"p2_{i:03d}_{off}.jpg"
            if still(video, secs(claims[i]["ts"]) + off, os.path.join(out, "frames", name)):
                names.append(name)
        entries.append(dict(claims[i], _i=i, frames=names))
    for b in range(0, len(entries), PASS2_BATCH):
        save(os.path.join(out, f"p2batch_{b // PASS2_BATCH:02d}.json"), entries[b:b + PASS2_BATCH])
    print(f"merged: {len(claims) - len(todo)} settled, {len(todo)} go to pass 2")
    return len(todo)


def cell(x):
    return str("" if x is None else x).replace("|", "\\|").replace("\n", " ")


def corrections(rows, extra):
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    out = [f"# {len(rows)} claims checked", "", "| Result | Count |", "|---|---|"]
    out += [f"| {k} | {v} |" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]
    out += [f"| on screen but never claimed | {len(extra)} |"]
    for title, want in (("Corrected", ("corrected",)), ("Animated, resting value not certain", ("animated",)),
                        ("Not verified, do not rely on these", ("unverified", "unreadable"))):
        hit = [r for r in rows if r["verdict"] in want]
        if hit:
            out += ["", f"## {title}", "", "| Time | Claimed | On screen | Note |", "|---|---|---|---|"]
            out += [f"| {r['ts']} | {cell(r['claimed'])} | {cell(r['observed'])} | {cell(r['note'])} |" for r in hit]
    if extra:
        out += ["", "## On screen but never claimed", ""] + [f"- {cell(e.get('observed'))}" for e in extra]
    return "\n".join(out) + "\n"


def finish(out):
    pass1, extra = read_verdicts(os.path.join(out, "verdicts_*.json"))
    pass2, _ = read_verdicts(os.path.join(out, "p2verdicts_*.json"))
    rows = fold(load(os.path.join(out, "claims.json")), pass1, pass2)
    save(os.path.join(out, "final.json"), {"claims": rows, "missing_items": extra})
    with open(os.path.join(out, "corrections.md"), "w", encoding="utf-8") as f:
        f.write(corrections(rows, extra))
    print(f"finished: {os.path.join(out, 'corrections.md')}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "describe", "prepare", "verify", "merge", "finish"):
        p = sub.add_parser(name)
        if name not in ("verify", "finish"):
            p.add_argument("video")
        p.add_argument("out")
        if name in ("run", "describe"):
            p.add_argument("--backend", choices=("gemini", "agy"), default="gemini")
        if name in ("run", "verify"):
            p.add_argument("--jobs", type=int, default=4)
        if name == "verify":
            p.add_argument("--pass", dest="pass_no", type=int, choices=(1, 2), default=1)
    a = ap.parse_args()
    if a.cmd in ("run", "describe"):
        describe(a.video, a.out, a.backend)
    if a.cmd in ("run", "prepare"):
        prepare(a.video, a.out)
    if a.cmd == "run":
        verify(a.out, 1, a.jobs)
        if merge(a.video, a.out):
            verify(a.out, 2, a.jobs)
    if a.cmd == "verify":
        verify(a.out, a.pass_no, a.jobs)
    if a.cmd == "merge":
        merge(a.video, a.out)
    if a.cmd in ("run", "finish"):
        finish(a.out)


if __name__ == "__main__":
    main()
