import struct as _struct
from vc_proto import HELLXcreate_proto, HELLXgenerate_packet, HELLXgenerate_packet_plain, HELLXenc_varint
_VOICE_BASE_HEX = (
    '0a8e01'
    '0811100b180122'
    '04534f4e59'
    '2a013930cc80868c02'
    '3a0b61726d65616269'
    '2d763761'
    '4200'
    '4a2438323934386166322d313737392d346438372d613864352d356237363962376365623934'
    '522a464644353846423446373646363438433241354532314542434641334141453831423443394237443937'
    '5a05766f696365'
    '62075851'
    '2d42453432'
    '6802'
    '720471636f6d'
    '100b'
)
_STEP1_FIXED128_HEX = (
    '69839458c071310bbc7e2eede4101c55f0e8c682102c5b100c79'
    '291ae9800ad21d16f7a4e484d4c09f5960f58d00a576128a7bad'
    '036fe886b369e6e2e07ad339be2d93f40eb37e640790972809ea'
    '078b24540912ca6dd3f54183ac721db4c50cd3703941'
    '9f467a430d9429eeee04ead8b83073e54e45a51e0d33b9b273fd2942'
)

import hashlib as _hashlib, os as _os
_LEGACY_DEVICE = "FFD58FB4F76F648C2A5E21EBCFA3AAE81B4C9B7D97"
_LEGACY_SESSION_UUID = "82948af2-1779-4d87-a8d5-5b769b7ceb94"
_LEGACY_CUSTOM_UUID = "f687ba460e-9b6b8bc39"
_LEGACY_CUSTOM_DEVICE = "F76F648CCFA3AAE897"
_UNIQUE_IDS = _os.environ.get("VOICE_UNIQUE_IDS", "1") != "0"
_legacy_uids = set()


def use_legacy_identity(uid):
    _legacy_uids.add(str(uid))


def _is_legacy(uid):
    return (not _UNIQUE_IDS) or str(uid) in _legacy_uids


def _hx(uid, salt, n):
    return _hashlib.sha256(f"{salt}:{uid}".encode()).hexdigest()[:n]


def device_id_for(uid):
    return _LEGACY_DEVICE if _is_legacy(uid) else _hx(uid, "dev", 42).upper()


def session_uuid_for(uid):
    if _is_legacy(uid):
        return _LEGACY_SESSION_UUID
    h = _hx(uid, "sid", 32)
    return f"{h[:8]}-{h[8:12]}-4{h[13:16]}-a{h[17:20]}-{h[20:32]}"

def custom_ids_for(uid):
    if _is_legacy(uid):
        return _LEGACY_CUSTOM_UUID, _LEGACY_CUSTOM_DEVICE
    h = _hx(uid, "cus", 40)
    return f"{h[:10]}-{h[10:19]}", h[19:37].upper()

def _base_hex_for(uid):
    if _is_legacy(uid):
        return _VOICE_BASE_HEX
    out = _VOICE_BASE_HEX.replace(_LEGACY_DEVICE.encode().hex(), device_id_for(uid).encode().hex())
    out = out.replace(_LEGACY_SESSION_UUID.encode().hex(), session_uuid_for(uid).encode().hex())
    return out

def _make_voice_packet(pkt_type: int, region_id: int, uid: str) -> bytes:
    RAW = bytearray(bytes.fromhex(_base_hex_for(uid)))
    RAW[4] = pkt_type
    return _struct.pack('>I', len(RAW)) + bytes(RAW)
def HELLXbuild_voice_step1(uid: str, region_id: int) -> bytes:
    base = bytearray(bytes.fromhex(_base_hex_for(uid)))
    base[4] = 0x00
    fixed128 = bytes.fromhex(_STEP1_FIXED128_HEX)
    payload = bytes(base) + b'\x12\x80\x01' + fixed128 + b'\x18\x01\x20\x06\x38\x01'
    return _struct.pack('>I', len(payload)) + payload
def HELLXbuild_voice_auth(uid: str, region_id: int, voice_port: int, region_prefix: str = "EUROPE") -> bytes:
    base = bytearray(bytes.fromhex(_base_hex_for(uid)))
    base[4] = 0x07
    device_id = device_id_for(uid)
    region_str = f"{region_prefix}_{region_id}"
    field2_str = (device_id + region_str).encode()
    uid_b = uid.encode()
    field2_len = len(field2_str)
    field2_len_varint = bytes([field2_len]) if field2_len < 128 else bytes([0x80 | (field2_len & 0x7F), field2_len >> 7])
    payload = (
        bytes(base) +
        b'\x12' + field2_len_varint + field2_str +
        bytes.fromhex('20052801' '30d008' '380040005001') +
        b'\x5a' + bytes([len(uid_b)]) + uid_b +
        bytes.fromhex('60007000800101')
    )
    return _struct.pack('>I', len(payload)) + payload
def HELLXbuild_voice_ping(uid: str, region_id: int, voice_port: int, session_id: int = 0x0b) -> bytes:
    base = bytearray(bytes.fromhex(_base_hex_for(uid)))
    base[4] = 0x09
    base_bytes = bytes(base[:-2])
    session_varint = HELLXenc_varint(session_id)
    payload = base_bytes + b'\x10' + session_varint
    return _struct.pack('>I', len(payload)) + payload
def HELLXbuild_voice_stat_report(uid: str, region_id: int, session_id: int, region_prefix: str = "EUROPE") -> bytes:
    base = bytearray(bytes.fromhex(_base_hex_for(uid)))
    base[4] = 0x38
    base_bytes = bytes(base[:-2])
    region_str = f"{region_prefix}_{region_id}".encode()
    session_varint = HELLXenc_varint(session_id)
    payload = (
        base_bytes +
        b'\x10' + session_varint +
        b'\x1a\x40' + device_id_for(uid).encode() +
        region_str
    )
    return _struct.pack('>I', len(payload)) + payload
