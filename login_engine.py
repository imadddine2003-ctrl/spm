# ═══════════════════════════════════════════════════════════════
# login_engine.py — UPDATED LOGIN ENGINE (OB56 / 1.135.3)
# ═══════════════════════════════════════════════════════════════

import asyncio, random, uuid, time
import httpx
from google_play_scraper import app as play_scraper
from protobuf_decoder.protobuf_decoder import Parser
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

from Pb2 import MajoRLoGinrEs_pb2, PorTs_pb2
from Pb2 import MajoRLoGinrEq_pb2 as ML

# أحدث المفاتيح والروابط من config.py
AES_KEY = bytes([52, 62, 33, 63, 68, 77, 70, 42, 52, 85, 43, 58, 84, 36, 46, 52])
AES_IV  = bytes([116, 114, 117, 49, 42, 101, 78, 33, 116, 73, 67, 46, 98, 125, 106, 126])

LOGIN_URL  = "https://loginbp.ppmainecoonghj.com"
CLIENT_URL = "https://clientbp.ppmainecoonghj.com"
DEFAULT_OB  = "OB56"
DEFAULT_VER = "1.135.3"

FIELD_57  = "7428b253defc164018c604a1ebbfebdf"
FIELD_74  = "/data/app/com.dts.freefireth-IvlePL3CBy1rVOMJGfd-wA==/lib/arm64"
FIELD_77  = "2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-IvlePL3CBy1rVOMJGfd-wA==/base.apk"
FIELD_94  = "KqsHT60SZJ2vbUIUIKXlL1vAhOPCowY+c96F3FQ1xVV6FLAULrqvG8rcurMU2tygUYH9ae+rcUYyH9rNoJ/pdHo7KP0="
FIELD_102 = bytes.fromhex("42501612005d5e004a570f445e07160e4a6e0f020f5d0f7d5c0f7c0b535d6d0f0262")
FIELD_106 = "https://dl.ak.freefiremobile.com/live/ABHotUpdates/|https://core-ak.freefiremobile.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685"
FIELD_107 = "1.108e74e66cea27d2"
FIELD_108 = bytes.fromhex(
    "47475245010101007a020000cff8833a5bee5906e5491c638e6fa114a744e3e5e131eac82310a768847fb8358a817489c1945625a1344568c754ead36f88f25313b5749eecaaaa3a81f91d6bf2efab57aec61f459261933d46ac0835f156906845d2bf0a36bc2dcbfaecd52f398451f027a960103c56929296c279bb428a2fb877d51a453853da6dae08a5cf7177ff990b78adcf8e13e4ec37ba9d6573f3fcbb33f24c455cdf062fec3ff9c2f920dbec40bd27f1703dbf258c6a335cfcc6a1da0ea6d8f1398c3c30cb71664fda515b81ea574bd5e9d17e0f4893a1fcbc9ad0397476ae29c6181d6bdaaef5139dda6120f23ba15654edbbf9b656ad8892debe8e2ca14be60c59ef8e02af8521c3fc7b6ca72be69a0124992a6149ce372031053a0de911d0b69fdab5eb3111e7bca4214ec70c770dce025496730de0e0674e3a9574872596193b399aa4ac78a77ba91499bb9eddd50d5bb76b74ed9bb34ffddfad145caa8c627e09b1b9845c71a38bc4b8551d706a8bcb7906a1db46a8e28b93110e64aafe19c65fca22871b347a1bb1274ef34aa3dca5a13538039969970023565968470f021627f84062e8d6a86a527fd61e8bf0e5fe6a76a06bf338f4369ab0ebe1f1968d814ced7504ccc7fe6af86bb1eb3a2e243ededc38d72b41b414c398500d3132147b991c589cd1096b1d3d777c2cfae8076f044e1812cdfc645af4eeacaa57ebc8636ae5390c52b7206754ed5674b94cdf124878f56682cfc10b4c9c2695a74afb63a47b106ad76688cf936554d9dca3bcf20da3c5f52842dc7449c32c4323bb748753eb5839303c482e3b25471ab4f75c507354a478f1f0c6cab601d4e63653c5bc756dd5cd687d47b0825bda0b728faef36a9db60cd2e8e2dfe001a94fc5f7773117c13ca7d97ea3578ef3933ce6db8f5394665aebebd4ea34b7e009744519255da18e0e8c11cd3e54"
)

