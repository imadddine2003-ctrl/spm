# C4 MUSIC BY —͟͞͞★ㅤLOUPIX

import asyncio, glob, hashlib, json, os, random, re, shutil, subprocess, sys, tempfile, time, traceback

import threading

import music_accounts
import ghost_accounts
from tcp_auth import build_chat_auth
from xC4 import DeCode_PackEt, ExiT, AutH_Chat, DecodeWhisperMessage, xSEndMsgsQ
from music_utils import ascii_digits, _ar, L, pick_chat_id, JoinSq_original
from vc_core import (_ytdlp_extra_args, _run, _ffmpeg_executable, cookies_file, VoiceCore, download_audio, encode_audio_file,
                     measure_gain_db, ogg_to_frames, HELLXlog)
from vc_parse import HELLXextract_garena_voice_data


def _env_num(name, default, cast=float):
    try:
        return cast(os.environ.get(name, default))
    except (TypeError, ValueError):
        return cast(default)


MAX_SECONDS = _env_num("MUSIC_MAX_SECONDS", 600, int)
HEAD_SECONDS = _env_num("MUSIC_HEAD_SECONDS", 12, int)
CHUNK_SECONDS = _env_num("MUSIC_CHUNK_SECONDS", 30, int)
BUFFER_AHEAD = 25
CACHE_DIR = os.environ.get("MUSIC_CACHE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "music_cache")
CACHE_MAX = _env_num("MUSIC_CACHE_MAX", 15, int)
VOL_CHUNK_SECONDS = 10
VOL_AHEAD_FRAMES = 50
RESULTS = 5
PICK_TTL = 120
INFO_TTL = 3600
JOIN_TIMEOUT = _env_num("MUSIC_JOIN_TIMEOUT", 6.0)
JOIN_TRIES, VOICE_TRIES, DOWNLOAD_TRIES = 3, 4, 3
LEAVE_DELAY = _env_num("MUSIC_LEAVE_DELAY", 2.0)
GHOST_NAME = os.environ.get("MUSIC_GHOST_NAME", "LOUPIX MUSIC")
MAX_SESSION_SECONDS = _env_num("MUSIC_MAX_SESSION_SECONDS", 3600, int)
IDLE_LEAVE = _env_num("MUSIC_IDLE_LEAVE", 900, int)
VOICE_REUSE_SECONDS = 90
SAY_GAP = 0.4
CMD_COOLDOWN_P = 3
MEMES_DIR = os.environ.get("MEMES_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "memes")
MEME_EXTS = (".mp3", ".wav", ".ogg", ".m4a", ".opus", ".aac", ".webm")
MEME_COUNT = 10
HELP_COOLDOWN = 8
CMD_COOLDOWN_M = 2

DEFAULT_SDK_DOMAIN = "ff.rtc.grtc.garenanow.com"
DEFAULT_VOLUME, MIN_VOLUME, MAX_VOLUME = 100, 1, 300
_REGION_TO_EXT = {
    "EUROPE": "eu", "VN": "vn", "SA": "sa", "BR": "br", "ID": "id", "TW": "tw",
    "TH": "th", "SG": "sg", "ME": "me", "IND": "in", "NA": "na", "LATAM": "la",
}

sessions = {}
active = sessions
user_volume = {}
_info_cache = {}


class MusicError(Exception):
    def __init__(self, *lines):
        super().__init__(lines[0] if lines else "")
        self.lines = lines


from concurrent.futures import ThreadPoolExecutor
_POOL = ThreadPoolExecutor(max_workers=24, thread_name_prefix="music")
_exec_grown = False


def _grow_default_executor():
    global _exec_grown
    if _exec_grown:
        return
    _exec_grown = True
    try:
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=64))
    except Exception:
        pass


async def _blocking(fn, *args):
    return await asyncio.get_running_loop().run_in_executor(_POOL, lambda: fn(*args))


# ────────────────────────────────────────────────
class _Frames:

    def __init__(self):
        self.buf = b""

    def feed(self, data):
        out = []
        if self.buf and (data[:3] == b"\x12\x00\x00" or data[:2] == b"\x05\x00"):
            out.append(self.buf)
            self.buf = b""
        self.buf += data
        while len(self.buf) >= 5:
            n = int.from_bytes(self.buf[3:5], "big")
            end = 5 + n
            if n == 0 or end > 70000:
                out.append(self.buf)
                self.buf = b""
                break
            if len(self.buf) < end:
                break
            out.append(self.buf[:end])
            self.buf = self.buf[end:]
        if len(self.buf) > 200000:
            self.buf = b""
        return out


# ───────────────────────────────────────────────
class Session:
    def __init__(self, ghost, uid, code):
        self.ghost, self.uid, self.code = ghost, str(uid), str(code)
        self.task = None
        self.vc = None
        self.sq = None
        self.in_squad = False
        self.tmp = None
        # الشات
        self.chat_w = None
        self.chat_task = None
        self.chat_id = None
        self.inbox = asyncio.Queue(maxsize=60)
        self.say_lock = asyncio.Lock()
        self.tasks = set()
        self.state = "idle"
        self.stage = ""
        self.load_t0 = 0.0
        self.info = None
        self.title = "..."
        self.duration = None
        self.raw = None
        self.gain_db = 0.0
        self.base = 0
        self.pos_abs = 0
        self.track_id = 0
        self.play_task = None
        self.enc_task = None
        self.play_lock = asyncio.Lock()
        self.volume = user_volume.get(str(uid), DEFAULT_VOLUME)
        self.streaming = False
        self.voice_used = 0.0
        self._gen = 0
        self.pending = {}
        self._p_at = {}
        self.stopped_by_user = False
        self.last_activity = time.time()
        self.started = time.time()
        self.ghost_down_since = None
        self.ready = False      # True بعد ما يدخل السكواد و الصوت
        self.error = None       # آخر خطأ (يطلع في /status)

    def position(self):
        if self.state == "paused":
            return self.pos_abs
        cur = self.vc.current_frame() if self.vc is not None else 0
        return self.base + cur


