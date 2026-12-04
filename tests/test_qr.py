"""QR sign-in: the encoder and the Telegram flow (with a fake Telethon client)."""
import asyncio
import base64
import os
from datetime import datetime, timedelta, timezone

import pytest

from sift import qr, telegram
from sift.telegram import Telegram


def test_qr_structure():
    m = qr.encode("tg://login?token=" + "A" * 43)
    n = len(m)
    assert n in (33, 37) and all(len(r) == n for r in m)  # version 4/5 for a login link
    for x, y in ((0, 0), (n - 7, 0), (0, n - 7)):  # finder patterns
        assert all(m[y][x + i] for i in range(7)) and all(m[y + 6][x + i] for i in range(7))
        assert not m[y + 1][x + 1] and m[y + 3][x + 3]
    assert m[n - 8][8]  # the always-dark module
    with pytest.raises(ValueError):
        qr.encode("x" * 3000)


def test_qr_decodes():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    det = cv2.QRCodeDetector()
    # fixed inputs: OpenCV's detector misses a few valid codes (~0.3%); validity of every code
    # is checked strictly by test_qr_reads_back below
    for text in ["tg://login?token=AQIDBAUGBwgJCgsMDQ4PEBESExQVFhcYGRobHB0eHyA",
                 "hello", "x" * 150, "ünïcødé ✓"]:
        a = np.array(qr.encode(text), dtype=np.uint8)
        img = np.pad((1 - a) * 255, 4, constant_values=255).astype(np.uint8)
        img = cv2.resize(img, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
        assert det.detectAndDecode(img)[0] == text


def test_qr_svg_is_inert():
    s = qr.svg('"><script>alert(1)</script>')
    assert s.startswith("<svg") and "<script" not in s and "alert" not in s


class PasswordNeeded(Exception):
    pass


class FakeQR:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.n = 0
        self._set()

    def _set(self):
        self.n += 1
        self.url = f"tg://login?token=T{self.n}"
        self.expires = datetime.now(timezone.utc) + timedelta(seconds=30)

    async def wait(self, timeout=None):
        await asyncio.sleep(0.01)
        o = self.outcomes.pop(0)
        if isinstance(o, BaseException) or (isinstance(o, type) and issubclass(o, BaseException)):
            raise o
        return o

    async def recreate(self):
        self._set()


def make_tg(tmp_path, monkeypatch, outcomes):
    monkeypatch.setattr(telegram, "SessionPasswordNeededError", PasswordNeeded, raising=False)
    monkeypatch.setattr(telegram, "FloodWaitError", type("FW", (Exception,), {}), raising=False)
    tg = Telegram({"telegram": {"api_id": "1", "api_hash": "x" * 32}}, tmp_path)
    fake = FakeQR(outcomes)

    class Client:
        async def qr_login(self):
            return fake

    async def ready():
        tg.state = "ready"
    tg.client, tg.state, tg._became_ready = Client(), "need_login", ready
    return tg, fake


def run(coro):
    return asyncio.run(coro)


def test_qr_flow_success_after_renewal(tmp_path, monkeypatch):
    tg, fake = make_tg(tmp_path, monkeypatch, [asyncio.TimeoutError(), "user"])

    async def main():
        info = await tg.qr_start()
        assert info["active"] and info["svg"].startswith("<svg") and info["version"] == 1
        await asyncio.sleep(0.1)
    run(main())
    assert tg.state == "ready" and fake.n == 2 and not tg.qr["active"] and tg.qr["svg"] == ""


def test_qr_flow_needs_password(tmp_path, monkeypatch):
    tg, _ = make_tg(tmp_path, monkeypatch, [PasswordNeeded()])

    async def main():
        await tg.qr_start()
        await asyncio.sleep(0.1)
    run(main())
    assert tg.state == "need_password" and not tg.qr["active"]


def test_qr_flow_expires_and_cancel(tmp_path, monkeypatch):
    tg, _ = make_tg(tmp_path, monkeypatch, [asyncio.TimeoutError()] * 20)

    async def main():
        await tg.qr_start()
        await asyncio.sleep(0.5)
    run(main())
    assert tg.state == "need_login" and tg.qr["error"] == "The QR code has expired — show a new one"

    tg2, _ = make_tg(tmp_path, monkeypatch, [asyncio.TimeoutError()] * 20)

    async def main2():
        await tg2.qr_start()
        tg2.qr_cancel()
        await asyncio.sleep(0.05)
    run(main2())
    assert not tg2.qr["active"] and tg2.qr["error"] is None and tg2._qr_task is None


def test_qr_needs_keys(tmp_path):
    tg = Telegram({"telegram": {"api_id": "", "api_hash": ""}}, tmp_path)
    with pytest.raises(telegram.TelegramError):
        run(tg.qr_start())


def _read_back(text):
    """Read the matrix back without any QR library: format bits, unmask, zigzag order,
    de-interleave, Reed–Solomon check of every block, byte-mode payload."""
    m = qr.encode(text); n = len(m); ver = (n - 17) // 4
    # format bits (copy 1) around top-left finder
    bits = 0
    coords = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)]
    for i, (x, y) in enumerate(coords):
        bits |= int(m[y][x]) << i
    # copy 2
    bits2 = 0
    coords2 = [(n - 1 - i, 8) for i in range(8)] + [(8, n - 15 + i) for i in range(8, 15)]
    for i, (x, y) in enumerate(coords2):
        bits2 |= int(m[y][x]) << i
    assert bits == bits2, "format copies differ"
    raw = bits ^ 0x5412
    data5 = raw >> 10
    assert data5 >> 3 == 0, "not ECC M"
    mask = data5 & 7
    # recompute BCH
    rem = data5
    for _ in range(10): rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    assert (data5 << 10 | rem) == raw, "BCH mismatch"
    fn = qr._Matrix(ver); fn.draw_function_patterns()
    f = qr._MASKS[mask]
    cw_bits = []
    right = n - 1
    while right >= 1:
        if right == 6: right = 5
        for vert in range(n):
            for j in range(2):
                x = right - j
                y = n - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not fn.fn[y][x]:
                    cw_bits.append(int(m[y][x]) ^ int(f(x, y)))
        right -= 2
    raw_cw = qr._raw_modules(ver) // 8
    words = [int("".join(map(str, cw_bits[i*8:i*8+8])), 2) for i in range(raw_cw)]
    nb, ecl = qr._NUM_BLOCKS[ver], qr._ECC_PER_BLOCK[ver]
    nshort, shortlen = nb - raw_cw % nb, raw_cw // nb
    order = [(j, i) for i in range(shortlen + 1) for j in range(nb) if i != shortlen - ecl or j >= nshort]
    assert len(order) == raw_cw, (len(order), raw_cw)
    blk = {j: {} for j in range(nb)}
    for (j, i), w in zip(order, words):
        blk[j][i] = w
    div = qr._rs_divisor(ecl)
    data = []
    for j in range(nb):
        seq = [blk[j][i] for i in sorted(blk[j])]
        d, e = seq[:-ecl], seq[-ecl:]
        assert qr._rs_remainder(d, div) == e, f"RS mismatch in block {j}"
        data += d
    bitstr = "".join(f"{b:08b}" for b in data)
    assert bitstr[:4] == "0100"
    cbits = 8 if ver <= 9 else 16
    ln = int(bitstr[4:4 + cbits], 2)
    payload = bytes(int(bitstr[4 + cbits + 8*i: 12 + cbits + 8*i], 2) for i in range(ln))
    assert payload.decode() == text, "payload differs"
    return mask


def test_qr_reads_back():
    import random
    rnd = random.Random(7)
    texts = ["tg://login?token=" + base64.urlsafe_b64encode(bytes(rnd.randrange(256) for _ in range(32))).decode().rstrip("=")
             for _ in range(300)]
    texts += [base64.b64encode(bytes(rnd.randrange(256) for _ in range(n))).decode() for n in range(1, 300, 7)]
    for t in texts + ["hello", "ünïcødé ✓"]:
        _read_back(t)
