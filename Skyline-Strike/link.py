"""Small, framed Skyline Strike protocol over the Thumby Color raw USB CDC link."""
import struct

try:
    import engine_link
except Exception as exc:
    engine_link = None
    _ENGINE_LINK_IMPORT_ERROR = str(exc)
else:
    _ENGINE_LINK_IMPORT_ERROR = ""

# Link state packet: magic, signed 32-bit x/y in tenths, facing, weapon, HP,
# firing, mode, 16-bit sector/chunk and score, and the shared Endless seed.
# Coordinates must be 32-bit: Endless mode's world X quickly exceeds signed
# 16-bit tenths (~3276 px), which otherwise raised struct.error during gameplay.
PKT_FMT = "<2siibBBBBHHI"
PKT_SIZE = struct.calcsize(PKT_FMT)
MODE_ADVENTURE = 0
MODE_ENDLESS = 1

# Maximum partial packet tail retained when scanning the unframed CDC byte stream.
RX_MAX = 64
# Frames without a valid peer packet before the remote sprite is considered stale.
STALE_SYNCS = 180
# SDK role discovery uses a counter advanced only by engine_link task polling.
# Poll many times per rendered wait frame: a normal 60 Hz game loop alone can
# take minutes for its 75k-175k device/host role window to elapse.
DISCOVERY_POLLS_PER_SYNC = 48


