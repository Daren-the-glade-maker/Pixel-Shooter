"""Small, framed Skyline Strike protocol over the Thumby Color raw USB CDC link.

Connection establishment mirrors Wall Racer C (the TinyCircuits Thumby Color
arcade game library):

  * Register engine_link.set_connected_cb / set_disconnected_cb.
  * Call engine_link.start() ONCE.
  * Let the SDK's USB host/device role flip discover the peer. engine.tick()
    (and every engine_link SDK call -- connected()/send()/available()) pumps
    that discovery task, so a SINGLE connected() check per rendered frame is
    enough to see the peer enumerate. Aggressive busy-polling of connected()
    does NOT speed this up and was removed.
  * On the connected callback, clear the CDC send/receive buffers -- exactly like
    Wall Racer C's connected() callback -- so stray bytes that arrived before
    USB enumeration can never corrupt the first Skyline Strike packet.

Role (host/client) is read from engine_link.is_host() once connected, matching
Wall Racer C. The fixed 18-byte "SK" packet is the application-level handshake
that confirms the peer is running Skyline Strike (a bare CDC/USB device can make
engine_link report connected without speaking our protocol).
"""
import struct

from coop import WS_MAGIC, decode_world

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


class LinkManager:
    """Own the SDK link lifecycle and packet framing for one game instance.

    Mirrors Wall Racer C: register connect/disconnect callbacks, start discovery
    once, and rely on engine.tick() (which pumps the SDK's USB task) to bring the
    peer up. We no longer busy-poll connected() in a tight inner loop.
    """

    def __init__(self):
        self.enabled = False
        self.mock = None
        self._rx = bytearray()
        self._tx = bytearray()
        self._tx_offset = 0
        self._was_connected = False
        self._restart_pending = False
        # Event flags driven by the SDK's connected/disconnected callbacks. These
        # are authoritative when the SDK exposes callbacks (newer firmware); when
        # it does not, the per-frame connected() poll mirrors them (see
        # is_connected()).
        self._connected_evt = False
        self._has_callbacks = False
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
        self._sync_since_rx = 0
        self.world = None            # latest decoded world snapshot (client only)
        self._world_tx = bytearray()  # pending world frame to transmit (host only)

    def _record_error(self, operation, error):
        self.last_error = "{0}: {1}".format(operation, error)
        if self.last_error != self._last_reported_error:
            print("WARN: Skyline Strike link {0}".format(self.last_error))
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
        self._was_connected = False
        self._restart_pending = False
        self._connected_evt = False
        self.remote_seen = False
        link = self._link_obj()
        if link is None:
            reason = _ENGINE_LINK_IMPORT_ERROR or "engine_link module is unavailable"
            self._record_error("startup", reason)
            return
        if self.mock is not None:
            # Tests inject a mock with no real SDK callbacks. Seed the connection
            # event from the mock's reported state, mirroring Wall Racer C's
            # connected() callback that runs the moment USB enumerates.
            self._connected_evt = bool(link.connected())
            return
        try:
            # Register the connect/disconnect callbacks and start discovery ONCE.
            # The SDK flips USB host/device roles as engine.tick() pumps its task
            # until the two units are opposite and the link enumerates.
            self._has_callbacks = (
                hasattr(link, "set_connected_cb")
                and hasattr(link, "set_disconnected_cb")
            )
            if hasattr(link, "set_connected_cb"):
                link.set_connected_cb(self._on_connected)
            if hasattr(link, "set_disconnected_cb"):
                link.set_disconnected_cb(self._on_disconnected)
            link.start()
            self._record_success()
        except Exception as exc:
            self._record_error("start()", exc)

    def stop(self):
        self.enabled = False
        self._rx = bytearray()
        self._tx = bytearray()
        self._tx_offset = 0
        self._was_connected = False
        self._restart_pending = False
        self._connected_evt = False
        self.remote_seen = False
        link = self._link_obj()
        if link is None or self.mock is not None:
            return
        try:
            # Drop our callbacks so a late disconnect event can't re-trigger them
            # after we've stopped, then return the unit to a plain USB device.
            if hasattr(link, "set_connected_cb"):
                try:
                    link.set_connected_cb(None)
                except Exception:
                    pass
            if hasattr(link, "set_disconnected_cb"):
                try:
                    link.set_disconnected_cb(None)
                except Exception:
                    pass
            link.stop()
        except Exception as exc:
            self._record_error("stop()", exc)

    def _on_connected(self):
        # Fired by engine_link_module_task() the instant USB enumeration completes.
        # Mirror Wall Racer C's connected() callback: drop any bytes that arrived
        # before the link was up and reset our framing state for a clean Skyline
        # Strike session.
        self._connected_evt = True
        link = self._link_obj()
        if link is not None:
            try:
                link.clear_send()
                link.clear_read()
            except Exception:
                pass
        self._rx = bytearray()
        self._tx = bytearray()
        self._tx_offset = 0
        self.remote_seen = False

    def _on_disconnected(self):
        # The SDK stops discovery *after* invoking this callback. Defer the
        # restart until sync(), after the SDK task has returned, or that stop
        # would immediately cancel our start().
        self._connected_evt = False
        self.remote_seen = False
        self._rx = bytearray()
        self._tx = bytearray()
        self._tx_offset = 0
        if self.enabled:
            self._restart_pending = True

    @property
    def usb_connected(self):
        """Connection state from the most recent sync, without another poll."""
        return self.enabled and self._was_connected

    def _link_obj(self):
        return self.mock if self.mock is not None else engine_link

    def is_connected(self):
        if not self.enabled:
            return False
        link = self._link_obj()
        if link is None:
            return False
        try:
            # Calling connected() pumps engine_link_module_task(), which fires the
            # connect/disconnect callbacks. With callbacks present those callbacks
            # are authoritative; without them this poll is the only signal.
            polled = bool(link.connected())
            self._record_success("connected()")
        except Exception as exc:
            self._record_error("connected()", exc)
            return False
        if self._has_callbacks:
            return self._connected_evt
        self._connected_evt = polled
        return polled

    def is_host(self):
        link = self._link_obj()
        if link is None:
            return False
        try:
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
            (_, _x, _y, facing, weapon, hp, firing, mode, _sector, _score, _seed) = struct.unpack(PKT_FMT, pkt)
        except Exception:
            return False
        return (facing in (1, -1) and 0 <= weapon <= 4 and hp <= 255
                and firing in (0, 1) and mode in (MODE_ADVENTURE, MODE_ENDLESS))

    def _apply(self, pkt):
        try:
            (_, x, y, facing, weapon, hp, firing, mode, sector, score, seed) = struct.unpack(PKT_FMT, pkt)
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
        """Resynchronize on either packet magic while retaining incomplete tails.

        Two framed families share the unframed CDC byte stream:
          * b"SK" -- fixed player-state packet (both peers).
          * b"WS" -- variable-length world snapshot the host streams to the client
            (length-prefixed; the host ignores any it receives).
        """
        while self._rx:
            buf = self._rx
            i_sk = buf.find(b"SK")
            i_ws = buf.find(b"WS")
            if i_sk < 0 and i_ws < 0:
                # No known magic: keep a trailing 'S' (0x53) in case it starts a
                # header, otherwise discard.
                self._rx = buf[-1:] if buf and buf[-1] == 0x53 else bytearray()
                return
            if i_sk < 0:
                idx, magic = i_ws, b"WS"
            elif i_ws < 0:
                idx, magic = i_sk, b"SK"
            else:
                idx, magic = (i_sk, b"SK") if i_sk <= i_ws else (i_ws, b"WS")

            if idx:
                self._rx = buf[idx:]
                continue  # re-evaluate from the magic

            if magic == b"SK":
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
            else:  # b"WS"
                if len(buf) < 4:
                    return
                wlen = struct.unpack_from("<H", buf, 2)[0]
                if len(buf) < 4 + wlen:
                    return  # wait for the rest of the world frame
                full = bytes(buf[:4 + wlen])
                self._rx = buf[4 + wlen:]
                self._on_world(full)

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
                raise ValueError("send() returned invalid byte count {0}".format(sent))
            self._tx_offset += sent
            if self._tx_offset >= len(self._tx):
                self._tx = bytearray()
                self._tx_offset = 0
            self._record_success("send()")
        except Exception as exc:
            self._record_error("send()", exc)

    def set_world(self, data):
        # Host only: queue the next world snapshot to transmit this frame.
        if data:
            self._world_tx = bytearray(data)

    def _send_full(self, link, data):
        # Send a complete variable-length frame in one shot (the world snapshot).
        # The SDK accepts up to 512 bytes per send, so a single frame fits.
        remaining = len(data)
        off = 0
        while remaining > 0:
            try:
                sent = link.send(data, remaining, off)
                if sent is None:
                    sent = 0
                sent = int(sent)
                if sent < 0 or sent > remaining:
                    raise ValueError("send() returned invalid byte count {0}".format(sent))
            except Exception as exc:
                self._record_error("send()", exc)
                return
            if sent <= 0:
                return
            off += sent
            remaining -= sent

    def _on_world(self, full):
        # Incoming world snapshot: only the client consumes it. The host ignores any
        # it receives (e.g. its own frame looped back) so the buffer never clogs.
        if self.is_host():
            return
        try:
            world = decode_world(full)
            if world is not None:
                self.world = world
        except Exception as exc:
            self._record_error("world decode", exc)

    def _receive(self, link):
        try:
            available = int(link.available())
            if available <= 0:
                return
            # Wall Racer C uses this same SDK contract: a preallocated bytearray
            # and read_into(buffer, count). It avoids per-frame return-buffer
            # allocation.
            buffer = bytearray(available)
            count = int(link.read_into(buffer, available))
            if count < 0 or count > available:
                raise ValueError("read_into() returned invalid byte count {0}".format(count))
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

        # One connection check per rendered frame (no aggressive polling). The
        # SDK's connect/disconnect callbacks, plus this poll, drive the edge.
        connected = self.is_connected()
        if connected and not self._was_connected:
            # Callback-capable SDKs already cleared buffers at enumeration;
            # clearing a second time here could discard the peer's first packet.
            if not self._has_callbacks:
                self._on_connected()
        elif not connected and self._was_connected:
            if not self._has_callbacks:
                self._on_disconnected()
        self._was_connected = connected
        if self._restart_pending:
            self._restart_pending = False
            if self.mock is None:
                try:
                    link.start()
                    self._record_success("restart after disconnect")
                except Exception as exc:
                    self._record_error("restart after disconnect", exc)
        if not connected:
            return

        self._send_packet(link, True, packet)
        # Host streams the authoritative world snapshot to the client each frame.
        if self._world_tx:
            self._send_full(link, self._world_tx)
            self._world_tx = bytearray()
        # connected() and send() pump SDK tasks. Only drain the data ring once the
        # USB CDC link is connected; pre-link bytes must not be mistaken for a peer.
        self._receive(link)

        # Keep the remote sprite alive only while packets keep arriving.
        if self.remote_seen:
            self._sync_since_rx += 1
            if self._sync_since_rx > STALE_SYNCS:
                self.remote_seen = False
