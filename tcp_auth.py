#═══════B═══════A══════R═══════I═══════O═════════════════M═════9═════A═══════W══════E═══════D═══════

import asyncio
import random
import time

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from game_config import KEEPALIVE_PACKET, TCP_KEEPALIVE_SEC


def _enc_token(token, key, iv):
    K = bytes.fromhex(key) if isinstance(key, str) else key
    V = bytes.fromhex(iv) if isinstance(iv, str) else iv
    return AES.new(K, AES.MODE_CBC, V).encrypt(pad(token.encode("utf-8"), AES.block_size))


def _prefix():
    return random.randint(101, 149).to_bytes(1, "big") + b"\x15"


def build_chat_auth(account_uid, token, timestamp, key, iv):

    enc = _enc_token(token, key, iv)
    return (_prefix() + int(account_uid).to_bytes(8, "big") + int(timestamp).to_bytes(4, "big")
            + len(enc).to_bytes(4, "big") + enc)


def build_online_auth(account_uid, token, timestamp, key, iv):
    """حزمة دخول الاونلاين (bytes)"""
    enc = _enc_token(token, key, iv)
    return (_prefix() + int(account_uid).to_bytes(8, "big") + int(timestamp).to_bytes(4, "big")
            + bytes(4) + int(time.time()).to_bytes(4, "big") + len(enc).to_bytes(4, "big") + enc)


async def keep_alive(writer):
    try:
        while not writer.is_closing():
            await asyncio.sleep(TCP_KEEPALIVE_SEC)
            writer.write(KEEPALIVE_PACKET)
            await writer.drain()
    except Exception:
        pass