class LinkManager:
    """Own the SDK link lifecycle and packet framing for one game instance.

    The SDK's connected(), available(), send(), and read_into() calls pump USB
    host/device tasks. We deliberately poll those documented calls, as Wall Racer C
    does, rather than depending on callback ordering or optional callback APIs.
    """

    def __init__(self):
        self.enabled = False
        self.mock = None
        self._rx = bytearray()
        self._tx = bytearray()
        self._tx_offset = 0
        self._sync_since_rx = 0
        self._was_connected = False
        self.discovery_polls = 0
        self.last_error = ""
        self._last_reported_error = ""
        self.remote_x = 0.0
        self.remote_y = 24.0
        self.remote_facing = 1
        self.remote_weapon = 0
        self.remote_hp = 5
        self.remote_firing = False
        self.remote_mode = MODE_ADVENTURE
        self.remote_sector = 0
        self.remote_score = 0
        self.remote_seed = 0
        self.remote_seen = False

    def _record_error(self, operation, error):
        self.last_error = "{}: {}".format(operation, error)
        if self.last_error != self._last_reported_error:
            print("WARN: Skyline Strike link {}".format(self.last_error))
            self._last_reported_error = self.last_error

    def _record_success(self, operation=None):
        # A successful unrelated call must not mask (for example) a broken
        # read_into() method. Clear only the same operation's last failure.
        if operation is None or self.last_error.startswith(operation):
            self.last_error = ""

    def start(self):
        self.enabled = True
        self._rx = bytearray()
        self._tx = bytearray()
        self._tx_offset = 0
        self._sync_since_rx = 0
        self._was_connected = False
        self.remote_seen = False
        link = self._link_obj()
        if link is None:
            reason = _ENGINE_LINK_IMPORT_ERROR or "engine_link module is unavailable"
            self._record_error("startup", reason)
            return
        if self.mock is not None:
            return
        try:
            # start() is the official SDK discovery API and is safe to call again
            # after the RP3 backend stops discovery on a cable disconnect.
            link.start()
            self._record_success()
        except Exception as exc:
            self._record_error("start()", exc)

    def stop(self):
        self.enabled = False
        self._rx = bytearray()
        self._tx = bytearray()
        self._tx_offset = 0
        self._sync_since_rx = 0
        self._was_connected = False
        self.remote_seen = False
        link = self._link_obj()
        if link is None or self.mock is not None:
            return
        try:
            link.stop()
        except Exception as exc:
            self._record_error("stop()", exc)

    def _link_obj(self):
        return self.mock if self.mock is not None else engine_link

    def is_connected(self):
        if not self.enabled:
            return False
        link = self._link_obj()
        if link is None:
            return False
        try:
            # connected() also pumps discovery/USB tasks in the SDK.
            connected = bool(link.connected())
            self._record_success("connected()")
            return connected
        except Exception as exc:
            self._record_error("connected()", exc)
            return False

    def is_host(self):
        link = self._link_obj()
        if link is None:
            return False
        try:
            # SDK contract: is_host() is meaningful once connected.
            result = bool(link.is_host())
            self._record_success("is_host()")
            return result
        except Exception as exc:
            self._record_error("is_host()", exc)
            return False

    @staticmethod
    def _i32(value):
        value = int(value)
        if value < -2147483648:
            return -2147483648
        if value > 2147483647:
            return 2147483647
        return value

    @staticmethod
    def _valid_packet(pkt):
        try:
            _, _x, _y, facing, weapon, hp, firing, mode, _sector, _score, _seed = struct.unpack(PKT_FMT, pkt)
        except Exception:
            return False
        return (facing in (1, -1) and 0 <= weapon <= 4 and hp <= 255
                and firing in (0, 1) and mode in (MODE_ADVENTURE, MODE_ENDLESS))

    def _apply(self, pkt):
        try:
            _, x, y, facing, weapon, hp, firing, mode, sector, score, seed = struct.unpack(PKT_FMT, pkt)
        except Exception as exc:
            self._record_error("packet decode", exc)
            return
        self.remote_x = x * 0.1
        self.remote_y = y * 0.1
        self.remote_facing = facing
        self.remote_weapon = weapon
        self.remote_hp = hp
        self.remote_firing = bool(firing)
        self.remote_mode = mode
        self.remote_sector = sector
        self.remote_score = score
        self.remote_seed = seed
        self.remote_seen = True
        self._sync_since_rx = 0

    def _drain_rx(self):
        """Resynchronize on valid packet magic while retaining incomplete tails."""
        while self._rx:
            buf = self._rx
            idx = buf.find(b"SK")
            if idx < 0:
                # Keep a possible first byte of the next packet header.
                self._rx = buf[-1:] if buf[-1:] == b"S" else bytearray()
                return
            if idx:
                self._rx = buf[idx:]
                buf = self._rx
            if len(buf) < PKT_SIZE:
                if len(buf) > RX_MAX:
                    self._rx = buf[:PKT_SIZE - 1]
                return
            candidate = bytes(buf[:PKT_SIZE])
            if not self._valid_packet(candidate):
                # Skip one byte, not the whole magic; nested/overlapping headers
                # can occur inside corrupted CDC data.
                self._rx = buf[1:]
                continue
            self._rx = buf[PKT_SIZE:]
            self._apply(candidate)

    def _send_packet(self, link, connected, packet):
        if not connected:
            self._tx = bytearray()
            self._tx_offset = 0
            return
        # If no bytes of an old snapshot escaped, it is safe to replace with the
        # latest state. Once partially written, finish that frame before starting a
        # new one so the CDC byte stream can never contain interleaved packets.
        if self._tx_offset == 0 or self._tx_offset >= len(self._tx):
            self._tx = packet
            self._tx_offset = 0
        remaining = len(self._tx) - self._tx_offset
        if remaining <= 0:
            return
        try:
            # The official send API accepts bytearray, count, offset and returns the
            # number of bytes actually accepted (which may be a short write).
            sent = link.send(self._tx, remaining, self._tx_offset)
            if sent is None:
                sent = 0
            sent = int(sent)
            if sent < 0 or sent > remaining:
                raise ValueError("send() returned invalid byte count {}".format(sent))
            self._tx_offset += sent
            if self._tx_offset >= len(self._tx):
                self._tx = bytearray()
                self._tx_offset = 0
            self._record_success("send()")
        except Exception as exc:
            self._record_error("send()", exc)

    def _receive(self, link):
        try:
            available = int(link.available())
            if available <= 0:
                return
            # Wall Racer C uses this same SDK contract: a preallocated bytearray and
            # read_into(buffer, count). It avoids per-frame return-buffer allocation.
            buffer = bytearray(available)
            count = int(link.read_into(buffer, available))
            if count < 0 or count > available:
                raise ValueError("read_into() returned invalid byte count {}".format(count))
            if count:
                self._rx.extend(buffer[:count])
                self._drain_rx()
            self._record_success("available()/read_into()")
        except Exception as exc:
            self._record_error("available()/read_into()", exc)

    def sync(self, px, py, facing, weapon_idx, hp, firing, sector_idx, score,
             mode=MODE_ADVENTURE, seed=0):
        if not self.enabled:
            return
        link = self._link_obj()
        if link is None:
            reason = _ENGINE_LINK_IMPORT_ERROR or "engine_link module is unavailable"
            self._record_error("sync", reason)
            return

        try:
            packet = bytearray(struct.pack(
                PKT_FMT,
                b"SK",
                self._i32(px * 10.0),
                self._i32(py * 10.0),
                1 if facing >= 0 else -1,
                max(0, min(4, int(weapon_idx))),
                max(0, min(255, int(hp))),
                1 if firing else 0,
                MODE_ENDLESS if mode == MODE_ENDLESS else MODE_ADVENTURE,
                max(0, min(65535, int(sector_idx))),
                max(0, min(65535, int(score))),
                int(seed) & 0xFFFFFFFF,
            ))
        except Exception as exc:
            self._record_error("packet encode", exc)
            return

        # A disconnect is detected from the SDK's polling API; its RP3 backend
        # stops discovery as part of disconnect processing. Restart it once, after
        # connected() returns from that processing, not on every wait-state frame.
        connected = False
        if not self._was_connected:
            # Each connected() call pumps engine_link_module_task(), which advances
            # the SDK's randomized USB host/device role discovery. Poll more often
            # during acquisition than a 60 Hz render loop can, and stop immediately
            # when either side of the link enumerates.
            for _ in range(DISCOVERY_POLLS_PER_SYNC):
                connected = self.is_connected()
                self.discovery_polls += 1
                if connected:
                    break
        else:
            connected = self.is_connected()
        if connected and not self._was_connected:
            self._rx = bytearray()
            self._tx = bytearray()
            self._tx_offset = 0
            self._sync_since_rx = 0
            self.remote_seen = False
            try:
                link.clear_send()
                link.clear_read()
                self._record_success("clear_send()/clear_read()")
            except Exception as exc:
                self._record_error("clear_send()/clear_read()", exc)
        elif not connected and self._was_connected:
            self._rx = bytearray()
            self._tx = bytearray()
            self._tx_offset = 0
            self.remote_seen = False
            self._sync_since_rx = 0
            if self.mock is None:
                try:
                    link.start()
                    self._record_success()
                except Exception as exc:
                    self._record_error("restart after disconnect", exc)
        self._was_connected = connected

        self._send_packet(link, connected, packet)
        # connected() and send() pump SDK tasks. Only drain the data ring once the
        # USB CDC link is connected; pre-link bytes must not be mistaken for a peer.
        if connected:
            self._receive(link)
        still_connected = self.is_connected()
        if not still_connected:
            if self._was_connected:
                self.remote_seen = False
                self._rx = bytearray()
                self._tx = bytearray()
                self._tx_offset = 0
                self._sync_since_rx = 0
                if self.mock is None:
                    try:
                        # connected() has finished SDK disconnect handling; the RP3
                        # backend has stopped discovery and is safe to restart now.
                        link.start()
                        self._record_success()
                    except Exception as exc:
                        self._record_error("restart after disconnect", exc)
            self._was_connected = False
        else:
            self._was_connected = True
            if self.remote_seen:
                self._sync_since_rx += 1
                if self._sync_since_rx > STALE_SYNCS:
                    self.remote_seen = False
