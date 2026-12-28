# ═══════════════════════════════════════════════════════════════
import asyncio, json, os, socket, sys, time

import login_engine
from tcp_auth import build_online_auth, keep_alive
from xC4 import GeneRaTePk, CrEaTe_ProTo

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS_FILE = os.environ.get("GHOST_ACCOUNTS_FILE", os.path.join(BASE_DIR, "ghost_accounts.json"))
ACCOUNTS_TXT = os.path.join(BASE_DIR, "ghost_accounts.txt")
SESSION_MAX = 2 * 60 * 60
GHOST_SEND_GAP = 0.3


def dbg(msg):
    pass


RAINBOW = ["FF0000", "FF8C00", "FFFF00", "00FF00", "00BFFF", "0066FF", "FF00FF"]


def plain_name(name, color):
    """اسم بلون واحد."""
    return f"[b][c][{color}]{name}"


def rainbow_name(text, palette=RAINBOW):
    """كل حرف بلون"""
    out, i = ["[b][c]"], 0
    for ch in text:
        if ch.isspace():
            out.append(ch)
            continue
        out.append(f"[{palette[i % len(palette)]}]{ch}")
        i += 1
    return "".join(out)


async def build_ghost_packet(team_id, display_name, squad_code, key, iv, ghost_id):

    fields = {1: 61, 2: {1: int(team_id), 2: {1: int(team_id), 2: int(ghost_id), 3: display_name,
              5: 12, 6: 999, 7: 1, 8: {2: 1, 3: 1}, 9: 3}, 3: squad_code}}
    return await GeneRaTePk((await CrEaTe_ProTo(fields)).hex(), "0515", key, iv)


def _tune_socket(writer):

    sock = writer.get_extra_info("socket")
    if sock is None:
        return
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        if sys.platform.startswith("win"):
            sock.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 20000, 5000))
        else:
            if hasattr(socket, "TCP_KEEPIDLE"):
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 20)
            if hasattr(socket, "TCP_KEEPINTVL"):
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 5)
            if hasattr(socket, "TCP_KEEPCNT"):
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 4)
    except Exception as e:
        dbg(f"keepalive setup error: {e}")


class GhostAccount:

    def __init__(self, uid, password, region, label):
        self.uid, self.password, self.region, self.label = str(uid), str(password), region, label
        self.key = self.iv = None
        self.writer = None
        self.ready = False
        self.game_uid = None
        self.task = None
        self.last_error = ""
        self._tasks = set()
        self.busy = False
        self.res = None
        self.data_hook = None

    async def _attach(self, res):

        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(res["online_ip"], int(res["online_port"])), 15)
        _tune_socket(writer)
        auth = build_online_auth(res["bot_uid"], res["token"], int(res["timestamp"]), res["key"], res["iv"])
        writer.write(auth)
        await asyncio.wait_for(writer.drain(), 10)
        t = asyncio.create_task(keep_alive(writer))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        old = self.writer
        self.key, self.iv, self.game_uid = res["key"], res["iv"], res["bot_uid"]
        self.res = res
        self.writer, self.ready = writer, True
        t = asyncio.create_task(self._read(reader, writer))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        if old is not None and old is not writer:
            try:
                old.close()
            except Exception:
                pass
        real = res.get("region")
        warn = f" ⚠️ المنطقة الفعلية {real} غير {self.region}" if real and str(real).upper() != str(self.region).upper() else ""
        print(f"👻 [{self.label}] متصل: {res['bot_uid']} | {res.get('account_name')} | {real}{warn}")

    async def _read(self, reader, writer):
        try:
            while True:
                data = await reader.read(9999)
                if not data:
                    break
                hook = self.data_hook
                if hook is not None and self.writer is writer:
                    try:
                        hook(data)
                    except Exception as e:
                        dbg(f"{self.label} data_hook error: {e}")
        except Exception as e:
            dbg(f"{self.label} read error: {e}")
        finally:
            if self.writer is writer:
                self.ready, self.writer = False, None
            try:
                writer.close()
            except Exception:
                pass

    def _mark_dead(self):
        self.ready = False
        w, self.writer = self.writer, None
        if w is not None:
            try:
                w.close()
            except Exception:
                pass

    async def run(self):
        res, born, quick_fails = None, 0.0, 0
        while True:
            try:
                # لا نبدل جلسة الدخول أثناء استعمال الحساب؛ نؤجل التجديد حتى يصبح متاحا.
                expired = (time.time() - born) >= SESSION_MAX
                need_login = res is None or (expired and not self.busy)
                if need_login:
                    new = await login_engine.do_login(self.uid, self.password, self.region)
                    if new:
                        try:
                            await self._attach(new)
                        except Exception as e:
                            self.last_error = str(e)[:80]
                            if res is not None:
                                born = time.time() - SESSION_MAX + 30
                            await asyncio.sleep(3)
                            continue
                        res, born, quick_fails = new, time.time(), 0
                    elif res is None:
                        self.last_error = "فشل الدخول (تأكد من uid و password)"
                        print(f"👻 [{self.label}] فشل الدخول، نعاود بعد 15 ثانية")
                        await asyncio.sleep(15)
                        continue
                    else:
                        born = time.time() - SESSION_MAX + 60
                elif not self.ready:
                    try:
                        await self._attach(res)
                        quick_fails = 0
                    except Exception as e:
                        quick_fails += 1
                        self.last_error = str(e)[:80]
                        if quick_fails >= 3:
                            res = None
                        await asyncio.sleep(min(2 * quick_fails, 10))
                        continue
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.last_error = str(e)[:80]
                dbg(f"{self.label} error: {e}")
                if res is None:
                    await asyncio.sleep(5)
            await asyncio.sleep(1)

    async def wait_ready(self, timeout=4.0):
        end = time.time() + timeout
        while not self.ready and time.time() < end:
            await asyncio.sleep(0.25)
        return self.ready

    async def send_ghost(self, team, squad, display_name, ghost_id):

        if not (self.ready and self.writer):
            return False
        try:
            pkt = await build_ghost_packet(team, display_name, squad, self.key, self.iv, ghost_id)
            self.writer.write(pkt)
            await asyncio.wait_for(self.writer.drain(), 6)
            return True
        except Exception as e:
            dbg(f"{self.label} send_ghost error: {e}")
            self._mark_dead()
            return False

    async def send_raw(self, pkt):
        if not (self.ready and self.writer):
            return False
        try:
            self.writer.write(pkt)
            await asyncio.wait_for(self.writer.drain(), 6)
            return True
        except Exception as e:
            dbg(f"{self.label} send_raw error: {e}")
            self._mark_dead()
            return False


