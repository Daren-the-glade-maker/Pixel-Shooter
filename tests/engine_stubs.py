"""Minimal stubs for the TinyCircuits Tiny Game Engine APIs.

These let the real game logic (entities.py / game.py / levels.py / link.py) be
imported and exercised from CPython for unit-level verification without the
WebAssembly MicroPython simulator. They mirror the attributes/methods the game
actually touches; they do NOT simulate rendering, audio, or the link cable.
"""

import sys
import types


class Color:
    def __init__(self, r=0.0, g=0.0, b=0.0):
        self.r = r
        self.g = g
        self.b = b


class Vector2:
    def __init__(self, x=0.0, y=0.0):
        self.x = x
        self.y = y


class _Node:
    def __init__(self, **kwargs):
        self.position = kwargs.get("position") or Vector2()
        self.scale = kwargs.get("scale") or Vector2(1.0, 1.0)
        self.opacity = kwargs.get("opacity", 1.0)
        self.color = kwargs.get("color", None)
        self.width = kwargs.get("width", 1)
        self.height = kwargs.get("height", 1)
        self.text = kwargs.get("text", "")
        self.texture = kwargs.get("texture", None)
        self.transparent_color = kwargs.get("transparent_color", None)
        self.layer = kwargs.get("layer", 0)
        self.frame_count_x = kwargs.get("frame_count_x", 1)
        self.frame_count_y = kwargs.get("frame_count_y", 1)
        self.frame_current_x = kwargs.get("frame_current_x", 0)
        self.playing = kwargs.get("playing", False)
        self.letter_spacing = kwargs.get("letter_spacing", 0.0)
        self.children = []
        # allow arbitrary extra attrs
        for k, v in kwargs.items():
            if not hasattr(self, k):
                setattr(self, k, v)

    def add_child(self, node):
        self.children.append(node)
        return node


class CameraNode(_Node):
    pass


class Rectangle2DNode(_Node):
    pass


class Sprite2DNode(_Node):
    pass


class Text2DNode(_Node):
    pass


class _Btn:
    def __init__(self):
        self.is_pressed = False
        self.is_just_pressed = False


def _make_module(name, attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    return mod


# --- engine_math ---
engine_math = _make_module("engine_math", {"Vector2": Vector2})

# --- engine_draw ---
engine_draw = _make_module("engine_draw", {
    "Color": Color,
    "set_background_color": lambda *a, **k: None,
    "set_background": lambda *a, **k: None,
})

# --- engine_nodes ---
engine_nodes = _make_module("engine_nodes", {
    "CameraNode": CameraNode,
    "Rectangle2DNode": Rectangle2DNode,
    "Sprite2DNode": Sprite2DNode,
    "Text2DNode": Text2DNode,
})

# --- engine_audio ---
engine_audio = _make_module("engine_audio", {
    "set_volume": lambda *a, **k: None,
    "play": lambda *a, **k: None,
    "stop": lambda *a, **k: None,
})

# --- engine_io ---
_engine_io_buttons = {name: _Btn() for name in ("A", "B", "UP", "DOWN", "LEFT", "RIGHT", "LB", "RB", "MENU")}
engine_io = _make_module("engine_io", dict(_engine_io_buttons))

# --- engine ---
engine = _make_module("engine", {
    "fps_limit": lambda *a, **k: None,
    "disable_fps_limit": lambda *a, **k: None,
    "dt": lambda: 1.0 / 60.0,
    "tick": lambda: True,
})

# --- engine_save (in-memory) ---
_save_store = {}

def _save_set_location(loc):
    _save_store["__loc__"] = loc

def _save_load(key, default=0):
    return _save_store.get(key, default)

def _save_save(key, value):
    _save_store[key] = value

def _save_init_saves_dir(path):
    _save_store["__saves_dir__"] = path

engine_save = _make_module("engine_save", {
    "set_location": _save_set_location,
    "load": _save_load,
    "save": _save_save,
    "_init_saves_dir": _save_init_saves_dir,
})

# --- engine_resources ---
class TextureResource:
    def __init__(self, path, *_a, **_k):
        self.path = path
        self.width = 32
        self.height = 32
        self.bit_depth = 16

class WaveSoundResource:
    def __init__(self, path, *_a, **_k):
        self.path = path

class RTTTLSoundResource:
    def __init__(self, rtttl, *_a, **_k):
        self.rtttl = rtttl

engine_resources = _make_module("engine_resources", {
    "TextureResource": TextureResource,
    "WaveSoundResource": WaveSoundResource,
    "RTTTLSoundResource": RTTTLSoundResource,
})

# engine_main and engine_link are intentionally NOT provided, so their
# `try: import ... except: <None>` fallbacks kick in (as on hardware without a
# link cable). Link tests inject a mock via LinkManager.mock instead.
engine_main = _make_module("engine_main", {})


def install():
    for name, mod in {
        "engine": engine,
        "engine_audio": engine_audio,
        "engine_draw": engine_draw,
        "engine_io": engine_io,
        "engine_save": engine_save,
        "engine_math": engine_math,
        "engine_nodes": engine_nodes,
        "engine_resources": engine_resources,
        "engine_main": engine_main,
    }.items():
        sys.modules[name] = mod
    # Ensure a clean link module absent so link.py falls back to engine_link=None
    sys.modules.pop("engine_link", None)


def reset_buttons():
    for b in _engine_io_buttons.values():
        b.is_pressed = False
        b.is_just_pressed = False


def press(name, just=True, held=True):
    b = _engine_io_buttons[name]
    b.is_pressed = held
    b.is_just_pressed = just


def release(name):
    b = _engine_io_buttons[name]
    b.is_pressed = False
    b.is_just_pressed = False


def reset_save():
    _save_store.clear()