REGION_LANG = {
    "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
    "ME": "ar", "VN": "vi", "TW": "zh", "CIS": "ru", "TH": "th",
    "EU": "en", "US": "en", "SAC": "es", "LK": "en", "BR": "pt",
}


def get_headers(release_version=DEFAULT_OB, token=None):
    hdrs = {
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
        "X-GA-SV": str(int(time.time())),
        "X-GA": "v1 1",
        "ReleaseVersion": str(release_version),
    }
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    return hdrs


def _pb_varint(n):
    if n < 0:
        n = (1 << 64) + n
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            b |= 0x80
        out.append(b)
        if not n:
            break
    return bytes(out)


def _pb_tag(f, w):
    return _pb_varint((f << 3) | w)


def _pb_field(f, v):
    if isinstance(v, bool):
        v = int(v)
    if isinstance(v, int):
        return _pb_tag(f, 0) + _pb_varint(v)
    if isinstance(v, (str, bytes, bytearray)):
        d = v.encode("utf-8") if isinstance(v, str) else bytes(v)
        return _pb_tag(f, 2) + _pb_varint(len(d)) + d
    return b""


async def aes_encrypt(payload, key=AES_KEY, iv=AES_IV):
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return cipher.encrypt(pad(payload, AES.block_size))


def aes_decrypt(payload, key=AES_KEY, iv=AES_IV):
    try:
        cipher = AES.new(key, AES.MODE_CBC, iv)
        return unpad(cipher.decrypt(payload), AES.block_size)
    except Exception:
        return None


def get_proto_field(d, key, default=None):
    if not d or not isinstance(d, dict):
        return default
    if key in d:
        return d[key].get("data", default)
    if str(key) in d:
        return d[str(key)].get("data", default)
    return default


async def parse_results(parsed_results):
    result_dict = {}
    for result in parsed_results:
        field_data = {"wire_type": result.wire_type}
        if result.wire_type in ("varint", "string", "bytes"):
            field_data["data"] = result.data
        elif result.wire_type == "length_delimited":
            if hasattr(result.data, "results"):
                field_data["data"] = await parse_results(result.data.results)
            elif isinstance(result.data, list):
                field_data["data"] = await parse_results(result.data)
            else:
                field_data["data"] = str(result.data)
        result_dict[str(result.field)] = field_data
    return result_dict


async def get_playstore_version():
    loop = asyncio.get_event_loop()
    try:
        res = await loop.run_in_executor(
            None, lambda: play_scraper("com.dts.freefireth", lang="hi", country="id")
        )
        return res.get("version", DEFAULT_VER)
    except Exception:
        return DEFAULT_VER


async def version_config(client_http, region="ME"):
    app_version = await get_playstore_version()
    lang = REGION_LANG.get(region, "ar")
    api_url = (
        f"https://version.ggwhitehawk.com/live/ver.php?version={app_version}"
        f"&lang={lang}&device=android&channel=android&appstore=googleplay"
        f"&region={region}&whitelist_version=1.3.0&whitelist_sp_version=1.0.0"
    )
    try:
        res = await client_http.get(api_url)
        data = res.json()
        rv = data.get("latest_release_version") or DEFAULT_OB
        cv = data.get("remote_version") or DEFAULT_VER
        srv = data.get("server_url") or (LOGIN_URL + "/")
        return rv, cv, srv
    except Exception:
        return DEFAULT_OB, DEFAULT_VER, LOGIN_URL + "/"



def jwt_account_id(token):
    """يستخرج account_id من حمولة JWT (OB56 يرجع الـ UID الصحيح هنا، لا في account_uid)."""
    try:
        import base64, json as _json
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = _json.loads(base64.urlsafe_b64decode(payload))
        return int(data.get("account_id") or 0)
    except Exception:
        return 0

async def get_access_token(client_http, uid, password):
    url = "https://100067.connect.garena.com/oauth/guest/token/grant"
    hdrs = {
        "Host": "100067.connect.garena.com",
        "User-Agent": "GarenaMSDK/4.0.42(Redmi 2404ARN45A ;Android 13;en;IN;app 2.132.0 2019118721;)",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "Connection": "Keep-Alive",
    }
    data = {
        "uid": str(uid),
        "password": str(password),
        "response_type": "token",
        "client_type": "2",
        "client_secret": "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3",
        "client_id": "100067",
    }
    for _ in range(3):
        try:
            r = await client_http.post(url, headers=hdrs, data=data)
            if r.status_code == 200:
                rd = r.json()
                rd = rd.get("data", rd)
                return rd.get("open_id"), rd.get("access_token"), rd.get("platform", 4)
        except Exception:
            pass
        await asyncio.sleep(0.5)
    return None