async def stop_session(ss):
    ss.stopped_by_user = True
    t = ss.task
    if t is None:
        return True     # run_session لسا ما بداش، يشوف stopped_by_user ويحرر الحساب
    if not t.done():
        try:
            await asyncio.wait_for(say(ss, "[FFFF00]👋 البوت خرج من السكواد"), 5)
        except BaseException:
            pass
        t.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(t), 20)
        except BaseException:
            pass
    return True


def reserve(code, uid=None):
    """يحجز حسابا مستقلا لكل طلب، حتى لو كان كود السكواد مستخدما."""
    if music_accounts.configured_count() == 0:
        return None, "no_ghosts"
    free = music_accounts.free_accounts()
    if not free:
        return None, "all_busy" if music_accounts.ready_accounts() else "none_ready"
    g = free[0]
    g.busy = True
    # الحساب لا يمكن حجزه مرتين، لذلك uid الحساب مع كود السكواد مفتاح فريد.
    key = f"{str(code)}:{g.uid}"
    ss = Session(g, uid if uid is not None else 0, code)
    ss.session_key = key
    sessions[key] = ss
    return g, None


def release(ghost, code):
    ghost.busy = False
    ghost.data_hook = None
    key = f"{str(code)}:{ghost.uid}"
    ss = sessions.get(key)
    if ss is not None and ss.ghost is ghost:
        sessions.pop(key, None)


# ────────────────────────────────────────────

def _entry_to_info(d, query):
    url = d.get("webpage_url") or d.get("url") or ""
    if not url.startswith("http") and d.get("id"):
        url = f"https://www.youtube.com/watch?v={d['id']}"
    return {"title": d.get("title") or query, "url": url, "duration": d.get("duration")}


def _search_inproc(q, query, proxy, n=1):
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "noplaylist": True, "skip_download": True,
            "socket_timeout": 10, "retries": 1, "playlistend": n}
    ck = cookies_file()
    if ck:
        opts["cookiefile"] = ck
    if proxy:
        opts["proxy"] = proxy
    with yt_dlp.YoutubeDL(opts) as ydl:
        r = ydl.extract_info(q, download=False) or {}
    entries = [e for e in (r.get("entries") or [r]) if e and (e.get("url") or e.get("id"))]
    full = [e for e in entries if (e.get("duration") or 999) >= 90]
    pick = (full + [e for e in entries if e not in full])[:n]
    out = []
    for e in pick:
        info = _entry_to_info(e, query)
        info["artist"] = (e.get("uploader") or e.get("channel") or "")[:25]
        out.append(info)
    return out


def _search_one(q, query, n=1):

    for attempt in (1, 2):
        try:
            infos = _search_inproc(q, query, "", n)
        except ImportError:
            return _search_subprocess(q, query, n)
        except Exception as e:
            HELLXlog("MUSIC", f"ERROR search {q[:12]} (try {attempt}/2): {str(e)[-150:]}")
            if _is_bot_check(e):
                print("[music] يوتيوب يرفض تسجيل الدخول لازمك تحط cookies جديد في cookies.txt ")
                return []
            continue
        if infos:
            return infos
    return []


def _search_subprocess(q, query, n=1):
    try:
        r = _run([sys.executable, "-m", "yt_dlp", q, "--dump-json", "--no-playlist", "--flat-playlist",
                  "--no-warnings", *_ytdlp_extra_args()], capture_output=True, text=True, timeout=40)
    except Exception as e:
        HELLXlog("MUSIC", f"ERROR search {q[:20]}: {e}")
        return []
    out = [_entry_to_info(json.loads(l), query) for l in r.stdout.splitlines() if l.strip().startswith("{")]
    return out[:n]


def _is_bot_check(err):
    m = str(err).lower()
    return "not a bot" in m or "sign in to confirm" in m or "cookies" in m and "authentication" in m


def _search_sync(query, n=1):
    if query.startswith(("http://", "https://")):
        return _search_one(query, query, 1)
    return _search_one(f"ytsearch{n + 3}:{query}", query, n)


def _yt_info_sync(query):
    r = _search_sync(query, 1)
    return r[0] if r else None


async def search_results(query, n=RESULTS):
    key = (query.strip().lower(), n)
    hit = _info_cache.get(key)
    if hit and time.time() - hit[0] < INFO_TTL:
        return hit[1]
    res = await _blocking(_search_sync, query, n)
    if res:
        _info_cache[key] = (time.time(), res)
    return res


async def yt_info(query):
    res = await search_results(query, 1)
    return res[0] if res else None


# ────────────────────────────────────────────
def _fmt_dur(d):
    return f"{int(d // 60)}:{int(d % 60):02d}" if d else "--:--"


def _cache_path(url):
    return os.path.join(CACHE_DIR, hashlib.sha1(url.encode("utf-8")).hexdigest()[:20])


def cache_get(url):
    for f in glob.glob(_cache_path(url) + ".*"):
        if os.path.getsize(f) > 0:
            os.utime(f, None)
            return f
    return None


def cache_put(url, src):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        dst = _cache_path(url) + os.path.splitext(src)[1]
        shutil.move(src, dst)
        in_use = {s.raw for s in sessions.values() if s.raw}
        files = sorted(glob.glob(os.path.join(CACHE_DIR, "*.*")), key=os.path.getmtime, reverse=True)
        for old in files[max(CACHE_MAX, 1):]:
            if old not in in_use and old != dst:
                try:
                    os.remove(old)
                except OSError:
                    pass
        return dst
    except Exception as e:
        HELLXlog("MUSIC", f"ERROR cache_put: {e}")
        return src


# ───────────────────────────────────────────
async def _download(info, tmp):
    url = info["url"]
    last = None
    for n, alt in enumerate((False, True, 2), 1):
        try:
            return await _blocking(download_audio, url, tmp, alt)
        except Exception as e:
            last = e
            HELLXlog("MUSIC", f"ERROR download (try {n}/3): {type(e).__name__}: {e}")
            await asyncio.sleep(0.3)
    if _is_bot_check(last):
        print("[music] يوتيوب رفض الكوكيز: cookies.txt جديد من اسحبه و حطه ")
    raise MusicError("[FF0000]❌ فشل تحميل الاغنية", "[FFFF00]جرب اغنية ثانية") from last



_inflight = {}


