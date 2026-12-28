# ══════B═══════A════════R════════I═════════O═══════

import json, os, asyncio

from ghost_accounts import GhostAccount

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS_FILE = os.environ.get("MUSIC_ACCOUNTS_FILE", os.path.join(BASE_DIR, "music_accounts.json"))

accounts = []


def _read_json(default_region):
    out = []
    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8-sig") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        return out
    except Exception as e:
        print(f"🎵 خطأ في قراءة music_accounts.json: {e}")
        return out
    region = cfg.get("region") or default_region
    for a in cfg.get("accounts", []):
        uid, pw = str(a.get("uid", "")).strip(), str(a.get("password", "")).strip()
        if uid.isdigit() and pw:
            out.append((uid, pw, a.get("region") or region))
    return out


def load_accounts(default_region="BD"):
    rows, seen = [], set()
    for uid, pw, reg in _read_json(default_region):
        if uid in seen:
            continue
        seen.add(uid)
        rows.append((uid, pw, reg or default_region))
    out = [GhostAccount(uid, pw, reg, f"M{i}") for i, (uid, pw, reg) in enumerate(rows, 1)]
    if not out:
        print("🎵 ما لقيتش حسابات في music_accounts.json — الموسيقى ما تخدمش")
    return out


def start_all(default_region="BD"):
    global accounts
    if accounts:
        return accounts
    accounts = load_accounts(default_region)
    for acc in accounts:
        acc.task = asyncio.create_task(acc.run())
    print(f"🎵 حسابات الموسيقى: {len(accounts)}")
    return accounts


def ready_accounts():
    return [a for a in accounts if a.ready]


def configured_count():
    return len(accounts)


def problems():
    return [(a.label, a.uid, a.last_error or "ما اتصلش بعد") for a in accounts if not a.ready]


def free_accounts():
    return [a for a in accounts if a.ready and not a.busy]


def busy_count():
    return sum(1 for a in accounts if a.busy)