async def build_majorlogin_payload(
    open_id, access_token, platform, client_version=DEFAULT_VER,
    region="ME", gld=False, device_id=None, client_ip=None
):
    try:
        proto = ML.MajorLogin()
        proto.event_time = time.strftime("%Y-%m-%d %H:%M:%S")
        proto.game_name = "free fire"
        proto.platform_id = 1
        proto.client_version = str(client_version or DEFAULT_VER)
        proto.system_software = "Android OS 9 / API-28 (PQ3A.190605.09022056/3793265)"
        proto.system_hardware = "Handheld"
        proto.telecom_operator = "Verizon"
        proto.network_type = "WIFI"
        proto.screen_width = 1280
        proto.screen_height = 720
        proto.screen_dpi = "240"
        proto.processor_details = "x86-64 SSE3 SSE4.1 SSE4.2 AVX | 2865 | 4"
        proto.memory = 7971
        proto.gpu_renderer = "Adreno (TM) 750"
        proto.gpu_version = "OpenGL ES 3.1 v1"
        proto.unique_device_id = device_id or f"Google|{uuid.uuid4()}"
        proto.client_ip = client_ip or f"{random.randint(103, 223)}.{random.randint(10, 250)}.{random.randint(10, 250)}.{random.randint(10, 250)}"
        proto.language = "en"
        proto.open_id = str(open_id)
        proto.open_id_type = "4"
        proto.device_type = "Handheld"
        proto.access_token = str(access_token)
        proto.platform_sdk_id = 1
        proto.network_operator_a = "Verizon"
        proto.network_type_a = "WIFI"
        proto.client_using_version = FIELD_57

        proto.external_storage_total = 51606
        proto.external_storage_available = 48000
        proto.internal_storage_total = 2519
        proto.internal_storage_available = 726
        proto.game_disk_storage_available = 24030
        proto.game_disk_storage_total = 28234
        proto.external_sdcard_avail_storage = 50282
        proto.external_sdcard_total_storage = 51606

        proto.login_by = 2
        proto.library_path = FIELD_74
        proto.reg_avatar = 1
        proto.library_token = FIELD_77
        proto.channel_type = 3
        proto.cpu_type = 2
        proto.cpu_architecture = "64"
        proto.client_version_code = "2019121489"
        proto.graphics_api = "OpenGLES2"
        proto.supported_astc_bitset = 4095
        proto.login_open_id_type = 4
        proto.loading_time = 7210
        proto.release_channel = "android"
        proto.extra_info = FIELD_94
        proto.android_engine_init_flag = 21111207
        proto.if_push = 1
        proto.origin_platform_type = "0" if gld else "4"
        proto.primary_platform_type = "4"

        base_payload = proto.SerializeToString()

        # الحقول غير المعرفة في MajorLoginReq.proto (مثل 25/26/73/85/96 وحقول ما بعد 100)
        extra = b""
        extra += _pb_field(25, "Xiaomi 2210132C")
        extra += _pb_field(26, str(region))
        extra += _pb_field(73, 2)
        extra += _pb_field(85, 3)
        if gld:
            extra += _pb_field(90, "Cairo")
            extra += _pb_field(91, "C")
            extra += _pb_field(103, 1)
        extra += _pb_field(96, '{"cur_rate":null,"support_etc2":false}')
        extra += _pb_field(102, FIELD_102)
        extra += _pb_field(104, 43321)
        extra += _pb_field(105, 1)
        extra += _pb_field(106, FIELD_106)
        extra += _pb_field(107, FIELD_107)
        extra += _pb_field(108, FIELD_108)

        return await aes_encrypt(base_payload + extra, AES_KEY, AES_IV)
    except Exception as e:
        print(f"[BUILD ERROR] {e}")
        return None