async def _fetch_raw(info):
    url = info["url"]
    raw = cache_get(url)
    if raw:
        return raw
    fut = _inflight.get(url)
    if fut is None:
        async def _job():
            d = tempfile.mkdtemp(prefix="mdl_")
            r = None
            try:
                r = cache_put(url, await _download(info, d))
                return r
            finally:
                if not (r and os.path.abspath(os.path.dirname(r)) == os.path.abspath(d)):
                    shutil.rmtree(d, ignore_errors=True)
        fut = asyncio.ensure_future(_job())
        _inflight[url] = fut

        def _done(f, u=url):
            _inflight.pop(u, None)
            if not f.cancelled():
                f.exception()
        fut.add_done_callback(_done)
    return await asyncio.shield(fut)


def _prefetch(info):

    if not info.get("url") or (info.get("duration") or 0) > MAX_SECONDS or len(_inflight) >= 3:
        return
    if cache_get(info["url"]) or info["url"] in _inflight:
        return

    async def _go():
        try:
            await _fetch_raw(info)
        except BaseException:
            pass
    asyncio.ensure_future(_go())


def _voice_ctx(res):
    domain, vport = DEFAULT_SDK_DOMAIN, None
    try:
        vd = HELLXextract_garena_voice_data(res.get("login_raw") or b"")
    except Exception:
        vd = {"idc_servers": [], "webrtc": None}
    w = vd.get("webrtc")
    if w and w.get("domains"):
        domain = w["domains"][0]
    for e in vd.get("idc_servers", []):
        try:
            p = int(e["ip_port"].split(":")[1])
        except Exception:
            continue
        if e.get("idc") == "IDC2":
            vport = p
            break
        vport = vport or p
    prefix = str(res.get("region") or "ME").upper()
    return domain, vport, prefix, _REGION_TO_EXT.get(prefix, prefix.lower()[:2])



# ───────────────────────────────────────────────
async def say(ss, *lines):
    cid = ss.chat_id or pick_chat_id(ss.sq or {})
    if not cid:
        return False
    async with ss.say_lock:
        for attempt in (1, 2, 3):
            w = ss.chat_w
            if w is not None:
                try:
                    pkt = await xSEndMsgsQ(L(*lines), int(cid), ss.ghost.key, ss.ghost.iv)
                    w.write(pkt)
                    await asyncio.wait_for(w.drain(), 6)
                    await asyncio.sleep(SAY_GAP)
                    return True
                except Exception as e:
                    HELLXlog("CHAT", f"ERROR say (try {attempt}/3): {type(e).__name__}: {e}")
            await asyncio.sleep(1.0)
        return False


_TAG_RE = re.compile(r"\[[0-9A-Za-z]{1,6}\]")


def _plain(text):
    return _TAG_RE.sub("", str(text))


async def _safe_pm(uid, *lines):
    # ما فما رسائل خاصة في وضع الـ API، نطبعو الحدث في الكونصول بس
    print(f"[music:{uid}] " + " | ".join(_plain(x) for x in lines))


async def _leave_and_haunt(ss):
    await _leave_squad(ss)
    await asyncio.sleep(0.6)
    sq = ss.sq or {}
    if not (sq.get("team") and sq.get("squad")):
        return
    ok = await ss.ghost.send_ghost(sq["team"], sq["squad"], ghost_accounts.rainbow_name(GHOST_NAME),
                                   int(time.time()) + random.randint(0, 999))
    if not ok:
        HELLXlog("MUSIC", "ERROR ghost packet not sent")


# ───────────────────────────────────────────────
class _JoinWatcher:

    def __init__(self):
        self.fut = asyncio.get_running_loop().create_future()
        self.fb = _Frames()
        self.fallback = None
        self._timer = None

    def feed(self, data: bytes):
        if self.fut.done():
            return
        chunks = self.fb.feed(data)
        chunks.append(data)
        for ch in chunks:
            hx = ch.hex()
            if hx.startswith("0500"):
                asyncio.ensure_future(self._decode(hx))

    async def _decode(self, hx):
        try:
            pj = json.loads(await DeCode_PackEt(hx[10:]))
            f5 = pj.get("5", {}).get("data", {})
            if not (isinstance(f5, dict) and "17" in f5 and "1" in f5):
                return
            info = {"team": f5["1"].get("data"), "region": f5["17"].get("data"),
                    "squad": f5["31"].get("data") if "31" in f5 else None}
            if not (info["team"] and info["region"]) or self.fut.done():
                return
            if info["squad"]:
                self.fut.set_result(info)
            elif self.fallback is None:
                self.fallback = info
                loop = asyncio.get_running_loop()
                self._timer = loop.call_later(1.0, lambda: (not self.fut.done()) and self.fut.set_result(info))
        except Exception:
            pass

    def cancel(self):
        if self._timer:
            self._timer.cancel()


async def _join_squad(ss):
    ghost = ss.ghost
    for attempt in range(1, JOIN_TRIES + 1):
        if not ghost.ready:
            await ghost.wait_ready(8)

        try:
            await ghost.send_raw(await ExiT(None, ghost.key, ghost.iv))
        except Exception:
            pass
        await asyncio.sleep(0.6 if attempt == 1 else 1.2)
        watcher = _JoinWatcher()
        ghost.data_hook = watcher.feed
        try:
            pkt = await JoinSq_original(ss.code, ghost.key, ghost.iv)
            if await ghost.send_raw(pkt):
                ss.in_squad = True
                try:
                    ss.sq = await asyncio.wait_for(watcher.fut, JOIN_TIMEOUT + (attempt - 1) * 2)
                    break
                except asyncio.TimeoutError:
                    if watcher.fallback:
                        ss.sq = watcher.fallback
                        break
                    HELLXlog("MUSIC", f"ERROR join timeout (try {attempt}/{JOIN_TRIES})")
            else:
                HELLXlog("MUSIC", f"ERROR join send failed (try {attempt}/{JOIN_TRIES})")
                await asyncio.sleep(0.5)
        finally:
            watcher.cancel()
            ghost.data_hook = None
    if ss.sq is None:
        ss.in_squad = False
        raise MusicError("[FF0000]❌ ما قدرت ندخل السكواد", "[FFFF00]تأكد من الكود و ان السكواد مو ممتلئ")


