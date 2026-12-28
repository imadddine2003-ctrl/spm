import asyncio, random, uuid, time
import httpx
from protobuf_decoder.protobuf_decoder import Parser
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from Pb2 import MajoRLoGinrEs_pb2, PorTs_pb2
import game_config as gc
from game_config import AES_KEY, AES_IV

REGION_CITY = {"BD": "Dhaka", "IND": "Delhi", "PK": "Karachi", "ME": "Cairo"}


def _pb_varint(n):
    if n < 0: n = (1 << 64) + n
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n: b |= 0x80
        out.append(b)
        if not n: break
    return bytes(out)


def _pb_tag(f, w): return _pb_varint((f << 3) | w)


def _pb_field(f, v):
    if isinstance(v, bool): v = int(v)
    if isinstance(v, int): return _pb_tag(f, 0) + _pb_varint(v)
    if isinstance(v, str):
        d = v.encode('utf-8')
        return _pb_tag(f, 2) + _pb_varint(len(d)) + d
    if isinstance(v, (bytes, bytearray)):
        d = bytes(v)
        return _pb_tag(f, 2) + _pb_varint(len(d)) + d
    return b""


async def aes_encrypt(payload, key, iv):
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return cipher.encrypt(pad(payload, AES.block_size))


def get_proto_field(d, key, default=None):
    if not d or not isinstance(d, dict): return default
    if key in d: return d[key].get('data', default)
    if str(key) in d: return d[str(key)].get('data', default)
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


def parse_at_offsets(msg_cls, content, is_valid):

    for offset in range(min(150, len(content))):
        msg = msg_cls()
        try: msg.ParseFromString(content[offset:])
        except Exception: pass
        if is_valid(msg): return msg
    return None


def device_info():
    return {
        "unique_device_id": f"Google|{uuid.uuid4()}",
        "client_ip": ".".join(str(random.randint(a, b)) for a, b in ((103, 223), (10, 250), (10, 250), (10, 250))),
    }


async def get_access_token(client_http, uid, password):
    url = "https://100067.connect.garena.com/oauth/guest/token/grant"
    hdrs = {
        "Host": "100067.connect.garena.com",
        "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 12; SM-G998B Build/SP1A.210812.016)",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept-Encoding": "gzip, deflate, br", "Connection": "close"
    }
    data = {
        "uid": str(uid), "password": str(password), "response_type": "token",
        "client_type": "2",
        "client_secret": "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3",
        "client_id": "100067"
    }
    for _ in range(3):
        try:
            r = await client_http.post(url, headers=hdrs, data=data)
            if r.status_code == 200:
                rd = r.json()
                if rd.get("open_id") and rd.get("access_token"):
                    return rd["open_id"], rd["access_token"]
        except Exception:
            pass
        await asyncio.sleep(0.5)
    return None


async def inspect_token(client_http, access_token):

    url = f"https://100067.connect.garena.com/oauth/token/inspect?token={access_token}"
    hdrs = {"Connection": "close", "Host": "100067.connect.garena.com",
            "User-Agent": "GarenaMSDK/4.0.19P4(G011A ;Android 9;en;US;)"}
    try:
        r = await client_http.get(url, headers=hdrs)
        data = r.json()
        if r.status_code != 200 or "error" in data:
            return None
        return int(data.get("platform", 2))
    except Exception:
        return None


async def build_login_payload(open_id, access_token, platform, region, device, gld=False):

    f = {3: time.strftime('%Y-%m-%d %H:%M:%S'), 4: 'free fire', 5: int(platform), 7: gc.CLIENT_VERSION,
         8: 'Android OS 9 / API-28 (PQ3A.190605.09022056/3793265)', 9: 'Handheld', 10: 'Verizon', 11: 'WIFI',
         12: 1280, 13: 720, 14: '240', 15: 'x86-64 SSE3 SSE4.1 SSE4.2 AVX | 2865 | 4', 16: 7971,
         17: 'Adreno (TM) 750', 18: 'OpenGL ES 3.1 v1', 19: device["unique_device_id"], 20: device["client_ip"],
         21: 'en', 22: open_id, 23: '4', 24: 'Handheld', 25: 'Xiaomi 2210132C', 26: region, 29: access_token,
         30: 1, 41: 'Verizon', 42: 'WIFI', 57: gc.FIELD_57, 60: 51606, 61: 48000, 62: 2519, 63: 726,
         64: 24030, 65: 28234, 66: 50282, 67: 51606, 73: 2, 74: gc.FIELD_74, 76: 1, 77: gc.FIELD_77,
         78: 3, 79: 2, 81: '64', 83: gc.VERSION_CODE, 85: 3, 86: 'OpenGLES2', 87: 4095, 88: 4, 92: 7210,
         93: 'android', 94: gc.FIELD_94, 95: 21111207, 96: '{"cur_rate":null,"support_etc2":false}', 97: 1,
         99: '0' if gld else '4', 100: '4', 102: bytes.fromhex(gc.FIELD_102_HEX), 104: 43321, 105: 1,
         106: gc.FIELD_106, 107: gc.FIELD_107, 108: bytes.fromhex(gc.FIELD_108_HEX)}
    if gld:
        f[90] = REGION_CITY.get(str(region).upper(), "Cairo")
        f[91] = 'C'
        f[103] = 1
    payload = b"".join(_pb_field(k, v) for k, v in f.items())
    return await aes_encrypt(payload, AES_KEY, AES_IV)