accounts = []


def _read_txt():
    """ghost_accounts.json : uid:password"""
    out = []
    try:
        with open(ACCOUNTS_TXT, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [x.strip() for x in line.replace(",", ":").replace(";", ":").replace("\t", ":").replace(" ", ":", 1).split(":", 1)]
                if len(parts) == 2 and parts[0].isdigit() and parts[1]:
                    out.append((parts[0], parts[1], None))
                else:
                    print(f"👻 سطر غير صحيح في ghost_accounts.json (لازم uid:password): {line[:30]}")
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"👻 خطأ في قراءة ghost_accounts.json: {e}")
    return out


def _read_json(default_region):
    out = []
    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8-sig") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        return out
    except Exception as e:
        print(f"👻 خطأ في قراءة ghost_accounts.json: {e}")
        return out
    region = cfg.get("region") or default_region
    for a in cfg.get("accounts", []):
        uid, pw = str(a.get("uid", "")).strip(), str(a.get("password", "")).strip()
        if uid.isdigit() and pw:
            out.append((uid, pw, a.get("region") or region))
    return out


def load_accounts(default_region="BD"):
    rows, seen = [], set()
    for uid, pw, reg in _read_txt() + _read_json(default_region):
        if uid in seen:
            continue
        seen.add(uid)
        rows.append((uid, pw, reg or default_region))
    out = [GhostAccount(uid, pw, reg, f"G{i}") for i, (uid, pw, reg) in enumerate(rows, 1)]
    if not out:
        print("👻 ما لقيتش حسابات في ghost_accounts.json — ما فما اشباح")
    return out


def start_all(default_region="BD"):
    global accounts
    if accounts:
        return accounts
    accounts = load_accounts(default_region)
    for acc in accounts:
        acc.task = asyncio.create_task(acc.run())
    print(f"👻 حسابات الاشباح: {len(accounts)}")
    return accounts


def ready_accounts():
    return [a for a in accounts if a.ready]


async def send_ghosts(team, squad, name, colors, base_id, limit=4):
    sent = 0
    lagging = [a for a in accounts if not a.ready]
    if lagging:
        await asyncio.gather(*(a.wait_ready(4) for a in lagging))
    for i, acc in enumerate(ready_accounts()[:limit]):
        if await acc.send_ghost(team, squad, plain_name(name, colors[i % len(colors)]), base_id + i * 7):
            sent += 1
        await asyncio.sleep(GHOST_SEND_GAP)
    return sent


def configured_count():
    return len(accounts)


def problems():
    return [(a.label, a.uid, a.last_error or "ما اتصلش بعد") for a in accounts if not a.ready]


def free_accounts():
    return [a for a in accounts if a.ready and not a.busy]


def busy_count():
    return sum(1 for a in accounts if a.busy)