async def _leave_squad(ss):
    if not ss.in_squad:
        return
    ss.in_squad = False
    try:
        await ss.ghost.send_raw(await ExiT(None, ss.ghost.key, ss.ghost.iv))
    except Exception as e:
        HELLXlog("MUSIC", f"ERROR leave squad: {e}")


# ───────────────────────────────────────────────
async def _chat_connect(ss):
    res, ghost = ss.ghost.res, ss.ghost
    old = ss.chat_w
    if old is not None:
        try:
            old.close()
        except Exception:
            pass
    r, w = await asyncio.wait_for(asyncio.open_connection(res["chat_ip"], int(res["chat_port"])), 8)
    auth = build_chat_auth(int(res["bot_uid"]), res["token"], int(res["timestamp"]),
                           res["key"], res["iv"])
    w.write(auth)
    await w.drain()
    w.write(await AutH_Chat(3, ss.sq["team"], int(ss.sq["region"]), ghost.key, ghost.iv))
    await w.drain()
    ss.chat_w = w
    return r


async def _open_chat(ss):
    last = None
    for _ in range(3):
        try:
            return await _chat_connect(ss)
        except Exception as e:
            last = e
            HELLXlog("CHAT", f"ERROR ghost chat connect failed: {e}")
            await asyncio.sleep(0.8)
    raise MusicError("[FF0000]❌ ما قدرت نفتح شات السكواد", "[FFFF00]عاود المحاولة") from last


async def _chat_loop(ss, r):

    fb = _Frames()
    while True:
        try:
            while True:
                data = await r.read(9999)
                if not data:
                    break
                for fr in fb.feed(data):
                    hx = fr.hex()
                    if not hx.startswith("120000"):
                        continue
                    try:
                        m = await DecodeWhisperMessage(hx[10:])
                        item = (m.Data.uid, m.Data.Details.Nickname, m.Data.msg, m.Data.chat_type, m.Data.Chat_ID)
                    except Exception:
                        continue
                    try:
                        ss.inbox.put_nowait(item)
                    except asyncio.QueueFull:
                        pass
        except asyncio.CancelledError:
            raise
        except Exception as e:
            HELLXlog("CHAT", f"ERROR chat read: {type(e).__name__}: {e}")
        if ss.stopped_by_user:
            return
        for attempt in range(1, 6):
            await asyncio.sleep(min(attempt, 3))
            try:
                r = await _chat_connect(ss)
                fb = _Frames()
                break
            except Exception as e:
                HELLXlog("CHAT", f"ERROR chat reconnect {attempt}/5: {e}")
        else:
            return


# ────────────────────────────────────────────────
async def _connect_voice(ss):
    res = ss.ghost.res
    loop = asyncio.get_running_loop()
    domain, vport, prefix, ext = _voice_ctx(res)
    import vc_packets
    for attempt in range(1, VOICE_TRIES + 1):
        if attempt >= 3 and not vc_packets._is_legacy(res["bot_uid"]):
            vc_packets.use_legacy_identity(res["bot_uid"])
        cand = VoiceCore()
        cand.init_voice_state(uid=str(res["bot_uid"]), region_id=int(ss.sq["region"]),
                              region_prefix=prefix, ext_region=ext)
        cand._sdk_verify_domain = domain
        cand.voice_port = vport
        cand._loop_track = False
        cand._connect_started = asyncio.ensure_future(cand._voice_connect())
        end = loop.time() + 7.0
        while loop.time() < end:
            if cand._voice_ip and cand._voice_port:
                break
            ct = cand._voice_connect_task
            if cand._connect_started.done() and (ct is None or ct.done()):
                break
            await asyncio.sleep(0.1)
        if cand._voice_ip and cand._voice_port:
            ss.vc = cand
            ss.voice_used = time.time()
            return
        HELLXlog("MUSIC", f"ERROR voice connect failed (try {attempt}/{VOICE_TRIES})")
        await cand.stop_voice()
        await asyncio.sleep(0.4)
    raise MusicError("[FF0000]❌ فشل الاتصال بالصوت", "[FFFF00]عاود تكتب الاغنية")


def _voice_ok(vc):
    try:
        w = vc._voice_writer
        pt = vc._voice_ping_task
        return bool(vc._voice_ip and w is not None and not w.transport.is_closing() and pt is not None and not pt.done())
    except Exception:
        return False


async def _ensure_voice(ss, force=False):
    vc = ss.vc
    if (not force and vc is not None and _voice_ok(vc)
            and time.time() - ss.voice_used < VOICE_REUSE_SECONDS):
        return
    if vc is not None:
        try:
            await vc.stop_voice()
        except Exception:
            pass
        ss.vc = None
    await _connect_voice(ss)


# ────────────────────────────────────────────────
def _purge_tmp(ss):
    try:
        for f in glob.glob(os.path.join(ss.tmp, "*")):
            try:
                os.remove(f)
            except OSError:
                pass
    except Exception:
        pass


async def _reencode(ss, offset, first_chunk=None, first_done=None):
    vc = ss.vc
    ss._gen += 1
    gen, volume, pos = ss._gen, ss.volume, offset
    chunk = first_chunk or CHUNK_SECONDS
    vc.expect_more()
    try:
        while True:
            remaining = MAX_SECONDS - (ss.base + pos) * 0.02
            if remaining <= 0.5:
                break
            while pos - vc.current_frame() > BUFFER_AHEAD * 50:
                await asyncio.sleep(1.0)
                if gen != ss._gen:
                    return
            length = min(chunk, remaining)
            start = (ss.base + pos) * 0.02
            ogg = await _blocking(
                lambda: encode_audio_file(ss.raw, ss.tmp, None, volume / 100.0, length, ss.gain_db,
                                          f"r{gen}_{pos}.opus", start))
            if gen != ss._gen:
                return
            n = vc.splice_frames(pos, ogg, final=False)
            pos += n
            if first_done is not None and not first_done.is_set():
                first_done.set()
            if n < length * 50 - 10:
                break
            chunk = CHUNK_SECONDS
    except asyncio.CancelledError:
        raise
    except Exception as e:
        HELLXlog("MUSIC", f"ERROR reencode: {type(e).__name__}: {e}")
    finally:
        if first_done is not None:
            first_done.set()
    if gen == ss._gen:
        vc.give_up_more()


