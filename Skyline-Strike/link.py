import struct

try:
    import engine_link
except Exception:
    engine_link = None

# Packet format: magic(2B 'SK'), x(h), y(h), facing(b), weapon_idx(B), hp(B), firing(B), sector_idx(B), score(H) = 13 bytes
PKT_FMT = "<2shhbBBBBH"
PKT_SIZE = struct.calcsize(PKT_FMT)

# Max bytes we will buffer while waiting for a complete packet to arrive.
RX_MAX = 64
# Number of sync() calls (frames) without a received packet before a peer is
# considered stale (cable unplugged, peer reset, or persistent link noise).
STALE_SYNCS = 180


# The engine fires these from inside its link task (driven by connected()/read()/
# send()/available()), so we route them to the active manager instance.
_link_manager = None


def _on_link_connected():
    if _link_manager is not None:
        _link_manager._on_connected()


def _on_link_disconnected():
    if _link_manager is not None:
        _link_manager._on_disconnected()


class LinkManager:
    def __init__(self):
        self.enabled = False
        self.mock = None
        self._rx = bytearray()
        self._sync_since_rx = 0
        self.last_error = ""
        # Remote peer state
        self.remote_x = 0.0
        self.remote_y = 24.0
        self.remote_facing = 1
        self.remote_weapon = 0
        self.remote_hp = 5
        self.remote_firing = False
        self.remote_sector = 0
        self.remote_score = 0
        self.remote_seen = False

    def start(self):
        self.enabled = True
        self._rx = bytearray()
        self._sync_since_rx = 0
        self.remote_seen = False
        if self.mock is not None:
            return
        if engine_link is not None:
            global _link_manager
            _link_manager = self
            try:
                engine_link.set_connected_cb(_on_link_connected)
                engine_link.set_disconnected_cb(_on_link_disconnected)
                if not engine_link.is_started():
                    engine_link.start()
            except Exception as e:
                print("WARN: engine_link start failed:", e)

    def stop(self):
        self.enabled = False
        self._rx = bytearray()
        self._sync_since_rx = 0
        self.remote_seen = False
        if self.mock is not None:
            return
        if engine_link is not None:
            global _link_manager
            _link_manager = None
            try:
                if engine_link.is_started():
                    engine_link.stop()
            except Exception:
                pass

    def _on_connected(self):
        # Fresh link: drop any stale bytes and start receiving from a clean slate.
        try:
            engine_link.clear_send()
            engine_link.clear_read()
        except Exception:
            pass
        self._rx = bytearray()
        self._sync_since_rx = 0
        self.remote_seen = False

    def _on_disconnected(self):
        # Cable removed: clear the peer so the game hides the stale ghost sprite.
        self._rx = bytearray()
        self._sync_since_rx = 0
        self.remote_seen = False

    def is_connected(self):
        if not self.enabled:
            return False
        link = self.mock if self.mock is not None else engine_link
        if link is None:
            return False
        try:
            return bool(link.connected())
        except Exception:
            return False

    def is_host(self):
        if self.mock is not None:
            return self.mock.is_host()
        if engine_link is None:
            return True
        try:
            return bool(engine_link.is_host())
        except Exception:
            return True

    def _link_obj(self):
        return self.mock if self.mock is not None else engine_link

    def _drain_rx(self):
        """Scan the persistent RX buffer for complete, header-aligned packets.

        Because the wire has no framing beyond the 2-byte magic, we search for the
        'SK' magic and resynchronise on it. A coincidental 'SK' inside noise is
        rejected by `_valid_packet` and skipped, so it can't desync the stream. Any
        bytes before a real magic are discarded, and a partial packet at the tail is
        retained until more bytes arrive.

        Implemented with slice reassignment rather than ``del buf[slice]`` because
        MicroPython's ``bytearray`` does not support slice deletion (only CPython
        does), and this code must run on-device.
        """
        if len(self._rx) == 0:
            return
        while True:
            buf = self._rx
            idx = buf.find(b"SK")
            if idx < 0:
                # No header in the buffer: keep only a small tail in case a magic is
                # starting at the very end, otherwise discard everything.
                if len(buf) > PKT_SIZE:
                    self._rx = buf[-(PKT_SIZE - 1):]
                return
            if idx + PKT_SIZE > len(buf):
                # Header seen but the full packet has not arrived yet.
                if len(buf) > RX_MAX:
                    # Buffer is growing without a complete packet: drop the garbage
                    # preceding the header and wait for the remainder.
                    self._rx = buf[idx:]
                return
            candidate = bytes(buf[idx:idx + PKT_SIZE])
            if not self._valid_packet(candidate):
                # Coincidental 'SK' in noise: skip just the magic and keep scanning.
                self._rx = buf[idx + 2:]
                continue
            self._rx = buf[idx + PKT_SIZE:]
            self._apply(candidate)

    @staticmethod
    def _valid_packet(pkt):
        # Validate a candidate packet before committing to it. These constraints are
        # always satisfied by a genuine packet produced by the game, so a stray 'SK'
        # byte sequence in corrupted/overflowed link data is rejected as noise.
        try:
            _, _rx, _ry, rf, rw, rhp, rfire, rsec, _rsc = struct.unpack(PKT_FMT, pkt)
        except Exception:
            return False
        return (rf in (1, -1) and 0 <= rw <= 4 and rfire in (0, 1)
                and 0 <= rsec <= 31 and 0 <= rhp <= 255)

    def _apply(self, pkt):
        try:
            _, rx, ry, rf, rw, rhp, rfire, rsec, rsc = struct.unpack(PKT_FMT, pkt)
        except Exception:
            return
        self.remote_x = rx * 0.1
        self.remote_y = ry * 0.1
        self.remote_facing = rf
        self.remote_weapon = rw
        self.remote_hp = rhp
        self.remote_firing = bool(rfire)
        self.remote_sector = rsec
        self.remote_score = rsc
        self.remote_seen = True
        self._sync_since_rx = 0

    def sync(self, px, py, facing, weapon_idx, hp, firing, sector_idx, score):
        if not self.enabled:
            return
        link = self._link_obj()
        if link is None:
            return

        # --- Transmit (best effort). pkt must be a bytearray for engine_link.send(). ---
        pkt = bytearray(struct.pack(
            PKT_FMT,
            b"SK",
            int(px * 10.0),
            int(py * 10.0),
            1 if facing >= 0 else -1,
            weapon_idx & 0xFF,
            max(0, min(255, int(hp))),
            1 if firing else 0,
            sector_idx & 0xFF,
            max(0, min(65535, int(score))),
        ))
        try:
            if self.is_connected():
                link.send(pkt)
        except Exception as e:
            if self.last_error != str(e):
                print("WARN: engine_link send failed:", e)
                self.last_error = str(e)

        # --- Receive: drain everything currently available into our buffer. ---
        try:
            avail = link.available()
        except Exception:
            avail = 0
        if avail > 0:
            try:
                data = link.read(avail)
            except Exception:
                data = None
            if data:
                self._rx.extend(bytes(data))
        self._drain_rx()

        # --- Connection / freshness tracking. ---
        connected = self.is_connected()
        if not connected:
            # Cable unplugged (or never connected): the peer is gone, drop its state.
            self.remote_seen = False
            self._rx = bytearray()
        else:
            self._sync_since_rx += 1
            if self._sync_since_rx > STALE_SYNCS:
                # Peer stopped sending (reset, out of range, link noise): mark stale
                # so the game hides the frozen remote sprite.
                self.remote_seen = False