async def send_majorlogin(client_http, data, release_version, server_url):
    try:
        url = f"{server_url}MajorLogin" if server_url.endswith("/") else f"{server_url}/MajorLogin"
        response = await client_http.post(url, headers=get_headers(release_version), data=data)
        if response.status_code != 200 or len(response.content) < 40:
            return None

        res_proto = MajoRLoGinrEs_pb2.MajorLoginRes()
        try:
            res_proto.ParseFromString(response.content)
        except Exception:
            pass

        if not (res_proto.account_uid and res_proto.token):
            for offset in range(min(200, len(response.content))):
                try:
                    c = MajoRLoGinrEs_pb2.MajorLoginRes()
                    c.ParseFromString(response.content[offset:])
                    if c.account_uid and c.token:
                        res_proto = c
                        break
                except Exception:
                    pass

        parsed = Parser().parse(response.content.hex())
        dict_res = await parse_results(parsed)

        key_val = res_proto.key if len(res_proto.key) == 16 else AES_KEY
        iv_val  = res_proto.iv if len(res_proto.iv) == 16 else AES_IV
        res_proto.key = key_val
        res_proto.iv = iv_val
        if not res_proto.url:
            res_proto.url = CLIENT_URL + "/"
        return res_proto
    except Exception as e:
        print(f"[MAJORLOGIN ERROR] {e}")
        return None


async def send_getlogin(client_http, data, base_url, token, release_version, key=AES_KEY, iv=AES_IV):
    try:
        url = f"{base_url.rstrip('/')}/GetLoginData"
        response = await client_http.post(url, headers=get_headers(release_version, token), data=data)
        if response.status_code != 200:
            return None

        raw = response.content
        res_proto = PorTs_pb2.GetLoginData()
        parsed_ok = False

        # محاولة فك تشفير الاستجابة إن كانت مشفرة بمفتاح الجلسة
        for off in range(0, min(64, max(0, len(raw) - 16))):
            dec = aes_decrypt(raw[off:], key, iv)
            if dec:
                try:
                    res_proto.ParseFromString(dec)
                    if res_proto.Online_IP_Port or res_proto.AccountName:
                        raw = dec
                        parsed_ok = True
                        break
                except Exception:
                    pass

        if not parsed_ok:
            try:
                res_proto.ParseFromString(raw)
            except Exception:
                pass

        parsed = Parser().parse(raw.hex())
        dict_res = await parse_results(parsed)
        return res_proto, dict_res
    except Exception as e:
        print(f"[GETLOGIN ERROR] {e}")
        return None


async def do_login(uid, password, region_pref="ME"):
    async with httpx.AsyncClient(verify=False, timeout=15.0) as client_http:
        release_version, client_version, server_url = await version_config(client_http, region_pref)
        tg = await get_access_token(client_http, uid, password)
        if not tg:
            return None
        open_id, access_token, platform = tg

        device_id = f"Google|{uuid.uuid4()}"
        client_ip = f"{random.randint(103, 223)}.{random.randint(10, 250)}.{random.randint(10, 250)}.{random.randint(10, 250)}"

        payload_ml = await build_majorlogin_payload(
            open_id, access_token, platform, client_version,
            region=region_pref, gld=False, device_id=device_id, client_ip=client_ip
        )
        if not payload_ml:
            return None

        major_res = await send_majorlogin(client_http, payload_ml, release_version, server_url)
        if not major_res or not major_res.account_uid:
            return None

        payload_gld = await build_majorlogin_payload(
            open_id, access_token, platform, client_version,
            region=region_pref, gld=True, device_id=device_id, client_ip=client_ip
        )
        gl = await send_getlogin(
            client_http, payload_gld, major_res.url or CLIENT_URL,
            major_res.token, release_version, major_res.key, major_res.iv
        )
        if not gl:
            return None
        res_proto, dict_res = gl

        online_addr = res_proto.Online_IP_Port or get_proto_field(dict_res, 14, "0.0.0.0:0")
        online_ip, online_port = online_addr.split(":") if ":" in online_addr else ("0.0.0.0", "0")

        chat_addr = res_proto.AccountIP_Port or get_proto_field(dict_res, 32, online_addr)
        chat_ip, chat_port = chat_addr.split(":") if ":" in chat_addr else (online_ip, online_port)

        return {
            "bot_uid":      str(jwt_account_id(major_res.token) or major_res.account_uid),
            "token":        major_res.token,
            "region":       major_res.region or region_pref,
            "key":          major_res.key,
            "iv":           major_res.iv,
            "timestamp":    major_res.timestamp or int(time.time()),
            "online_ip":    online_ip,
            "online_port":  online_port,
            "chat_ip":      chat_ip,
            "chat_port":    chat_port,
            "account_name": res_proto.AccountName or "Unknown",
            "clan_id":      res_proto.Clan_ID or 0,
            "clan_data":    res_proto.Clan_Compiled_Data or "",
            "server_url":   major_res.url,
        }
