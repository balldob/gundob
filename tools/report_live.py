"""Run a Gunner training command and push its progress to gundob.com/growth live.

Works on Windows (Surface) and Linux (Dell). Standard library only.

One-time setup on each computer:
  python report_live.py --make-key
      prints a random key and saves it to ~/.gundob_live_key.
      Use the SAME key on both computers: copy the file across, or run
      --set-key KEY on the second one. Put that key in Cloudflare as the
      Worker secret LIVE_KEY.

Then start training through it (everything after -- is your usual command):
  python report_live.py --run rifle --name Rifle --params 85.3 --dataset everything -- python grow.py --size rifle --batch 8 --hours 10 --out rifle_ckpt.pt
  python report_live.py --run dna-round3 --name "DNA round 3" -- python dna/evolve_dna.py ...

Output still prints to your terminal exactly as before. It understands the
lines printed by grow.py, train.py and dna/evolve_dna.py. Only step numbers,
losses and timings are sent, nothing else from the output.
"""
import argparse
import json
import os
import pathlib
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.request

KEY_FILE = pathlib.Path.home() / ".gundob_live_key"
STEP_EVERY = 420  # seconds between plain step updates (val results are sent at once); keeps KV writes well under the free limit

GROW_STEP = re.compile(r"^step\s+(\d+)\s*\|\s*loss\s+([\d.]+)\s*\|\s*([\d.]+)\s*s/step\s*\|\s*([\d.]+)\s*min")
GROW_VAL = re.compile(r"^---\s*step\s+(\d+)\s*\|\s*val\s+([\d.]+).*?best\s+([\d.]+)")
TRAIN_LINE = re.compile(r"^step\s+(\d+)\s*\|\s*train\s+([\d.]+)\s*\|\s*val\s+([\d.]+).*?\|\s*(\d+)s")
DNA_GEN = re.compile(r"^=== generation\s+(\d+)")
DNA_BEST = re.compile(r"^--- gen\s+(\d+):.*?val\s+([\d.]+)")
DONE = re.compile(r"^(done at step|Done\. )")


def parse(line):
    """Turn one output line into an update dict, or None."""
    if m := GROW_VAL.match(line):
        return {"step": int(m[1]), "val": float(m[2]), "best": float(m[3])}
    if m := GROW_STEP.match(line):
        return {"step": int(m[1]), "loss": float(m[2]), "s_per_step": float(m[3]), "minutes": float(m[4])}
    if m := TRAIN_LINE.match(line):
        return {"step": int(m[1]), "loss": float(m[2]), "val": float(m[3]), "minutes": int(m[4]) / 60}
    if m := DNA_BEST.match(line):
        return {"step": int(m[1]), "val": float(m[2])}
    if m := DNA_GEN.match(line):
        return {"step": int(m[1])}
    if DONE.match(line):
        return {"status": "done"}
    return None


class Reporter:
    def __init__(self, args, key):
        self.url = args.url.rstrip("/") + "/api/live"
        self.key = key
        self.base = {"run": args.run, "name": args.name or args.run, "status": "training"}
        for k, v in (("params_m", args.params), ("dataset", args.dataset), ("device", args.device)):
            if v is not None:
                self.base[k] = v
        self.pending = {}
        self.last_sent = 0.0
        self.lock = threading.Lock()
        self.warned = False
        self.sent_step = False

    def send(self, upd):
        body = json.dumps({**self.base, **upd}).encode()
        req = urllib.request.Request(self.url, data=body, method="POST", headers={
            "content-type": "application/json", "authorization": "Bearer " + self.key,
            "user-agent": "gunner-report-live/1"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                r.read()
            self.warned = False
        except Exception as e:  # never stop training because the site is unreachable
            if not self.warned:
                print(f"[live] couldn't reach the site ({e}); training continues, will retry", file=sys.stderr, flush=True)
                self.warned = True

    def feed(self, upd, force=False):
        with self.lock:
            self.pending.update(upd)
            now = time.time()
            first = "step" in upd and not self.sent_step  # show numbers on the site right away
            if force or first or "val" in upd or "status" in upd or now - self.last_sent >= STEP_EVERY:
                if "step" in self.pending:
                    self.sent_step = True
                data, self.pending = self.pending, {}
                self.last_sent = now
            else:
                return
        threading.Thread(target=self.send, args=(data,), daemon=True).start()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--make-key", action="store_true", help="create a key, save it, print it")
    ap.add_argument("--set-key", help="save this key (use the same key on every computer)")
    ap.add_argument("--run", help="short id, e.g. rifle (matches the model id on the growth page)")
    ap.add_argument("--name", help="display name, e.g. Rifle")
    ap.add_argument("--params", type=float, help="millions of parameters")
    ap.add_argument("--dataset", help="dataset id, e.g. everything")
    ap.add_argument("--device", default=None, help="label shown on the site, e.g. Surface or Dell")
    ap.add_argument("--url", default="https://gundob.com")
    ap.add_argument("cmd", nargs=argparse.REMAINDER, help="-- then the training command")
    a = ap.parse_args()

    if a.make_key or a.set_key:
        key = a.set_key or secrets.token_urlsafe(32)
        KEY_FILE.write_text(key)
        print(f"Saved to {KEY_FILE}\n\n{key}\n\nPut this in Cloudflare as the secret LIVE_KEY (Worker gundob).")
        return

    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd or not a.run:
        ap.error("give --run and a command after --")
    key = os.environ.get("GUNDOB_LIVE_KEY") or (KEY_FILE.read_text().strip() if KEY_FILE.exists() else "")
    if not key:
        ap.error(f"no key yet: run  python {sys.argv[0]} --make-key  first")
    if a.device is None:
        a.device = "Windows" if os.name == "nt" else "Linux"

    rep = Reporter(a, key)
    rep.feed({}, force=True)
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                            text=True, encoding="utf-8", errors="replace", bufsize=1)
    status = "stopped"
    try:
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            upd = parse(line.strip())
            if upd:
                if upd.get("status") == "done":
                    status = "done"
                rep.feed(upd)
        code = proc.wait()
    except KeyboardInterrupt:
        # Ctrl+C reaches the training process too; let it save and finish.
        try:
            for line in proc.stdout:
                sys.stdout.write(line)
                if (upd := parse(line.strip())):
                    if upd.get("status") == "done":
                        status = "done"
                    rep.feed(upd)
        except Exception:
            pass
        code = proc.wait()
    if status != "done" and code == 0:
        status = "done"
    rep.send({**rep.pending, "status": status})
    sys.exit(code)


if __name__ == "__main__":
    main()