def HELLXbuild_voice_broadcast_sub(uid: str, region_id: int, session_id: int, region_prefix: str = "EUROPE") -> bytes:
    base = bytearray(bytes.fromhex(_base_hex_for(uid)))
    base[4] = 0x37
    base_bytes = bytes(base[:-2])
    region_str = f"{region_prefix}_{region_id}".encode()
    session_varint = HELLXenc_varint(session_id)
    payload = (
        base_bytes +
        b'\x10' + session_varint +
        b'\x1a\x40' + device_id_for(uid).encode() +
        region_str +
        b'\x22\x03all'
    )
    return _struct.pack('>I', len(payload)) + payload
def HELLXbuild_voice_join(uid: str, region_id: int, counter: int, voice_secret: str, chat_key: str, region_prefix: str = "EUROPE") -> bytes:
    base = bytearray(bytes.fromhex(_base_hex_for(uid)))
    base[4] = 0x18
    device_id = device_id_for(uid)
    region_str = f"{region_prefix}_{region_id}"
    field2_str = (device_id + region_str).encode()
    uid_b = uid.encode()
    uid_last3 = uid.zfill(11)[-3:].encode()
    field2_len = len(field2_str)
    field2_len_varint = bytes([field2_len]) if field2_len < 128 else bytes([0x80 | (field2_len & 0x7F), field2_len >> 7])
    flag = b'\x01' if counter == 0 else b'\x00'
    payload = (
        bytes(base) +
        b'\x12' + field2_len_varint + field2_str +
        bytes.fromhex('20052801' '30d008' '380040005001') +
        b'\x5a' + bytes([len(uid_b)]) + uid_b +
        bytes.fromhex('60007000800101') +
        b'\x1a\x0b' + uid_last3 +
        bytes([0x20, counter & 0xFF, 0x28]) + flag
    )
    return _struct.pack('>I', len(payload)) + payload
def HELLXbuild_voice_auth_device(uid: str, region_id: int) -> bytes:
    payload = bytearray()
    payload.append(0x01)
    payload.append(0x0a)
    device_model = b"samsung"
    payload.append(len(device_model))
    payload.extend(device_model)
    payload.append(0x12)
    device_info = b"SM-S9210"
    payload.append(len(device_info))
    payload.extend(device_info)
    length = len(payload)
    return _struct.pack('>I', length) + bytes(payload)
import time as _time
_VOICE_CUSTOM_MAGIC = bytes.fromhex('feffffff04b50001')
def HELLXbuild_voice_custom(uid: str, region_id: int, uuid: str = None,
                              device_id: str = None,
                              mcu_ip: str = "0.0.0.0",
                              region_prefix: str = "EUROPE") -> bytes:
    _u, _d = custom_ids_for(uid)
    uuid = uuid or _u
    device_id = device_id or _d
    uid_str = uid.zfill(11)
    uid_last3 = uid_str[-3:].encode()
    region_str = f"{region_prefix}_{region_id}".encode()
    uuid_b = uuid.encode()
    device_b = device_id.encode()
    local_ip = b"0.0.0.0"
    mcu_ip_b = mcu_ip.encode()
    ts = int(_time.time()) & 0xFFFFFFFF
    pkt = bytearray()
    pkt.extend(_VOICE_CUSTOM_MAGIC)
    pkt.extend(b'\x00\x24')
    pkt.extend(uuid_b); pkt.append(0)
    pkt.extend(b'\x00\x2a')
    pkt.extend(device_b); pkt.append(0)
    pkt.extend(b'\x00\x1a')
    pkt.extend(region_str); pkt.append(0)
    pkt.extend(b'\x00\x0b')
    pkt.extend(uid_last3); pkt.extend(b'\x00\x00\x00\x00')
    pkt.extend(b'\x28\x2e\x30\x00')
    pkt.append(0x07)
    pkt.extend(local_ip); pkt.extend(b'\x00')
    pkt.append(0x0d)
    pkt.extend(mcu_ip_b); pkt.extend(b'\x00')
    pkt.extend(b'\x17\x76')
    pkt.extend(_struct.pack('>I', ts))
    pkt.extend(b'\x00\x00\x00\x00')
    return _struct.pack('>I', len(pkt)) + bytes(pkt)
def HELLXparse_voice_custom_response(data: bytes):
    if len(data) > 4 and data[4:8] == b'\xfe\xff\xff\x7f':
        data = data[4:]
    if not data.startswith(b'\xfe\xff\xff\x7f'):
        return None
    import re
    matches = re.findall(rb'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})', data)
    for m in matches:
        parts = m.split(b'.')
        if all(0 <= int(p) <= 255 for p in parts) and parts[0] not in (b'0', b'1'):
            return m.decode()
    return None

def HELLXbuild_voice_redirect(uid: str, region_id: int, region_prefix: str = "EUROPE", ext_region: str = "de") -> bytes:
    device_id = device_id_for(uid)
    region_str = f"{region_prefix}_{region_id}"
    field1 = (device_id + region_str).encode()
    base = bytes.fromhex(_base_hex_for(uid))
    inner = bytearray(base[3:3+142])
    inner[1] = 0x11
    ext_b = ext_region.encode()
    payload = bytearray()
    payload.append(0x0a)
    payload.append(len(field1))
    payload.extend(field1)
    payload.append(0x12)
    payload.append(0x8e); payload.append(0x01)
    payload.extend(inner)
    payload.append(0x18); payload.append(0x02)
    payload.append(0x22); payload.append(len(ext_b))
    payload.extend(ext_b)
    return _struct.pack('>I', len(payload)) + bytes(payload)