async def send_majorlogin(client_http, data):
    try:
        response = await client_http.post(f"{gc.LOGIN_URL}/MajorLogin", headers=gc.login_headers(), data=data)
        if response.status_code != 200 or len(response.content) < 40:
            return None
        res_proto = parse_at_offsets(MajoRLoGinrEs_pb2.MajorLoginRes, response.content,
                                     lambda m: m.account_uid and m.token)
        if res_proto is None:
            return None
        parsed = Parser().parse(response.content.hex())
        dict_res = await parse_results(parsed)
        key_val = get_proto_field(dict_res, 22) or res_proto.key or AES_KEY
        iv_val = get_proto_field(dict_res, 23) or res_proto.iv or AES_IV
        if isinstance(key_val, str):
            try: key_val = bytes.fromhex(key_val)
            except Exception: pass
        if isinstance(iv_val, str):
            try: iv_val = bytes.fromhex(iv_val)
            except Exception: pass
        res_proto.key = key_val
        res_proto.iv = iv_val
        if not res_proto.url: res_proto.url = gc.CLIENT_URL
        return res_proto
    except Exception as e:
        print(f"[MAJORLOGIN ERROR] {e}")
        return None


async def send_ping(client_http):
    try:
        hdrs = gc.login_headers()
        hdrs["Authorization"] = "Bearer"
        await client_http.post(f"{gc.LOGIN_URL}/Ping", headers=hdrs, data=await aes_encrypt(b"", AES_KEY, AES_IV))
    except Exception:
        pass


async def send_getlogin(client_http, data, base_url, token):
    try:
        url = f"{base_url.rstrip('/')}/GetLoginData"
        req_headers = gc.login_headers()
        req_headers['Authorization'] = f"Bearer {token}"
        response = await client_http.post(url, headers=req_headers, data=data)
        if response.status_code != 200: return None
        res_proto = parse_at_offsets(PorTs_pb2.GetLoginData, response.content,
                                     lambda m: m.Online_IP_Port and ':' in m.Online_IP_Port)
        if res_proto is None:
            return None
        parsed = Parser().parse(response.content.hex())
        dict_res = await parse_results(parsed)
        return res_proto, dict_res, response.content
    except Exception as e:
        print(f"[GETLOGIN ERROR] {e}")
        return None


async def do_login(uid, password, region_pref="IND"):
    async with httpx.AsyncClient(verify=False, timeout=15.0) as client_http:
        print("[*] Getting Access Token...")
        tg = await get_access_token(client_http, uid, password)
        if not tg:
            print("[-] Invalid credentials"); return None
        open_id, access_token = tg
        device = device_info()

        print("[*] Building MajorLogin payload...")
        platform = 2
        payload = await build_login_payload(open_id, access_token, platform, region_pref, device)
        major_res = await send_majorlogin(client_http, payload)
        if not major_res:
            platform = await inspect_token(client_http, access_token) or 2
            payload = await build_login_payload(open_id, access_token, platform, region_pref, device)
            major_res = await send_majorlogin(client_http, payload)
        if not major_res or not major_res.account_uid:
            print("[-] MajorLogin rejected"); return None
        print(f"[+] Release: {gc.OB_VERSION} | Client: {gc.CLIENT_VERSION}")

        await send_ping(client_http)

        print("[*] Getting Login Data...")
        gl_payload = await build_login_payload(open_id, access_token, platform, region_pref, device, gld=True)
        gl = await send_getlogin(client_http, gl_payload, major_res.url, major_res.token)
        if not gl:
            print("[-] GetLoginData failed"); return None
        res_proto, dict_res, login_raw = gl

        online_addr = res_proto.Online_IP_Port or get_proto_field(dict_res, 14, "0.0.0.0:0")
        if ':' in online_addr:
            online_ip, online_port = online_addr.split(":")
        else:
            online_ip, online_port = "0.0.0.0", "0"

        chat_addr = res_proto.AccountIP_Port or get_proto_field(dict_res, 32, online_addr)
        if ':' in chat_addr:
            chat_ip, chat_port = chat_addr.split(":")
        else:
            chat_ip, chat_port = online_ip, online_port

        return {
            "bot_uid":      str(major_res.account_uid),
            "token":        major_res.token,
            "region":       major_res.region or region_pref,
            "key":          major_res.key or AES_KEY,
            "iv":           major_res.iv or AES_IV,
            "timestamp":    major_res.timestamp or int(time.time()),
            "online_ip":    online_ip,
            "online_port":  online_port,
            "chat_ip":      chat_ip,
            "chat_port":    chat_port,
            "account_name": res_proto.AccountName or "Unknown",
            "clan_id":      res_proto.Clan_ID or 0,
            "clan_data":    res_proto.Clan_Compiled_Data or "",
            "server_url":   major_res.url,
            "release_version": gc.OB_VERSION,
            "login_raw":    login_raw,
        }