def _start_encode(ss, offset, first_chunk=None, first_done=None):
    if ss.enc_task and not ss.enc_task.done():
        ss.enc_task.cancel()
    ss.enc_task = asyncio.ensure_future(_reencode(ss, offset, first_chunk, first_done))


async def set_volume(ss, percent):
    percent = max(MIN_VOLUME, min(MAX_VOLUME, int(percent)))
    user_volume[ss.uid] = ss.volume = percent
    if not (ss.streaming and ss.vc is not None and ss.raw):
        return True
    done = asyncio.Event()
    _start_encode(ss, ss.vc.current_frame() + VOL_AHEAD_FRAMES, VOL_CHUNK_SECONDS, done)
    try:
        await asyncio.wait_for(done.wait(), 30)
    except asyncio.TimeoutError:
        return False
    return True


async def _stop_audio(ss):

    ss._gen += 1
    if ss.streaming:
        ss.voice_used = time.time()
    ss.streaming = False
    pend = []
    et = ss.enc_task
    if et is not None and not et.done():
        et.cancel()
        pend.append(et)
    vc = ss.vc
    if vc is not None:
        ev = getattr(vc, "_udp_stop", None)
        if ev is not None:
            ev.set()
        ut = getattr(vc, "_udp_task", None)
        if ut is not None and not ut.done():
            ut.cancel()
            pend.append(ut)
        vc.give_up_more()
    if pend:
        try:
            await asyncio.wait(pend, timeout=3)
        except Exception:
            pass
    await asyncio.sleep(0.05)


async def _halt_track(ss):
    t, ss.play_task = ss.play_task, None
    if t is not None and not t.done() and t is not asyncio.current_task():
        t.cancel()
        try:
            await asyncio.wait({t}, timeout=8)
        except Exception:
            pass
    await _stop_audio(ss)


async def _load_media(ss, info):
    dur = info.get("duration")
    if dur and dur > MAX_SECONDS:
        raise MusicError(f"[FF0000]❌ الاغنية طويلة ({int(dur // 60)} دقيقة)",
                         f"[FFFF00]الحد الاقصى {MAX_SECONDS // 60} دقائق")
    if not info.get("url") and not info.get("file"):
        raise MusicError("[FF0000]❌ ما لقيت الاغنية، جرب اسم آخر")
    ss.title, ss.duration = info["title"][:60], dur
    _purge_tmp(ss)
    ss.stage = "download"
    if info.get("file"):
        if not os.path.isfile(info["file"]):
            raise MusicError("[FF0000]❌ ملف الميم ما لقيتوش")
        raw = info["file"]
    else:
        raw = await _fetch_raw(info)
    ss.stage = "convert"
    ss.raw = raw
    ss.gain_db = await _blocking(measure_gain_db, raw, 12)


async def _encode_head(ss, start_abs):

    start_s = start_abs * 0.02
    left = (ss.duration - start_s) if ss.duration else None
    short = left is not None and left <= HEAD_SECONDS + 10
    seconds = max(1.0, min(MAX_SECONDS - start_s, left)) if short else HEAD_SECONDS
    ss._gen += 1
    tag, volume = f"head_{ss._gen}", ss.volume
    ogg = await _blocking(lambda: encode_audio_file(ss.raw, ss.tmp, None, volume / 100.0, seconds, ss.gain_db,
                                                    f"{tag}.opus", start_s))
    return ogg, short


async def _stream(ss, head_ogg, complete):

    vc = ss.vc
    vc.give_up_more()
    vc._track_current_frame = 0
    if not complete:
        vc.expect_more()
    ut = asyncio.ensure_future(vc._voice_udp_loop(vc._voice_ip, vc._voice_port, ogg_data=head_ogg))
    vc._udp_task = ut
    ss.state = "playing"
    ss.streaming = True
    if not complete:
        _start_encode(ss, len(ogg_to_frames(head_ogg)))
    try:
        
        await asyncio.wait({ut}, timeout=MAX_SECONDS + 60)
        if not ut.done():
            ut.cancel()
    finally:
        ss.streaming = False
        if ss.enc_task is not None and not ss.enc_task.done():
            ss.enc_task.cancel()
            await asyncio.wait({ss.enc_task}, timeout=3)
    ss.voice_used = time.time()
    if ut.done() and not ut.cancelled() and ut.exception() is None:
        return (not getattr(vc, "_more_coming", False)) and vc.current_frame() >= vc.frame_count() - 3
    if ut.done() and not ut.cancelled():
        HELLXlog("MUSIC", f"ERROR udp: {ut.exception()}")
    return False


async def _run_track(ss, tid, info, resume_abs=None):
    start = resume_abs or 0
    is_meme = bool(info.get("meme"))
    try:
        if resume_abs is None:
            ss.state = "loading"
            await _load_media(ss, info)
            if tid != ss.track_id:
                return
        retries = 0
        while True:
            ss.base = start
            head, complete = await _encode_head(ss, start)
            if tid != ss.track_id:
                return
            if not head:
                if ss.duration and start * 0.02 < ss.duration - 10 and start * 0.02 < MAX_SECONDS - 10:
                    raise MusicError("[FF0000]❌ ما قدرت نكمل الاغنية", "[FFFF00]اكتب @p <اسم> من جديد")
                break
            await _ensure_voice(ss, force=retries > 0)
            if tid != ss.track_id:
                return
            if retries == 0 and resume_abs is None and not is_meme:
                await say(ss, "[00FF00]🎵 يشغل الان:", f"[FFFFFF]{ss.title}")
            ended = await _stream(ss, head, complete)
            if tid != ss.track_id:
                return
            if ended and ss.vc is not None and ss.duration:
                played_s = (ss.base + ss.vc.current_frame()) * 0.02
                if played_s < min(ss.duration, MAX_SECONDS) - 8:
                    HELLXlog("MUSIC", f"WARN false end at {played_s:.0f}s of {ss.duration}s -> resume")
                    ended = False
            if ended:
                break
            
            start = ss.base + ss.vc.current_frame() if ss.vc is not None else start
            retries += 1
            HELLXlog("MUSIC", f"ERROR voice dropped, resume from {start} (retry {retries})")
            if retries > 3:
                raise MusicError("[FF0000]❌ انقطع الصوت", "[FFFF00]اكتب الاغنية من جديد")
        ss.state, ss.info = "idle", None
        ss.last_activity = time.time()
        if not is_meme:
            await say(ss, "[00FF00]✅ انتهت الاغنية", "[FFFFFF]اكتب @p <اسم اغنية> لاغنية ثانية")
    except asyncio.CancelledError:
        raise
    except MusicError as e:
        if tid == ss.track_id:
            ss.state, ss.info = "idle", None
            ss.last_activity = time.time()
            await say(ss, *e.lines)
    except Exception as e:
        HELLXlog("MUSIC", f"ERROR track: {type(e).__name__}: {e}")
        traceback.print_exc()
        if tid == ss.track_id:
            ss.state, ss.info = "idle", None
            ss.last_activity = time.time()
            await say(ss, "[FF0000]❌ صارت مشكلة في تشغيل الاغنية", "[FFFF00]جرب مرة ثانية")
    finally:
        if tid == ss.track_id:
            await _stop_audio(ss)


