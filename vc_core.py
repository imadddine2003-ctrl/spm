import asyncio, shutil, sys, struct, time, subprocess, tempfile, os, glob
from vc_proto import HELLXdecode_proto
from vc_packets import *
from vc_packets import _VOICE_BASE_HEX, _LEGACY_DEVICE, _is_legacy

VC_DEBUG = os.environ.get("VC_DEBUG", "0") == "1"

def HELLXlog(tag, message):
    m = str(message)
    if VC_DEBUG or "ERROR" in m or "failed" in m.lower() or "FATAL" in m:
        print(f"[voice:{tag}] {m[:300]}")


def _yt_dlp_command():
    return [sys.executable, "-m", "yt_dlp"]


def _ffmpeg_executable():
    p = shutil.which("ffmpeg")
    if p:
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

OPUSENC_PATH = os.environ.get("OPUSENC_PATH", "")

MUSIC_BITRATE = int(os.environ.get("MUSIC_BITRATE", "32000"))

OPUS_APPLICATION = os.environ.get("OPUS_APPLICATION", "voip")

OPUS_COMPLEXITY = os.environ.get("OPUS_COMPLEXITY", "3")


def _run(cmd, **kw):
    nice = shutil.which("nice") if hasattr(os, "nice") else None
    if nice:
        cmd = [nice, "-n", "10", *cmd]
    return subprocess.run(cmd, **kw)


def _opus_to_code0(f):
    if (f[0] & 3) != 3 or len(f) < 3:
        return f
    b1 = f[1]
    if (b1 & 0x3F) != 1:
        return f
    pos, pad = 2, 0
    if b1 & 0x40:
        while pos < len(f):
            b = f[pos]
            pos += 1
            if b == 255:
                pad += 254
            else:
                pad += b
                break
    end = len(f) - pad
    if end <= pos:
        return f
    return bytes([f[0] & 0xFC]) + f[pos:end]


def _ogg_opus_frames(stream):
    buf = b''
    while True:
        chunk = stream.read(4096)
        if not chunk:
            break
        buf += chunk
        buf, frames = _parse_ogg_buf(buf)
        yield from frames
def _ogg_opus_frames_bytes(data: bytes):
    _, frames = _parse_ogg_buf(data, drain_all=True)
    yield from frames
def _parse_ogg_buf(buf: bytes, drain_all=False):

    frames = []
    while True:
        pos = buf.find(b'OggS')
        if pos == -1:
            buf = buf[-3:] if len(buf) >= 3 else buf
            break
        if len(buf) < pos + 27:
            break
        n_segs = buf[pos + 26]
        header_end = pos + 27 + n_segs
        if len(buf) < header_end:
            break
        seg_table = buf[pos + 27: header_end]
        page_size = sum(seg_table)
        if len(buf) < header_end + page_size:
            break
        page_data = buf[header_end: header_end + page_size]
        buf = buf[header_end + page_size:]
        if page_data[:8] in (b'OpusHead', b'OpusTags'):
            continue
        off = 0
        for s in seg_table:
            frame = page_data[off: off + s]
            off += s
            if len(frame) >= 4:
                frames.append(frame)
    return buf, frames


def _proxy():
    return ""


def cookies_file():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.environ.get("YTDLP_COOKIES", "").strip() or os.path.join(here, "cookies.txt")
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.strip() and not line.startswith("#") and line.count("\t") >= 5:
                    return path
    except OSError:
        pass
    return ""


def _ytdlp_extra_args(with_proxy=True):
    args = []
    custom = os.environ.get("YTDLP_JS_RUNTIME", "").strip()
    if custom:
        args += ["--js-runtimes", custom]
    else:
        for name, rt in (("deno", "deno"), ("node", "node"), ("bun", "bun"),
                         ("qjs", "quickjs"), ("quickjs", "quickjs")):
            p = shutil.which(name)
            if p:
                args += ["--js-runtimes", f"{rt}:{p}"]
                break
    if args:
        try:
            import yt_dlp_ejs
        except Exception:
            args += ["--remote-components", "ejs:github"]
    cookies = cookies_file()
    if cookies:
        args += ["--cookies", cookies]
    args += ["--socket-timeout", "15", "--retries", "2"]
    return args


