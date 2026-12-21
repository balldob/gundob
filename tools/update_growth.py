"""Log a new result to growth/growth.json (the data behind gundob.com/growth).

Examples:
  python tools/update_growth.py model rifle --val 1.702 --steps 4100
  python tools/update_growth.py model rifle --status done
  python tools/update_growth.py model pistol --name Pistol --tier pistol --params 14 \
      --dataset everything --val 1.30 --steps 3000 --note "First pistol"
  python tools/update_growth.py dna --name "Round 3" --children 96 --lived 40 \
      --stillborn 44 --cheaters 12 --caught 12
  python tools/update_growth.py site bullet-evolved

Then commit and push growth/growth.json; the page picks it up on its own.
"""
import argparse
import datetime
import json
import pathlib

PATH = pathlib.Path(__file__).resolve().parent.parent / "growth" / "growth.json"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("model", help="add or update a model (matched by id)")
    m.add_argument("id")
    m.add_argument("--name")
    m.add_argument("--tier")
    m.add_argument("--params", type=float, help="millions of parameters")
    m.add_argument("--dataset")
    m.add_argument("--val", type=float, help="best validation loss")
    m.add_argument("--steps", type=int)
    m.add_argument("--status", choices=["training", "done"])
    m.add_argument("--evolved", action="store_true")
    m.add_argument("--note")

    d = sub.add_parser("dna", help="add a DNA evolution round")
    d.add_argument("--name", required=True)
    for k in ("children", "lived", "stillborn", "cheaters", "caught"):
        d.add_argument("--" + k, type=int, required=True)

    s = sub.add_parser("site", help="set which model runs on the site")
    s.add_argument("id")

    a = ap.parse_args()
    data = json.loads(PATH.read_text())
    today = datetime.date.today().isoformat()

    if a.cmd == "model":
        rec = next((x for x in data["models"] if x["id"] == a.id), None)
        if rec is None:
            rec = {"id": a.id, "name": a.name or a.id.title(), "status": "training"}
            data["models"].append(rec)
        for key, val in (("name", a.name), ("tier", a.tier), ("params_m", a.params), ("dataset", a.dataset),
                         ("val_loss", a.val), ("steps", a.steps), ("status", a.status), ("note", a.note)):
            if val is not None:
                rec[key] = val
        if a.evolved:
            rec["evolved"] = True
        if a.val is not None and a.steps is not None:  # keep the learning curve for the charts
            hist = [h for h in rec.get("history", []) if h[0] != a.steps]
            rec["history"] = sorted(hist + [[a.steps, a.val]])
        rec["date"] = today
        if rec.get("dataset") and rec["dataset"] not in data.setdefault("datasets", {}):
            data["datasets"][rec["dataset"]] = rec["dataset"].title()
    elif a.cmd == "dna":
        data["dna"]["rounds"].append({k: getattr(a, k) for k in ("name", "children", "lived", "stillborn", "cheaters", "caught")})
    elif a.cmd == "site":
        if not any(x["id"] == a.id for x in data["models"]):
            raise SystemExit(f"No model with id {a.id!r}")
        data["on_site"] = a.id

    data["updated"] = today
    PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"Updated {PATH}")


if __name__ == "__main__":
    main()