async def _start_track(ss, info):
    async with ss.play_lock:
        ss.track_id += 1
        await _halt_track(ss)
        ss.info, ss.state, ss.base, ss.pos_abs = info, "loading", 0, 0
        ss.stage, ss.load_t0 = "download", time.time()
        ss.last_activity = time.time()
        tid = ss.track_id
        ss.play_task = asyncio.ensure_future(_run_track(ss, tid, info))


# ────────────────────────────────────────────────
_dur_cache = {}


def _probe_duration(path):
    
    try:
        key = (path, os.path.getmtime(path))
        if key in _dur_cache:
            return _dur_cache[key]
        r = subprocess.run([_ffmpeg_executable(), "-hide_banner", "-i", path],
                           capture_output=True, text=True, timeout=20)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
        d = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else None
        _dur_cache[key] = d
        return d
    except Exception:
        return None


def list_memes():
    
    out = {}
    try:
        names = {}
        try:
            with open(os.path.join(MEMES_DIR, "names.json"), encoding="utf-8") as f:
                names = {str(k): str(v) for k, v in json.load(f).items()}
        except Exception:
            pass
        for fn in sorted(os.listdir(MEMES_DIR)):
            stem, ext = os.path.splitext(fn)
            if ext.lower() not in MEME_EXTS:
                continue
            m = re.search(r"\d+", stem)
            if not m or int(m.group()) in out:
                continue
            n = int(m.group())
            out[n] = {"file": os.path.join(MEMES_DIR, fn), "title": names.get(str(n)) or f"MEME {n}"}
    except OSError:
        pass
    return out


async def _cmd_meme(ss, uid, n):
    now = time.time()
    key = "m" + str(uid)
    if now - ss._p_at.get(key, 0) < CMD_COOLDOWN_M:
        return
    ss._p_at[key] = now
    meme = list_memes().get(n)
    if meme is None:
        return await say(ss, f"[FF0000]❌ الميم M{n} موش موجود", "[FFFF00]اكتب @M باش تشوف الميمز الي عندك")
    info = {"title": f"ميمز M{n}", "file": meme["file"], "meme": True,
            "duration": await _blocking(_probe_duration, meme["file"])}
    await say(ss, "[FF69B4]😂 جاري تشغيل الميمز...")
    await _start_track(ss, info)


async def _announce_memes(ss):
    """عرض قائمة ملفات الميمز المتاحة داخل مجلد MEMES_DIR."""
    memes = list_memes()

    if not memes:
        await say(ss, "[FFFF00]لا توجد ميمز متاحة حالياً")
        return

    lines = ["[FF69B4]━━━ قائمة الميمز ━━━"]
    for number, meme in sorted(memes.items()):
        title = str(meme.get("title") or f"MEME {number}")
        lines.append(f"[FFFFFF]@M{number} - {title}")

    # إرسال القائمة على دفعات لتجنب تجاوز حد طول رسالة الشات.
    chunk_size = 12
    for start in range(0, len(lines), chunk_size):
        await say(ss, *lines[start:start + chunk_size])


async def _cmd_memes_list(ss):
    await _announce_memes(ss)


# ───────────────────────── اوامر السكواد ─────────────────────────
def _bar(pos_s, total_s, n=10):
    """27% ███▒▒▒▒▒▒▒"""
    if not total_s:
        return ""
    ratio = max(0.0, min(1.0, pos_s / total_s))
    k = int(n * ratio)
    return f"[FFFFFF]{int(ratio * 100)}% [00FF00]{'█' * k}[888888]{'▒' * (n - k)}"


_ROW_COLORS = ("FFD700", "00FFFF", "FF69B4", "00FF7F", "FFA500", "DA70D6", "00BFFF")


def _results_lines(res):
    
    lines = ["[00FFFF]━━━━ 🎶 Ｃ4   MUSIC 🎶 ━━━━", "",
             "[00FF7F]🎧 اختار رقم الاغنية (ارسل الرقم)", ""]
    for i, r in enumerate(res, 1):
        c = _ROW_COLORS[(i - 1) % len(_ROW_COLORS)]
        dur = f" [AAAAAA]⏱ {_fmt_dur(r['duration'])}" if r.get("duration") else ""
        lines += [f"[{c}]【{i}】 [FFFFFF]{r['title'][:36]}{dur}", ""]
    lines += ["[FF4D4D]✖ [808080]0 = الغاء", "[00FFFF]━━━━━━━━━━━━━━━━━━━━"]
    return lines


async def _cmd_search(ss, uid, query):
    now = time.time()
    if now - ss._p_at.get(uid, 0) < CMD_COOLDOWN_P:
        return
    ss._p_at[uid] = now
    await say(ss, "[00BFFF]🔎 نبحث عن الاغنية...")
    res = await search_results(query)
    if not res:
        return await say(ss, "[FF0000]❌ ما لقيت الاغنية، جرب اسم آخر")
    if query.startswith(("http://", "https://")):
        return await _start_track(ss, res[0])
    ss.pending[uid] = {"results": res, "t": time.time()}
    _prefetch(res[0])
    await say(ss, *_results_lines(res))