def download_audio(url, tmp, alt_client=False):
    clients = {False: [], True: ["--extractor-args", "youtube:player_client=tv,web_safari"],
               2: ["--extractor-args", "youtube:player_client=mweb"]}
    client = clients.get(alt_client, [])
    for old in glob.glob(os.path.join(tmp, "raw.*")):
        try:
            os.remove(old)
        except OSError:
            pass
    r = _run([*_yt_dlp_command(), "-f", "bestaudio[abr<=70]/bestaudio[abr<=130]/bestaudio/best", "--no-playlist",
                        "--no-warnings", "--no-mtime", "-N", "4",
                        *_ytdlp_extra_args(), *client,
                        "-o", os.path.join(tmp, "raw.%(ext)s"), url],
                       capture_output=True, text=True, timeout=240)
    if r.returncode != 0:
        tail = " | ".join((r.stderr or r.stdout or "").strip().splitlines()[-3:])
        raise RuntimeError(f"yt-dlp exit {r.returncode}: {tail}"[:400])
    raws = glob.glob(os.path.join(tmp, "raw.*"))
    if not raws:
        raise RuntimeError("yt-dlp produced no output file")
    return raws[0]


def measure_gain_db(raw, max_seconds=None, target_mean=-20.0):
    try:
        ffmpeg = _ffmpeg_executable()
        tlim = ["-t", str(int(max_seconds))] if max_seconds else []
        r = _run([ffmpeg, "-hide_banner", "-nostats", "-i", raw, *tlim, "-af", "volumedetect",
                            "-vn", "-f", "null", "-"], capture_output=True, text=True, timeout=240)
        import re as _re
        m = _re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", r.stderr or "")
        if m:
            return max(-6.0, min(12.0, target_mean - float(m.group(1))))
    except Exception as e:
        HELLXlog("ENC", f"measure_gain failed: {e}")
    return 0.0


