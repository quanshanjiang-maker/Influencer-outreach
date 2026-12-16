"""Write today's new Candidates rows to today_candidates.csv and to the
GitHub job summary, so each daily run shows the creators it found."""
import csv
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from outreach.config import load_config  # noqa: E402
from outreach.sheets import Sheet  # noqa: E402

COLS = ["platform", "username", "followers", "score", "email_status", "status", "criteria", "profile_url"]


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def main() -> int:
    cfg = load_config()
    sheet = Sheet(cfg.google_service_account, cfg.sheet_id, cfg.sheet_tabs, oauth=cfg.google_oauth)
    days = {date.today().isoformat(), datetime.now(timezone.utc).date().isoformat()}
    rows = [r for _, r in sheet.read_candidates() if str(r.get("date", "")).strip()[:10] in days]
    rows.sort(key=lambda r: (-_num(r.get("score")), str(r.get("platform")), str(r.get("username"))))
    with open("today_candidates.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        for r in rows:
            w.writerow([r.get(c, "") for c in COLS])
    lines = [f"## Creators added today ({len(rows)})", "",
             "| " + " | ".join(COLS) + " |", "|" + "---|" * len(COLS)]
    for r in rows:
        lines.append("| " + " | ".join(str(r.get(c, "")).replace("|", "/") for c in COLS) + " |")
    text = "\n".join(lines) + "\n"
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a") as f:
            f.write(text)
    print(f"{len(rows)} candidate rows dated today -> today_candidates.csv")
    top = [r for r in rows if _num(r.get("score")) >= 7]
    print(f"\nScore >= 7 ({len(top)}):")
    for r in top:
        print("  " + " | ".join(str(r.get(c, "")) for c in COLS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
