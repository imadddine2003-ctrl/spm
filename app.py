

import asyncio
import os
import threading
import time

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

import music_accounts
import music_player as mp
from music_utils import ascii_digits

HOST = os.environ.get("MUSIC_API_HOST", "0.0.0.0")
PORT = int(os.environ.get("MUSIC_API_PORT") or os.environ.get("PORT") or 8090)
REGION_PREF = os.environ.get("REGION", "BD")

MAX_QUERY = 200          # حد طول الاسم او الرابط
CALL_TIMEOUT = 90        # ثواني ننتظرو الـ asyncio قبل ما نرجعو خطأ

_RESERVE_ERR = {
    "same_code": (409, "في سكواد بهذا الكود شغال اصلا"),
    "no_ghosts": (503, "ما فيه حسابات موسيقى مضبوطة (music_accounts.json فارغ)"),
    "none_ready": (503, "حسابات الموسيقى مو متصلة حاليا، عاود بعد شوي"),
    "all_busy": (503, "كل حسابات الموسيقى مشغولين، عاود بعد شوي"),
}

app = Flask(__name__)

# ── حلقة asyncio واحدة في خيط لحالها، و Flask يبعثلها الطلبات ──
LOOP = asyncio.new_event_loop()


def _loop_thread():
    asyncio.set_event_loop(LOOP)
    LOOP.run_forever()


def _call(coro, timeout=CALL_TIMEOUT):
    return asyncio.run_coroutine_threadsafe(coro, LOOP).result(timeout)


async def _boot():
    mp._grow_default_executor()
    music_accounts.start_all(REGION_PREF)


@app.errorhandler(Exception)
def _on_error(e):
    if isinstance(e, HTTPException):
        return jsonify(ok=False, error=e.description), e.code
    print(f"[music-api] ERROR {type(e).__name__}: {e}")
    return jsonify(ok=False, error="خطأ داخلي في خدمة الموسيقى"), 500


# ── مساعدات ──
def _code_of(v):
    c = ascii_digits(str(v if v is not None else "")).strip()
    return c if c.isdigit() and len(c) <= 20 else None


# ── /play ──
async def _do_play(code, query):
    info = await mp.yt_info(query)
    if not info:
        return 404, {"ok": False, "error": "ما لقيت الاغنية، جرب اسم آخر", "query": query}

    # كل طلب /play يحصل على حساب وجلسة منفصلين، حتى عند تكرار team_code.
    uid = f"api:{code}:{time.time_ns()}"
    ghost, why = mp.reserve(code, uid)
    if ghost is None:
        st, msg = _RESERVE_ERR.get(why, (503, "ما قدرت احجز حساب موسيقى"))
        return st, {"ok": False, "error": msg, "reason": why}

    asyncio.ensure_future(mp.run_session(ghost, uid, code, first=info))
    return 202, {"ok": True, "status": "joining", "code": code,
                 "title": info["title"], "url": info["url"]}


@app.get("/play")
def play():
    code = _code_of(request.args.get("team_code"))
    query = str(request.args.get("query") or "").strip()[:MAX_QUERY]
    lyrics_requested = str(request.args.get("lyrics", "off")).strip().lower() in {
        "on", "1", "true", "yes"
    }
    if not code:
        return jsonify(ok=False, error="code لازم يكون رقم السكواد"), 400
    if not query:
        return jsonify(ok=False, error="query لازم (اسم الاغنية او رابط)"), 400
    status, payload = _call(_do_play(code, query))
    payload["lyrics_requested"] = lyrics_requested
    if lyrics_requested:
        payload["lyrics_note"] = (
            "تم استلام lyrics=on، لكن جلب وعرض كلمات الأغنية غير مدعوم "
            "في إصدار music_player الحالي."
        )
    return jsonify(payload), status


# ── /stop ──
async def _do_stop(code):
    targets = [ss for ss in list(mp.sessions.values()) if code is None or str(ss.code) == str(code)]
    if not targets:
        msg = "ما فيه سكواد شغال بهذا الكود" if code else "ما فيه اي سكواد شغال"
        return 404, {"ok": False, "error": msg, "code": code}
    await asyncio.gather(*(mp.stop_session(ss) for ss in targets), return_exceptions=True)
    return 200, {"ok": True, "stopped": [ss.code for ss in targets]}


@app.get("/stop")
def stop():
    raw = request.args.get("team_code")
    code = _code_of(raw)
    if not code:
        return jsonify(ok=False, error="team_code لازم يكون رقم كود السكواد"), 400
    status, payload = _call(_do_stop(code))
    return jsonify(payload), status


# ── /status و /healthz ──
@app.get("/status")
def status():
    code = _code_of(request.args.get("team_code"))
    if not code:
        return jsonify(ok=False, error="team_code لازم يكون رقم كود السكواد"), 400
    found = [ss for ss in mp.sessions.values() if str(ss.code) == str(code)]
    if not found:
        return jsonify(ok=False, error="ما فيه جلسات بهذا الكود", code=code), 404
    return jsonify(ok=True, code=code, count=len(found), sessions=[
        {"account": ss.ghost.label, "ready": ss.ready, "state": ss.state,
         "title": ss.title if ss.info else None, "volume": ss.volume, "error": ss.error}
        for ss in found
    ])


@app.get("/healthz")
def healthz():
    return jsonify(ok=True, accounts_total=music_accounts.configured_count(),
                   accounts_ready=len(music_accounts.ready_accounts()),
                   sessions=len(mp.sessions))


# ── تشغيل ──
def main():
    print("⚠️  API key معطّل — endpoints متاحة بدون مصادقة")
    threading.Thread(target=_loop_thread, daemon=True).start()
    _call(_boot())
    print(f"🎵 BARIO MUSIC API على {HOST}:{PORT}")
    app.run(host=HOST, port=PORT, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