def encode_audio_file(raw, tmp, opus_bitrate=None, volume=1.0, max_seconds=None, gain_db=0.0, name="out.opus",
                      start=0.0):
    ffmpeg = _ffmpeg_executable()
    ogg = os.path.join(tmp, name)
    bitrate = int(opus_bitrate or MUSIC_BITRATE or 18000)
    vol = max(0.0, float(volume)) * (10 ** (gain_db / 20.0))
    af = (f"highpass=f=40,lowpass=f=7200,volume={vol:.4f},"
          f"alimiter=limit=0.93:attack=3:release=60:level=disabled")
    tlim = ["-t", f"{max_seconds:g}"] if max_seconds else []
    seek = ["-ss", f"{start:.3f}"] if start else []
    resample = ["-ar", "16000", "-ac", "1"]
    if OPUSENC_PATH and os.path.exists(OPUSENC_PATH):
        wav = os.path.join(tmp, name + ".wav")
        _run([ffmpeg, "-loglevel", "error", "-y", *seek, "-i", raw, *tlim, *resample,
                        "-af", af, wav], check=True, timeout=240)
        _run([OPUSENC_PATH, "--bitrate", str(bitrate // 1000), "--hard-cbr",
                        "--framesize", "20", "--quiet", wav, ogg], check=True, timeout=240)
    else:
        _run([ffmpeg, "-loglevel", "error", "-y", *seek, "-i", raw, "-vn", "-threads", "1", *tlim, *resample,
                        "-af", af, "-c:a", "libopus", "-b:a", f"{bitrate // 1000}k", "-vbr", "off",
                        "-application", OPUS_APPLICATION, "-compression_level", OPUS_COMPLEXITY,
                        "-frame_duration", "20", "-f", "ogg", ogg],
                       check=True, timeout=240)
    if not os.path.exists(ogg):
        return b""
    with open(ogg, "rb") as f:
        return f.read()


def ogg_to_frames(ogg_data):
    out = []
    for f in _ogg_opus_frames_bytes(ogg_data):
        if f[0] == 0x78:
            continue
        out.append(_opus_to_code0(f) if (f[0] & 3) == 3 else f)
    return out


def encode_url_to_opus(url, opus_bitrate=None, volume=1.0, max_seconds=None):
    tmp = tempfile.mkdtemp(prefix="vc_")
    try:
        raw = download_audio(url, tmp)
        return encode_audio_file(raw, tmp, opus_bitrate, volume, max_seconds)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class VoiceCore:
    async def _send_chat_message(self, message):
        HELLXlog("CHAT", message)

    def init_voice_state(self, uid, region_id, region_prefix="ME", ext_region="ME"):
        self.uid = uid
        self.voice_region_id = region_id
        self.region_prefix = region_prefix
        self.ext_region = ext_region
        self._sdk_verify_domain = "ff.rtc.grtc.garenanow.com"
        self.opus_bitrate = 18000
        self.voice_port = None
        self._voice_ip = None
        self._voice_port = None
        self._voice_writer = None
        self._voice_reader = None
        self._voice_ping_task = None
        self._voice_connect_task = None
        self._voice_f5 = 0
        self._voice_f3 = 0x13e6
        self._voice_ssrc_refresh = False
        self._udp_task = None
        self._frames = []
        self._udp_stop = None
        self._connect_started = None
        self._track_current_frame = 0
        self._stopped_frame = 0

    async def _voice_connect(self):
        if not self.voice_region_id:
            HELLXlog("VOICE", "ERROR: No region_id")
            return
        self._voice_f5 = 0
        self._voice_f3 = 0x13e6
        import re as _re
        import aiohttp as _aiohttp
        import struct as _st2

        async def _read_voice_frame(reader, timeout):
            header = await asyncio.wait_for(reader.readexactly(4), timeout)
            frame_length = _st2.unpack('>I', header)[0]
            if frame_length <= 0 or frame_length > 65536:
                raise ValueError(f"invalid voice frame length: {frame_length}")
            return await asyncio.wait_for(reader.readexactly(frame_length), timeout)

        sdk_token = None
        redirect_ip, redirect_port = None, None
        SDK_VERIFY_URL = f"https://{self._sdk_verify_domain}/sdk/sdk_verify"
        _SDK_VERIFY_PAYLOAD = bytes.fromhex(
            '0a8e010800100b180122074f6e65506c75732a013930cc80868c023a0961726d3634'
            '2d76386142004a2439313864346563382d383733332d343930622d626334362d643132'
            '666139396337383238522a464644353846423446373646363438433241354532314542'
            '4346413341414538314234433942374439375a05766f69636562064e45323231316802'
            '720471636f6d12800160ad4251d2f821e2701e5e1d8b607d2b34dcb0c512300ac3e5839'
            '6155780dc64686b20d05581c038ae28539fc3bc21ced330e31721e18e6c626972829f'
            '6878cb8ec7d95f2f7391bd25f9d7296f09f56f9bc5bccabaf10f09b58c39dc02c08995'
            'd6abe727d93bcea4123da86ad42f6500fa68e74ddc2ed2cb7af0aadd22d2ec93180120'
            '063800'
        )

        if os.environ.get("VOICE_PATCH_SDK", "1") == "1" and not _is_legacy(self.uid):
            _SDK_VERIFY_PAYLOAD = _SDK_VERIFY_PAYLOAD.replace(
                _LEGACY_DEVICE.encode(), device_id_for(self.uid).encode())
            _SDK_VERIFY_PAYLOAD = _SDK_VERIFY_PAYLOAD.replace(
                b"918d4ec8-8733-490b-bc46-d12fa99c7828", session_uuid_for(self.uid + "sdk").encode())

        def _parse_sdk_response(data):
            nonlocal sdk_token, redirect_ip, redirect_port
            if len(data) < 4:
                return
            _vproto = HELLXdecode_proto(data)
            _f5 = _vproto.get('5')
            _candidates = _f5 if isinstance(_f5, list) else ([_f5] if _f5 else [])
            for _r in _candidates:
                if isinstance(_r, bytes):
                    _r = HELLXdecode_proto(_r)
                if isinstance(_r, dict):
                    _rip = _r.get('1')
                    _rport = _r.get('2')
                    if isinstance(_rip, str) and '.' in _rip and _rport:
                        redirect_ip = _rip
                        redirect_port = int(_rport)
                        HELLXlog("VOICE", f"SDK verify redirect: {redirect_ip}:{redirect_port}")
                        break
            import re as _re2
            if not redirect_ip:
                m_ip = _re2.search(rb'([\d]{1,3}\.[\d]{1,3}\.[\d]{1,3}\.[\d]{1,3})', data)
                m_port = _re2.search(rb'\x10([\x80-\xff]?.)', data[data.find(b'\x0a\x0d') + 15:] if b'\x0a\x0d' in data else b'')
                if m_ip:
                    redirect_ip = m_ip.group(1).decode()
                    HELLXlog("VOICE", f"SDK verify redirect (regex): {redirect_ip}")
                if not redirect_port and m_port:
                    _pb = m_port.group(1)
                    if len(_pb) == 1:
                        redirect_port = _pb[0]
                    elif len(_pb) == 2 and _pb[0] & 0x80:
                        redirect_port = (_pb[0] & 0x7f) | (_pb[1] << 7)
            m_opus = _re2.search(rb'OPUS_BITRATE[\x00-\x20]{0,8}(\d{4,6})', data)
            if m_opus:
                _brate = int(m_opus.group(1).decode())
                if 8000 <= _brate <= 64000:
                    self.opus_bitrate = _brate
                    HELLXlog("VOICE", f"OPUS_BITRATE from server: {_brate}")
            _pos = 0
            while _pos < len(data) - 2:
                if data[_pos] == 0x12:
                    _p2 = _pos + 1; _vlen = 0; _shift = 0
                    while _p2 < len(data):
                        _b = data[_p2]; _vlen |= (_b & 0x7F) << _shift; _p2 += 1; _shift += 7
                        if not (_b & 0x80): break
                    if _vlen == 128 and _p2 + 128 <= len(data):
                        sdk_token = data[_p2:_p2 + 128]
                        break
                _pos += 1
            HELLXlog("VOICE", f"SDK token: {sdk_token.hex()[:32] if sdk_token else 'None'}")

        try:
            _ssl_ctx = __import__('ssl').create_default_context()
            _ssl_ctx.check_hostname = False
            _ssl_ctx.verify_mode = __import__('ssl').CERT_NONE
            async with _aiohttp.ClientSession() as _sess:
                async with _sess.post(
                    SDK_VERIFY_URL,
                    data=_SDK_VERIFY_PAYLOAD,
                    headers={
                        "Host": self._sdk_verify_domain,
                        "Accept": "*/*",
                        "Accept-Encoding": "identity",
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Content-Length": str(len(_SDK_VERIFY_PAYLOAD)),
                    },
                    ssl=_ssl_ctx,
                    timeout=_aiohttp.ClientTimeout(total=8)
                ) as _resp:
                    _rbody = await _resp.read()
                    HELLXlog("VOICE", f"SDK verify HTTPS: status={_resp.status} len={len(_rbody)}")
                    if _resp.status == 200 and len(_rbody) > 4:
                        _parse_sdk_response(_rbody)
        except Exception as e:
            HELLXlog("VOICE", f"SDK verify HTTPS failed: {e}, trying TCP fallback...")

        if not redirect_ip:
            try:
                import socket as _sock
                import struct as _st3
                _infos = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: _sock.getaddrinfo(self._sdk_verify_domain, 8012, _sock.AF_INET)
                )
                _tcp_ips = list(dict.fromkeys(info[4][0] for info in _infos))
                HELLXlog("VOICE", f"SDK verify TCP fallback: DNS={_tcp_ips}")
                _tcp_pkt = _st3.pack('>I', len(_SDK_VERIFY_PAYLOAD)) + _SDK_VERIFY_PAYLOAD
                for _tip in _tcp_ips:
                    try:
                        _tr, _tw = await asyncio.wait_for(
                            asyncio.open_connection(_tip, 8012), timeout=5.0)
                        _tw.write(_tcp_pkt)
                        await _tw.drain()
                        _tbody = b""
                        try:
                            _chunk = await asyncio.wait_for(_tr.read(65536), timeout=8.0)
                            if _chunk:
                                _tbody = _chunk
                                while True:
                                    try:
                                        _more = await asyncio.wait_for(_tr.read(65536), timeout=2.0)
                                        if not _more: break
                                        _tbody += _more
                                    except asyncio.TimeoutError:
                                        break
                        except asyncio.TimeoutError:
                            pass
                        try:
                            _tw.close()
                        except Exception:
                            pass
                        if _tbody:
                            HELLXlog("VOICE", f"SDK verify TCP: {_tip}:8012 RX {len(_tbody)}B")
                            _parse_sdk_response(_tbody[4:] if len(_tbody) > 4 else _tbody)
                            if redirect_ip:
                                break
                    except Exception as _te:
                        HELLXlog("VOICE", f"SDK verify TCP {_tip} failed: {_te}")
            except Exception as e:
                HELLXlog("VOICE", f"SDK verify TCP fallback failed: {e}")

        if not redirect_ip or not redirect_port:
            HELLXlog("VOICE", "ERROR: No redirect from SDK verify")
            return
        HELLXlog("VOICE", f"Step2: {redirect_ip}:{redirect_port}")
        try:
            r2, w2 = await asyncio.wait_for(
                asyncio.open_connection(redirect_ip, redirect_port), timeout=5.0)
        except Exception as e:
            HELLXlog("VOICE", f"Step2 failed: {e}")
            return
        redir_pkt = HELLXbuild_voice_redirect(self.uid, self.voice_region_id, self.region_prefix, self.ext_region)
        HELLXlog("VOICE", f"Step2 TCP CONNECT: {redirect_ip}:{redirect_port}")
        HELLXlog("VOICE", f"Step2 REQUEST ({len(redir_pkt)}B): {redir_pkt.hex()}")
        w2.write(redir_pkt)
        await w2.drain()
        HELLXlog("VOICE", "Step2: TX sent")
        voice_ip, voice_port = None, None
        try:
            header2 = await asyncio.wait_for(r2.readexactly(4), timeout=5.0)
            response_length = struct.unpack('>I', header2)[0]
            if response_length <= 0 or response_length > 65536:
                raise ValueError(f"invalid Step2 response length: {response_length}")
            resp2 = header2 + await asyncio.wait_for(
                r2.readexactly(response_length), timeout=5.0
            )
            if resp2:
                HELLXlog("VOICE", f"Step2 RESPONSE ({len(resp2)}B): {resp2.hex()}")
                data = resp2[4:]
                proto = HELLXdecode_proto(data)
                ip_val = proto.get('1')
                port_val = proto.get('2')
                if isinstance(ip_val, str) and '.' in ip_val:
                    voice_ip = ip_val
                if isinstance(port_val, int):
                    voice_port = port_val
                HELLXlog("VOICE", f"UDP VOICE TARGET: {voice_ip}:{voice_port} (audio UDP port={voice_port + 2 if voice_port else None})")
        except asyncio.TimeoutError:
            HELLXlog("VOICE", "Step2: timeout")
        w2.close()
        if not voice_ip or not voice_port:
            HELLXlog("VOICE", "ERROR: No voice IP from redirect")
            return
        HELLXlog("VOICE", f"Step3: {voice_ip}:{voice_port}")
        try:
            r3, w3 = await asyncio.wait_for(
                asyncio.open_connection(voice_ip, voice_port), timeout=5.0)
        except Exception as e:
            HELLXlog("VOICE", f"Step3 failed: {e}")
            return
        self._voice_writer = w3
        self._voice_reader = r3
        auth3 = HELLXbuild_voice_auth(self.uid, self.voice_region_id, voice_port, self.region_prefix)
        w3.write(auth3[:4])
        await w3.drain()
        w3.write(auth3[4:])
        await w3.drain()
        HELLXlog("VOICE", "Step3: TX auth type=7")
        try:
            resp3 = await _read_voice_frame(r3, 3.0)
            if resp3:
                _p = HELLXdecode_proto(resp3)
                HELLXlog("VOICE", f"Step3 resp: {_p}")
                self._voice_f3 = int(_p.get('3', 0x13e6))
                f5_value = _p.get('5', _p.get('13', 0))
                if isinstance(f5_value, dict):
                    f5_value = f5_value.get('1', 0)
                if isinstance(f5_value, list):
                    f5_value = f5_value[0] if f5_value else 0
                self._voice_f5 = int(f5_value) & 0xFFFFFFFF
                HELLXlog("VOICE", f"f5=0x{self._voice_f5:08x} f3=0x{self._voice_f3:04x}")
        except (asyncio.TimeoutError, TypeError, ValueError):
            pass
        if self._voice_f5 == 0:
            HELLXlog("VOICE", "f5=0 detected, wrong MCU session. Sending warning to chat...")
            asyncio.create_task(self._send_chat_message(
                "[F52727]Wrong IPs detected, please wait, i will handle!\n"
                "[A627F5]If voice still not coming, please contact:\n"
                "[27EBF5]Make bot leave and create a new team -> invite it.\n"
                "[F227F5]Leave command => !leave or /help"
            ))
            try:
                w3.close()
                await w3.wait_closed()
            except Exception:
                pass
            self._voice_writer = None
            self._voice_reader = None
            await asyncio.sleep(3)
            self._voice_connect_task = asyncio.create_task(self._voice_connect())
            return
        custom = HELLXbuild_voice_custom(self.uid, self.voice_region_id, mcu_ip=voice_ip, region_prefix=self.region_prefix)
        w3.write(custom[:4])
        await w3.drain()
        w3.write(custom[4:])
        await w3.drain()
        HELLXlog("VOICE", "Step3: TX custom binary")
        try:
            resp4 = await _read_voice_frame(r3, 3.0)
            if resp4:
                HELLXlog("VOICE", f"Custom resp: {resp4.hex()[:80]}")
                raw = resp4[4:] if resp4[:4] != b'\xfe\xff\xff\x7f' else resp4
                idx = raw.find(b'\xfe\xff\xff\x7f')
                if idx != -1:
                    ts_idx = raw.find(b'\x17\x76', idx)
                    if ts_idx != -1 and ts_idx + 6 <= len(raw):
                        self.voice_session_ts = raw[ts_idx+2:ts_idx+6]
                        HELLXlog("VOICE", f"session_ts: {self.voice_session_ts.hex()}")
        except asyncio.TimeoutError:
            pass
        if self._voice_ping_task:
            self._voice_ping_task.cancel()
        self._voice_ping_task = asyncio.create_task(
            self._voice_ping_loop(w3, r3)
        )
        self._voice_ip = voice_ip
        self._voice_port = voice_port
        if not self.voice_port:
            self.voice_port = voice_port
        async def _voice_tcp_reader():
            try:
                while True:
                    try:
                        data = await _read_voice_frame(r3, 30.0)
                    except (asyncio.IncompleteReadError, ConnectionError):
                        HELLXlog("VOICE", "TCP: Server closed connection!")
                        if self._udp_task and not self._udp_task.done():
                            self._udp_task.cancel()
                        break
                    HELLXlog("VOICE", f"TCP RX: {len(data)}B hex={data.hex()}")
                    try:
                        p = HELLXdecode_proto(data)
                        inner = p.get('1', {})
                        pkt_type = inner.get('1', 0) if isinstance(inner, dict) else 0
                        field2 = p.get('2', 0)
                        if pkt_type == 0x0b and field2:
                            HELLXlog("VOICE", f"TCP: 0x0b received, re-sending auth type=7")
                            self._voice_ssrc_refresh = True
                            async def _do_reauth():
                                auth3 = HELLXbuild_voice_auth(self.uid, self.voice_region_id, voice_port, self.region_prefix)
                                w3.write(auth3[:4]); await w3.drain()
                                w3.write(auth3[4:]); await w3.drain()
                                custom = HELLXbuild_voice_custom(self.uid, self.voice_region_id, mcu_ip=voice_ip, region_prefix=self.region_prefix)
                                w3.write(custom[:4]); await w3.drain()
                                w3.write(custom[4:]); await w3.drain()
                                HELLXlog("VOICE", "TCP: Re-auth sent")
                            asyncio.create_task(_do_reauth())
                    except Exception:
                        pass
            except Exception as e:
                HELLXlog("VOICE", f"TCP reader error: {e}")
        asyncio.create_task(_voice_tcp_reader())
        HELLXlog("VOICE", f"Step3: Done. Streaming to {voice_ip}:{voice_port+2}")
    async def _voice_ping_loop(self, writer, reader):
        try:
            counter = 0
            while writer and not writer.transport.is_closing():
                await asyncio.sleep(5)
                try:
                    session_id = getattr(self, '_voice_f3', 0x0b)
                    ping_pkt = HELLXbuild_voice_ping(self.uid, self.voice_region_id, self.voice_port, session_id)
                    writer.write(ping_pkt)
                    await writer.drain()
                    counter += 1
                except Exception as e:
                    HELLXlog("VOICE", f"TCP ping error: {e}")
                    break
        except asyncio.CancelledError:
            pass
    async def _voice_udp_loop(self, ip: str, port: int, encode_task=None, ogg_data: bytes = None, start_frame: int = 0):
        import socket as _sock
        import struct as _st
        import threading as _th
        import random as _random
        try:
            sys.setswitchinterval(0.001)
        except Exception:
            pass
        udp_port = port + 2
        if ogg_data is None and encode_task is not None:
            ogg_data = await encode_task
        if not ogg_data:
            HELLXlog("VOICE", "UDP: No audio data")
            return
        self._frames = ogg_to_frames(ogg_data)
        HELLXlog("VOICE", f"UDP: Streaming {len(self._frames)} frames from {start_frame} to {ip}:{udp_port}")
        stop = _th.Event()
        self._udp_stop = stop
        magic = b'\x41\x6f'
        FRAME_SAMPLES = 0x3c0
        FRAME_DURATION = 0.020
        f3_val = getattr(self, '_voice_f3', 0x13e6)
        FIXED_2 = b'\x00\x00' + f3_val.to_bytes(2, 'big')
        mic_open = b'\x71\x5c\x35\x07\x00\x00\x00\x00\x80\x02\x00\x00\x00\x00' + f3_val.to_bytes(2, 'big')
        seq = _random.randint(0, 0xFFFF)
        ts = _random.randint(0, 0xFFFFFFFF)
        loop = asyncio.get_running_loop()

        stats = {"late": 0, "resync": 0, "max": 0.0, "sent": 0}
        self._udp_stats = stats

        def worker():
            udp = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
            udp.setblocking(False)
            rx = 0
            try:
                udp.sendto(mic_open, (ip, udp_port))
            except OSError as e:
                HELLXlog("VOICE", f"UDP: Failed to open voice stream: {e}")
            nonlocal seq, ts
            try:
                while not stop.is_set():
                    i = start_frame
                    next_send = time.perf_counter()
                    while not stop.is_set():
                        frames = self._frames
                        if i >= len(frames):
                            if getattr(self, "_more_coming", False):
                                time.sleep(0.02)
                                next_send = time.perf_counter()
                                continue
                            break
                        f5_val = getattr(self, '_voice_f5', 0)
                        header = _st.pack('>2sHI4s4s', magic, seq & 0xFFFF, ts & 0xFFFFFFFF,
                                          f5_val.to_bytes(4, 'big'), FIXED_2)
                        try:
                            udp.sendto(header + frames[i], (ip, udp_port))
                        except Exception:
                            pass
                        try:
                            while True:
                                pkt, addr = udp.recvfrom(4096)
                                rx += 1
                                if rx <= 3:
                                    HELLXlog("VOICE", f"UDP RX #{rx} {len(pkt)}B from {addr}")
                        except (BlockingIOError, OSError):
                            pass
                        self._track_current_frame = i
                        stats["sent"] += 1
                        i += 1
                        seq = (seq + 1) & 0xFFFF
                        ts = (ts + FRAME_SAMPLES) & 0xFFFFFFFF
                        next_send += FRAME_DURATION
                        now = time.perf_counter()
                        lag = now - next_send
                        if lag > 0.01:
                            stats["late"] += 1
                            stats["max"] = max(stats["max"], lag)
                        if lag > 0.06:
                            stats["resync"] += 1
                            next_send = now
                        while True:
                            rem = next_send - time.perf_counter()
                            if rem <= 0 or stop.is_set():
                                break
                            time.sleep(rem - 0.0005 if rem > 0.001 else 0.0002)
                    if not getattr(self, "_loop_track", False):
                        break
                    start_frame_local = 0
                    HELLXlog("VOICE", "UDP: Track finished, restarting...")
                    i = start_frame_local
            finally:
                self._stopped_frame = getattr(self, "_track_current_frame", 0)
                udp.close()
                print(f"[voice:STATS] sent={stats['sent']} late(>10ms)={stats['late']} "
                      f"resync(>60ms)={stats['resync']} max_lag={stats['max'] * 1000:.0f}ms")
                HELLXlog("VOICE", "UDP: Stopped/finished")

        try:
            await loop.run_in_executor(None, worker)
        except asyncio.CancelledError:
            stop.set()
            raise

    def expect_more(self):
        self._more_coming = True

    def current_frame(self):
        return int(getattr(self, "_track_current_frame", 0))

    def frame_count(self):
        return len(getattr(self, "_frames", None) or [])

    def splice_frames(self, offset, ogg_data, final=True):
        frames = ogg_to_frames(ogg_data) if ogg_data else []
        cur = getattr(self, "_frames", None) or []
        self._frames = cur[:max(0, min(offset, len(cur)))] + frames
        self._more_coming = not final
        return len(frames)

    def give_up_more(self):
        self._more_coming = False

    async def stop_voice(self):
        ev = getattr(self, "_udp_stop", None)
        if ev is not None:
            ev.set()
        for name in ("_udp_task", "_voice_ping_task", "_voice_connect_task", "_connect_started"):
            t = getattr(self, name, None)
            if t and not t.done():
                t.cancel()
        w = getattr(self, "_voice_writer", None)
        if w is not None:
            try:
                w.close()
            except Exception:
                pass
        self._voice_writer = self._voice_reader = None
        self._voice_ip = self._voice_port = None