async def _cmd_pick(ss, uid, n):
    p = ss.pending.get(uid)
    if not p or time.time() - p["t"] > PICK_TTL:
        ss.pending.pop(uid, None)
        return
    if n == 0:
        ss.pending.pop(uid, None)
        return await say(ss, "[FFFF00]تم الغاء الاختيار")
    if not 1 <= n <= len(p["results"]):
        return await say(ss, f"[FF0000]اختار رقم من 1 الى {len(p['results'])}")
    ss.pending.pop(uid, None)
    info = p["results"][n - 1]
    await say(ss, "[00BFFF]⏳ نحمل الاغنية:", f"[FFFFFF]{info['title'][:50]}")
    await _start_track(ss, info)


async def _cmd_pause(ss):
    if ss.state == "paused":
        return await say(ss, "[FFFF00]الاغنية موقوفة اصلا، اكتب @C باش تكمل")
    if ss.state == "loading":
        return await say(ss, "[FFFF00]استنى الاغنية تتحمل")
    if ss.state != "playing":
        return await say(ss, "[FFFF00]ما فيه اغنية شغالة")
    async with ss.play_lock:
        if ss.state != "playing":
            return
        pos = ss.position()
        ss.track_id += 1
        await _halt_track(ss)
        ss.pos_abs, ss.state = pos, "paused"
        ss.last_activity = time.time()
    await say(ss, "[FFFF00]⏸ وقفت الاغنية مؤقتا", "[FFFFFF]اكتب @C باش تكمل")


async def _cmd_continue(ss):
    if ss.state in ("playing", "loading"):
        return await say(ss, "[00FF7F]▶ الاغنية شغالة اصلا")
    if ss.state != "paused":
        return await say(ss, "[FFFF00]ما فيه اغنية موقوفة")
    async with ss.play_lock:
        if ss.state != "paused" or ss.info is None:
            return
        ss.track_id += 1
        tid = ss.track_id
        at = ss.pos_abs * 0.02
        ss.state = "loading"
        ss.stage = "convert"
        ss.load_t0 = time.time()
        ss.play_task = asyncio.ensure_future(_run_track(ss, tid, ss.info, resume_abs=ss.pos_abs))
    await say(ss, "[00FF7F]▶ مواصلة الاغنية", f"[FFFFFF]{ss.title}", f"[AAAAAA]من {_fmt_dur(at)}")


async def _cmd_stop(ss):
    if ss.state == "idle":
        return await say(ss, "[FFFF00]ما فيه اغنية شغالة")
    async with ss.play_lock:
        ss.track_id += 1
        await _halt_track(ss)
        ss.state, ss.info = "idle", None
        ss.last_activity = time.time()
    await say(ss, "[FFFF00]⏹ وقفت الاغنية", "[FFFFFF]اكتب @p <اسم اغنية> لاغنية جديدة")


async def _cmd_volume(ss, raw):
    raw = ascii_digits(raw or "").replace("%", "")
    if not raw.isdigit():
        return await say(ss, f"[FF0000]الاستعمال: @S <{MIN_VOLUME}-{MAX_VOLUME}>",
                         f"[FFFF00]الصوت الحالي {ss.volume}% (100 = عادي)")
    pct = max(MIN_VOLUME, min(MAX_VOLUME, int(raw)))
    ok = await set_volume(ss, pct)
    await say(ss, f"[00FF00]🔊 الصوت الان {pct}%" if ok else "[FF0000]❌ فشل تغيير الصوت")


async def _cmd_where(ss):
    if ss.state == "idle" or ss.info is None:
        return await say(ss, "[FFFF00]ما فيه اغنية شغالة")
    if ss.state == "loading":
        what = "نحمل الاغنية" if ss.stage == "download" else "نجهز الصوت"
        el = int(time.time() - ss.load_t0) if ss.load_t0 else 0
        return await say(ss, f"[00BFFF]⏳ {what}... ({el}ث)", f"[FFFFFF]{ss.title}")
    pos_s = ss.position() * 0.02
    total = ss.duration
    head = "[FFFF00]⏸ موقوفة:" if ss.state == "paused" else "[00FF00]🎵 يشغل الان:"
    lines = [head, f"[FFFFFF]{ss.title}"]
    bar = _bar(pos_s, total)
    if bar:
        lines.append(bar)
    lines.append(f"[FFFFFF]{_fmt_dur(pos_s)}/{_fmt_dur(total)}")
    await say(ss, *lines)


async def _handle_chat(ss, uid, raw):
    text = (raw or "").strip()
    if not text:
        return
    uid_s = str(uid)
    if text[0] not in ("@", "＠"):
        t = ascii_digits(text)
        if t.isdigit() and len(t) == 1:
            await _cmd_pick(ss, uid_s, int(t))
        return
    parts = text[1:].split()
    if not parts:
        return
    tok, rest = _ar(parts[0]), parts[1:]
    m = re.fullmatch(r"s(\d+)", tok)
    if m:
        return await _cmd_volume(ss, m.group(1))
    if tok in ("علمني", "help"):
        now = time.time()
        if now - ss._p_at.get("help", 0) < HELP_COOLDOWN:
            return
        ss._p_at["help"] = now
        return await _announce_help(ss)
    m = re.fullmatch(r"(?:m|م)(\d+)", tok)
    if m:
        return await _cmd_meme(ss, uid_s, int(m.group(1)))
    if tok in ("m",):
        d = ascii_digits(rest[0]) if rest else ""
        if d.isdigit():
            return await _cmd_meme(ss, uid_s, int(d))
        return await _cmd_memes_list(ss)
    if tok == "p":
        query = " ".join(rest)[:100].strip()
        if not query:
            return await say(ss, "[FF0000]الاستعمال: @p <اسم الاغنية>")
        return await _cmd_search(ss, uid_s, query)
    if tok == "a":
        return await _cmd_pause(ss)
    if tok == "c":
        return await _cmd_continue(ss)
    if tok == "st":
        return await _cmd_stop(ss)
    if tok == "s":
        return await _cmd_volume(ss, rest[0] if rest else "")
    if tok == "b":
        return await _cmd_where(ss)


async def _guarded(ss, coro):
    try:
        await coro
    except asyncio.CancelledError:
        raise
    except Exception as e:
        HELLXlog("MUSIC", f"ERROR command: {type(e).__name__}: {e}")
        traceback.print_exc()


async def _announce_help(ss):
    await say(ss,
              "[00FFFF]━━━ 🎵Ｃ4ㅤ MUSIC 🎵 ━━━", "",
              "[00BFFF]★ @p <اسم> [FFFFFF]🔎 شغل اغنية", "",
              "[FFD700]★ @A [FFFFFF]⏸ ايقاف مؤقت", "",
              "[00FF7F]★ @C [FFFFFF]▶ مواصلة الاغنية", "",
              "[FF4D4D]★ @St [FFFFFF]⏹ ايقاف الاغنية", "",
              "[FFA500]★ @S <1-300> [FFFFFF]🔊 الصوت", "",
              "[DA70D6]★ @B [FFFFFF]📍 وين وصلت الاغنية")
    await _announce_memes(ss)


async def _command_loop(ss):
    while True:
        try:
            item = await asyncio.wait_for(ss.inbox.get(), 3.0)
        except asyncio.TimeoutError:
            item = None
        if item is not None:
            uid, nick, raw, chat_type, chat_id = item
            if chat_type == 0 and str(uid) != str(ss.ghost.game_uid):
                if chat_id:
                    ss.chat_id = int(chat_id)
                t = asyncio.ensure_future(_guarded(ss, _handle_chat(ss, uid, raw)))
                ss.tasks.add(t)
                t.add_done_callback(ss.tasks.discard)
        
        now = time.time()
        if ss.chat_task is not None and ss.chat_task.done():
            raise MusicError("[FF0000]❌ انقطع اتصال الشات", "[FFFF00]اكتب @مسيقى <كود> من جديد")
        if ss.ghost.ready:
            ss.ghost_down_since = None
        else:
            ss.ghost_down_since = ss.ghost_down_since or now
            if now - ss.ghost_down_since > 45:
                raise MusicError("[FF0000]❌ حساب الموسيقى انفصل", "[FFFF00]اكتب @مسيقى <كود> من جديد")
        if MAX_SESSION_SECONDS > 0 and now - ss.started > MAX_SESSION_SECONDS:
            await say(ss, "[FFFF00]⏰ انتهت مدة حجز البوت، خرج من السكواد")
            await _safe_pm(ss.uid, "[FFFF00]⏰ انتهت مدة الحجز، البوت خرج من السكواد")
            return
        if ss.state in ("idle", "paused") and now - ss.last_activity > IDLE_LEAVE:
            await say(ss, "[FFFF00]👋 البوت خرج لانو ما استعملتوهش", "[FFFFFF]اكتبو @مسيقى <كود> باش يرجع")
            await _safe_pm(ss.uid, "[FFFF00]👋 البوت خرج من السكواد (ما فما اغنية)")
            return


# ───────────────────────────────────────────────
async def run_session(ghost, uid, code, first=None):
    """يدخل السكواد، يفتح الشات و الصوت، و يشغل اول اغنية (لو موجودة) ثم يستنى اوامر السكواد"""
    _grow_default_executor()
    key = f"{str(code)}:{ghost.uid}"
    ss = sessions.get(key) or Session(ghost, uid, code)
    ss.session_key = key
    sessions[key] = ss
    ss.task = asyncio.current_task()
    ss.tmp = tempfile.mkdtemp(prefix="music_")
    try:
        if ss.stopped_by_user:
            return
        await _join_squad(ss)
        reader = await _open_chat(ss)
        ss.chat_task = asyncio.ensure_future(_chat_loop(ss, reader))
        # الاتصال بالصوت لا يُنتظر هنا: _run_track يستدعي _ensure_voice تلقائيا قبل البث،
        # فلا يبقى البوت في السكواد بلا داعي أثناء محاولات الصوت الفاشلة.
        ss.ready = True
        ss.last_activity = time.time()
        await _safe_pm(uid, "[00FF00]✅ البوت دخل السكواد")
        await _announce_help(ss)
        if first is not None:
            await _start_track(ss, first)
        if LEAVE_DELAY > 0:
            await asyncio.sleep(LEAVE_DELAY)
        # نغادر السكواد بعد بدء التشغيل، مع إبقاء اتصال الصوت مستقلا ليستمر البث.
        await _leave_squad(ss)
        # الجلسة تخص هذا الطلب فقط: ننتظر انتهاء الأغنية ثم نحرر الحساب مباشرة.
        if ss.play_task is not None:
            await ss.play_task
    except asyncio.CancelledError:
        if not ss.stopped_by_user:
            raise
    except MusicError as e:
        ss.error = _plain(e.lines[0]) if e.lines else "خطأ"
        await _safe_pm(uid, *e.lines)
        if ss.ready:
            await say(ss, *e.lines)
    except Exception as e:
        ss.error = f"{type(e).__name__}: {e}"
        HELLXlog("MUSIC", f"ERROR session: {type(e).__name__}: {e}")
        traceback.print_exc()
        await _safe_pm(uid, "[FF0000]❌ صارت مشكلة في بوت الموسيقى")
    finally:
        await _cleanup(ss)


async def _cleanup(ss):
    ss.stopped_by_user = True
    for t in list(ss.tasks):
        t.cancel()
    try:
        ss.track_id += 1
        await _halt_track(ss)
    except BaseException:
        pass
    if ss.vc is not None:
        try:
            await ss.vc.stop_voice()
        except BaseException:
            pass
    try:
        await _leave_squad(ss)
    except BaseException:
        pass
    if ss.chat_task is not None and not ss.chat_task.done():
        ss.chat_task.cancel()
    if ss.chat_w is not None:
        try:
            ss.chat_w.close()
        except Exception:
            pass
    if ss.tmp:
        shutil.rmtree(ss.tmp, ignore_errors=True)
    release(ss.ghost, ss.code)


async def play_info(ss, info):
    """/play على سكواد شغال: يبدل الاغنية الحالية"""
    await _start_track(ss, info)


def _warmup():
    try:
        import yt_dlp
    except Exception:
        pass


threading.Thread(target=_warmup, daemon=True).start()
