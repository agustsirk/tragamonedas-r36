"""
Zero-dependency pure-Python ctypes wrapper for libSDL2-2.0.so.0.
Supports:
- Hardware-accelerated 2D rendering (textures, clipping, alpha, rotation, color modulation)
- Loading lossless .zimg RGBA sprites & bitmap font atlases
- SDL2 Audio queue playback (synthesized casino sound effects)
- Full GameController + Joystick + Keyboard input (R36 Ultra / ArkOS + PC)
"""
import ctypes
import json
import os
import struct
import sys
import zlib
from ctypes import c_char_p, c_double, c_int, c_int16, c_int32, c_uint8, c_uint16, c_uint32, c_void_p, POINTER, Structure, byref

# --- SDL2 Constants ---
SDL_INIT_AUDIO = 0x00000010
SDL_INIT_VIDEO = 0x00000020
SDL_INIT_JOYSTICK = 0x00000200
SDL_INIT_GAMECONTROLLER = 0x00002000

SDL_WINDOW_FULLSCREEN = 0x00000001
SDL_WINDOW_SHOWN = 0x00000004
SDL_WINDOW_FULLSCREEN_DESKTOP = 0x00001001
SDL_WINDOWPOS_CENTERED = 0x2FFF0000

SDL_RENDERER_SOFTWARE = 0x00000001
SDL_RENDERER_ACCELERATED = 0x00000002
SDL_RENDERER_PRESENTVSYNC = 0x00000004

SDL_TEXTUREACCESS_STATIC = 0
SDL_TEXTUREACCESS_STREAMING = 1

# Little-endian RGBA byte order [R, G, B, A] in memory == SDL_PIXELFORMAT_ABGR8888
SDL_PIXELFORMAT_ABGR8888 = 376840196  # (1<<28)|(6<<24)|(7<<20)|(6<<16)|(32<<8)|4

SDL_BLENDMODE_NONE = 0x00000000
SDL_BLENDMODE_BLEND = 0x00000001
SDL_BLENDMODE_ADD = 0x00000002

SDL_FLIP_NONE = 0
SDL_FLIP_HORIZONTAL = 1
SDL_FLIP_VERTICAL = 2

# Audio format: signed 16-bit little-endian
AUDIO_S16LSB = 0x8010

# Events
SDL_QUIT = 0x100
SDL_KEYDOWN = 0x300
SDL_KEYUP = 0x301
SDL_JOYAXISMOTION = 0x600
SDL_JOYHATMOTION = 0x602
SDL_JOYBUTTONDOWN = 0x603
SDL_JOYBUTTONUP = 0x604
SDL_JOYDEVICEADDED = 0x605
SDL_JOYDEVICEREMOVED = 0x606
SDL_CONTROLLERAXISMOTION = 0x650
SDL_CONTROLLERBUTTONDOWN = 0x651
SDL_CONTROLLERBUTTONUP = 0x652
SDL_CONTROLLERDEVICEADDED = 0x653
SDL_CONTROLLERDEVICEREMOVED = 0x654

# Keycodes
SDLK_RETURN = 13
SDLK_ESCAPE = 27
SDLK_SPACE = 32
SDLK_TAB = 9
SDLK_BACKSPACE = 8
SDLK_a = ord('a')
SDLK_b = ord('b')
SDLK_m = ord('m')
SDLK_q = ord('q')
SDLK_x = ord('x')
SDLK_y = ord('y')
SDLK_RIGHT = 0x4000004F
SDLK_LEFT = 0x40000050
SDLK_DOWN = 0x40000051
SDLK_UP = 0x40000052

# GameController buttons
SDL_CONTROLLER_BUTTON_A = 0
SDL_CONTROLLER_BUTTON_B = 1
SDL_CONTROLLER_BUTTON_X = 2
SDL_CONTROLLER_BUTTON_Y = 3
SDL_CONTROLLER_BUTTON_BACK = 4      # SELECT
SDL_CONTROLLER_BUTTON_GUIDE = 5     # FN
SDL_CONTROLLER_BUTTON_START = 6     # START
SDL_CONTROLLER_BUTTON_LEFTSTICK = 7
SDL_CONTROLLER_BUTTON_RIGHTSTICK = 8
SDL_CONTROLLER_BUTTON_LEFTSHOULDER = 9   # L1
SDL_CONTROLLER_BUTTON_RIGHTSHOULDER = 10 # R1
SDL_CONTROLLER_BUTTON_DPAD_UP = 11
SDL_CONTROLLER_BUTTON_DPAD_DOWN = 12
SDL_CONTROLLER_BUTTON_DPAD_LEFT = 13
SDL_CONTROLLER_BUTTON_DPAD_RIGHT = 14

SDL_CONTROLLER_AXIS_LEFTX = 0
SDL_CONTROLLER_AXIS_LEFTY = 1
SDL_CONTROLLER_AXIS_TRIGGERLEFT = 4
SDL_CONTROLLER_AXIS_TRIGGERRIGHT = 5

# Hat masks
SDL_HAT_UP = 0x01
SDL_HAT_RIGHT = 0x02
SDL_HAT_DOWN = 0x04
SDL_HAT_LEFT = 0x08


class SDL_Rect(Structure):
    _fields_ = [("x", c_int), ("y", c_int), ("w", c_int), ("h", c_int)]


class SDL_Point(Structure):
    _fields_ = [("x", c_int), ("y", c_int)]


class SDL_Keysym(Structure):
    _fields_ = [
        ("scancode", c_int32),
        ("sym", c_int32),
        ("mod", c_uint16),
        ("unused", c_uint32),
    ]


class SDL_KeyboardEvent(Structure):
    _fields_ = [
        ("type", c_uint32),
        ("timestamp", c_uint32),
        ("windowID", c_uint32),
        ("state", c_uint8),
        ("repeat", c_uint8),
        ("padding2", c_uint8),
        ("padding3", c_uint8),
        ("keysym", SDL_Keysym),
    ]


class SDL_ControllerButtonEvent(Structure):
    _fields_ = [
        ("type", c_uint32),
        ("timestamp", c_uint32),
        ("which", c_int32),
        ("button", c_uint8),
        ("state", c_uint8),
        ("padding1", c_uint8),
        ("padding2", c_uint8),
    ]


class SDL_ControllerAxisEvent(Structure):
    _fields_ = [
        ("type", c_uint32),
        ("timestamp", c_uint32),
        ("which", c_int32),
        ("axis", c_uint8),
        ("padding1", c_uint8),
        ("padding2", c_uint8),
        ("padding3", c_uint8),
        ("value", c_int16),
        ("padding4", c_uint16),
    ]


class SDL_JoyButtonEvent(Structure):
    _fields_ = [
        ("type", c_uint32),
        ("timestamp", c_uint32),
        ("which", c_int32),
        ("button", c_uint8),
        ("state", c_uint8),
        ("padding1", c_uint8),
        ("padding2", c_uint8),
    ]


class SDL_JoyHatEvent(Structure):
    _fields_ = [
        ("type", c_uint32),
        ("timestamp", c_uint32),
        ("which", c_int32),
        ("hat", c_uint8),
        ("value", c_uint8),
        ("padding1", c_uint8),
        ("padding2", c_uint8),
    ]


class SDL_ControllerDeviceEvent(Structure):
    _fields_ = [
        ("type", c_uint32),
        ("timestamp", c_uint32),
        ("which", c_int32),
    ]


class SDL_Event(ctypes.Union):
    _fields_ = [
        ("type", c_uint32),
        ("key", SDL_KeyboardEvent),
        ("cbutton", SDL_ControllerButtonEvent),
        ("caxis", SDL_ControllerAxisEvent),
        ("cdevice", SDL_ControllerDeviceEvent),
        ("jbutton", SDL_JoyButtonEvent),
        ("jhat", SDL_JoyHatEvent),
        ("padding", c_uint8 * 64),
    ]


class SDL_AudioSpec(Structure):
    _fields_ = [
        ("freq", c_int),
        ("format", c_uint16),
        ("channels", c_uint8),
        ("silence", c_uint8),
        ("samples", c_uint16),
        ("padding", c_uint16),
        ("size", c_uint32),
        ("callback", c_void_p),
        ("userdata", c_void_p),
    ]


def _load_sdl2_lib():
    candidates = [
        "libSDL2-2.0.so.0",
        "libSDL2-2.0.so",
        "libSDL2.so",
        "/usr/lib/aarch64-linux-gnu/libSDL2-2.0.so.0",
        "/usr/lib/x86_64-linux-gnu/libSDL2-2.0.so.0",
        "/usr/lib/libSDL2-2.0.so.0",
        "SDL2.dll",
        "/opt/homebrew/lib/libSDL2.dylib",
        "/usr/local/lib/libSDL2.dylib",
    ]
    last_err = None
    for name in candidates:
        try:
            return ctypes.CDLL(name)
        except OSError as e:
            last_err = e
    raise RuntimeError(f"Could not load libSDL2: {last_err}")


class Texture:
    def __init__(self, sdl, ptr, w, h):
        self._sdl = sdl
        self.ptr = ptr
        self.w = w
        self.h = h

    def set_alpha(self, alpha: int):
        self._sdl.SDL_SetTextureAlphaMod(self.ptr, max(0, min(255, int(alpha))))

    def set_color(self, r: int, g: int, b: int):
        self._sdl.SDL_SetTextureColorMod(
            self.ptr,
            max(0, min(255, int(r))),
            max(0, min(255, int(g))),
            max(0, min(255, int(b))),
        )

    def set_blend(self, mode: int):
        self._sdl.SDL_SetTextureBlendMode(self.ptr, mode)

    def destroy(self):
        if self.ptr:
            self._sdl.SDL_DestroyTexture(self.ptr)
            self.ptr = None


class BitmapFont:
    def __init__(self, runtime, texture: Texture, meta: dict):
        self.rt = runtime
        self.tex = texture
        self.size = meta["size"]
        self.line_h = meta["line_h"]
        self.ascent = meta["ascent"]
        self.glyphs = meta["glyphs"]

    def measure(self, text: str, scale: float = 1.0) -> int:
        w = 0.0
        for ch in text:
            g = self.glyphs.get(ch) or self.glyphs.get(" ")
            if g:
                w += g["adv"] * scale
        return int(round(w))

    def draw(self, text: str, x: int, y: int, color=(255, 255, 255), alpha: int = 255,
             align: str = "left", scale: float = 1.0, shadow: bool = False):
        if not text:
            return
        tw = self.measure(text, scale)
        if align == "center":
            dx = x - tw // 2
        elif align == "right":
            dx = x - tw
        else:
            dx = x

        if shadow:
            self._draw_pass(text, dx + 2, y + 2, (0, 0, 0), int(alpha * 0.72), scale)
        self._draw_pass(text, dx, y, color, alpha, scale)

    def _draw_pass(self, text: str, start_x: int, start_y: int, color, alpha: int, scale: float):
        self.tex.set_color(color[0], color[1], color[2])
        self.tex.set_alpha(alpha)
        cx = float(start_x)
        src = SDL_Rect()
        dst = SDL_Rect()
        sdl_copy = self.rt.sdl.SDL_RenderCopy
        ren = self.rt.renderer
        tptr = self.tex.ptr
        for ch in text:
            g = self.glyphs.get(ch) or self.glyphs.get("?") or self.glyphs.get(" ")
            if not g:
                continue
            if ch != " ":
                src.x = g["x"]
                src.y = g["y"]
                src.w = g["w"]
                src.h = g["h"]
                dst.x = int(round(cx + g["ox"] * scale))
                dst.y = int(round(start_y + g["oy"] * scale))
                dst.w = max(1, int(round(g["w"] * scale)))
                dst.h = max(1, int(round(g["h"] * scale)))
                sdl_copy(ren, tptr, byref(src), byref(dst))
            cx += g["adv"] * scale


class SDL2Runtime:
    def __init__(self, width=720, height=720, title="Royal Ultra Slots", fullscreen=False):
        self.sdl = _load_sdl2_lib()
        self._bind_functions()
        self.width = width
        self.height = height
        self.window = None
        self.renderer = None
        self.controllers = {}
        self.joysticks = {}
        self.audio_dev = 0
        self.audio_enabled = False
        self.fullscreen = fullscreen

        flags = SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_JOYSTICK | SDL_INIT_GAMECONTROLLER
        if self.sdl.SDL_Init(flags) != 0:
            # Retry without audio if audio device isn't ready
            if self.sdl.SDL_Init(SDL_INIT_VIDEO | SDL_INIT_JOYSTICK | SDL_INIT_GAMECONTROLLER) != 0:
                err = self.sdl.SDL_GetError().decode("utf-8", "replace")
                raise RuntimeError(f"SDL_Init failed: {err}")

        # Smooth linear scaling for crisp graphics at any resolution
        self.sdl.SDL_SetHint(b"SDL_RENDER_SCALE_QUALITY", b"1")
        # Load controller mapping from PortMaster env if available
        gc_cfg = os.environ.get("SDL_GAMECONTROLLERCONFIG", "")
        if gc_cfg:
            self.sdl.SDL_GameControllerAddMapping(gc_cfg.encode("utf-8"))

        win_flags = SDL_WINDOW_SHOWN
        if fullscreen:
            win_flags |= SDL_WINDOW_FULLSCREEN_DESKTOP
        self.window = self.sdl.SDL_CreateWindow(
            title.encode("utf-8"),
            SDL_WINDOWPOS_CENTERED,
            SDL_WINDOWPOS_CENTERED,
            width,
            height,
            win_flags,
        )
        if not self.window:
            err = self.sdl.SDL_GetError().decode("utf-8", "replace")
            raise RuntimeError(f"SDL_CreateWindow failed: {err}")

        # Hide mouse cursor on handheld
        if fullscreen:
            self.sdl.SDL_ShowCursor(0)

        self.renderer = self.sdl.SDL_CreateRenderer(
            self.window, -1, SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC
        )
        if not self.renderer:
            self.renderer = self.sdl.SDL_CreateRenderer(self.window, -1, SDL_RENDERER_SOFTWARE)
        if not self.renderer:
            err = self.sdl.SDL_GetError().decode("utf-8", "replace")
            raise RuntimeError(f"SDL_CreateRenderer failed: {err}")

        self.sdl.SDL_RenderSetLogicalSize(self.renderer, width, height)
        self.sdl.SDL_SetRenderDrawBlendMode(self.renderer, SDL_BLENDMODE_BLEND)

        self._init_controllers()
        self._init_audio()

    def _bind_functions(self):
        s = self.sdl
        s.SDL_Init.argtypes = [c_uint32]
        s.SDL_Init.restype = c_int
        s.SDL_Quit.argtypes = []
        s.SDL_GetError.argtypes = []
        s.SDL_GetError.restype = c_char_p
        s.SDL_SetHint.argtypes = [c_char_p, c_char_p]
        s.SDL_SetHint.restype = c_int
        s.SDL_ShowCursor.argtypes = [c_int]
        s.SDL_ShowCursor.restype = c_int

        s.SDL_CreateWindow.argtypes = [c_char_p, c_int, c_int, c_int, c_int, c_uint32]
        s.SDL_CreateWindow.restype = c_void_p
        s.SDL_DestroyWindow.argtypes = [c_void_p]

        s.SDL_CreateRenderer.argtypes = [c_void_p, c_int, c_uint32]
        s.SDL_CreateRenderer.restype = c_void_p
        s.SDL_DestroyRenderer.argtypes = [c_void_p]
        s.SDL_RenderSetLogicalSize.argtypes = [c_void_p, c_int, c_int]
        s.SDL_RenderSetLogicalSize.restype = c_int
        s.SDL_SetRenderDrawBlendMode.argtypes = [c_void_p, c_int]
        s.SDL_SetRenderDrawColor.argtypes = [c_void_p, c_uint8, c_uint8, c_uint8, c_uint8]
        s.SDL_RenderClear.argtypes = [c_void_p]
        s.SDL_RenderPresent.argtypes = [c_void_p]
        s.SDL_RenderFillRect.argtypes = [c_void_p, POINTER(SDL_Rect)]
        s.SDL_RenderDrawRect.argtypes = [c_void_p, POINTER(SDL_Rect)]
        s.SDL_RenderDrawLine.argtypes = [c_void_p, c_int, c_int, c_int, c_int]
        s.SDL_RenderSetClipRect.argtypes = [c_void_p, POINTER(SDL_Rect)]
        s.SDL_RenderReadPixels.argtypes = [c_void_p, POINTER(SDL_Rect), c_uint32, c_void_p, c_int]
        s.SDL_RenderReadPixels.restype = c_int

        s.SDL_CreateTexture.argtypes = [c_void_p, c_uint32, c_int, c_int, c_int]
        s.SDL_CreateTexture.restype = c_void_p
        s.SDL_DestroyTexture.argtypes = [c_void_p]
        s.SDL_UpdateTexture.argtypes = [c_void_p, POINTER(SDL_Rect), c_void_p, c_int]
        s.SDL_UpdateTexture.restype = c_int
        s.SDL_SetTextureBlendMode.argtypes = [c_void_p, c_int]
        s.SDL_SetTextureAlphaMod.argtypes = [c_void_p, c_uint8]
        s.SDL_SetTextureColorMod.argtypes = [c_void_p, c_uint8, c_uint8, c_uint8]
        s.SDL_RenderCopy.argtypes = [c_void_p, c_void_p, POINTER(SDL_Rect), POINTER(SDL_Rect)]
        s.SDL_RenderCopyEx.argtypes = [
            c_void_p, c_void_p, POINTER(SDL_Rect), POINTER(SDL_Rect),
            c_double, POINTER(SDL_Point), c_int
        ]

        s.SDL_PollEvent.argtypes = [POINTER(SDL_Event)]
        s.SDL_PollEvent.restype = c_int
        s.SDL_GetTicks.argtypes = []
        s.SDL_GetTicks.restype = c_uint32
        s.SDL_Delay.argtypes = [c_uint32]

        # GameController & Joystick
        s.SDL_NumJoysticks.argtypes = []
        s.SDL_NumJoysticks.restype = c_int
        s.SDL_IsGameController.argtypes = [c_int]
        s.SDL_IsGameController.restype = c_int
        s.SDL_GameControllerOpen.argtypes = [c_int]
        s.SDL_GameControllerOpen.restype = c_void_p
        s.SDL_GameControllerClose.argtypes = [c_void_p]
        s.SDL_GameControllerAddMapping.argtypes = [c_char_p]
        s.SDL_GameControllerAddMapping.restype = c_int
        s.SDL_JoystickOpen.argtypes = [c_int]
        s.SDL_JoystickOpen.restype = c_void_p
        s.SDL_JoystickClose.argtypes = [c_void_p]

        # Audio
        s.SDL_OpenAudioDevice.argtypes = [c_char_p, c_int, POINTER(SDL_AudioSpec), POINTER(SDL_AudioSpec), c_int]
        s.SDL_OpenAudioDevice.restype = c_uint32
        s.SDL_PauseAudioDevice.argtypes = [c_uint32, c_int]
        s.SDL_QueueAudio.argtypes = [c_uint32, c_void_p, c_uint32]
        s.SDL_QueueAudio.restype = c_int
        s.SDL_ClearQueuedAudio.argtypes = [c_uint32]
        s.SDL_GetQueuedAudioSize.argtypes = [c_uint32]
        s.SDL_GetQueuedAudioSize.restype = c_uint32
        s.SDL_CloseAudioDevice.argtypes = [c_uint32]

    def _init_controllers(self):
        n = self.sdl.SDL_NumJoysticks()
        for i in range(n):
            self.open_controller(i)

    def open_controller(self, idx: int):
        if self.sdl.SDL_IsGameController(idx):
            ctrl = self.sdl.SDL_GameControllerOpen(idx)
            if ctrl:
                self.controllers[idx] = ctrl
                return
        joy = self.sdl.SDL_JoystickOpen(idx)
        if joy:
            self.joysticks[idx] = joy

    def _init_audio(self):
        want = SDL_AudioSpec()
        have = SDL_AudioSpec()
        want.freq = 22050
        want.format = AUDIO_S16LSB
        want.channels = 1
        want.samples = 1024
        want.callback = None
        dev = self.sdl.SDL_OpenAudioDevice(None, 0, byref(want), byref(have), 0)
        if dev > 0:
            self.audio_dev = dev
            self.audio_enabled = True
            self.sdl.SDL_PauseAudioDevice(dev, 0)

    def queue_pcm(self, pcm_bytes: bytes, clear_existing: bool = False):
        if not self.audio_enabled or not pcm_bytes:
            return
        if clear_existing:
            self.sdl.SDL_ClearQueuedAudio(self.audio_dev)
        # Prevent excessive audio queue buildup
        if self.sdl.SDL_GetQueuedAudioSize(self.audio_dev) > 22050 * 2 * 2:
            self.sdl.SDL_ClearQueuedAudio(self.audio_dev)
        buf = ctypes.create_string_buffer(pcm_bytes)
        self.sdl.SDL_QueueAudio(self.audio_dev, buf, len(pcm_bytes))

    def load_zimg(self, path: str) -> Texture:
        with open(path, "rb") as f:
            magic = f.read(4)
            if magic != b"ZIMG":
                raise ValueError(f"Invalid ZIMG file: {path}")
            w, h = struct.unpack("<HH", f.read(4))
            raw = zlib.decompress(f.read())
        ptr = self.sdl.SDL_CreateTexture(
            self.renderer, SDL_PIXELFORMAT_ABGR8888, SDL_TEXTUREACCESS_STATIC, w, h
        )
        if not ptr:
            raise RuntimeError(f"SDL_CreateTexture failed for {path}")
        self.sdl.SDL_SetTextureBlendMode(ptr, SDL_BLENDMODE_BLEND)
        self.sdl.SDL_UpdateTexture(ptr, None, raw, w * 4)
        return Texture(self.sdl, ptr, w, h)

    def load_font(self, assets_dir: str, name: str) -> BitmapFont:
        tex = self.load_zimg(os.path.join(assets_dir, f"{name}.zimg"))
        with open(os.path.join(assets_dir, f"{name}.json"), "r", encoding="utf-8") as f:
            meta = json.load(f)
        return BitmapFont(self, tex, meta)

    def clear(self, r=0, g=0, b=0, a=255):
        self.sdl.SDL_SetRenderDrawColor(self.renderer, r, g, b, a)
        self.sdl.SDL_RenderClear(self.renderer)

    def present(self):
        self.sdl.SDL_RenderPresent(self.renderer)

    def set_clip(self, rect=None):
        if rect is None:
            self.sdl.SDL_RenderSetClipRect(self.renderer, None)
        else:
            r = SDL_Rect(int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
            self.sdl.SDL_RenderSetClipRect(self.renderer, byref(r))

    def fill_rect(self, x, y, w, h, color, alpha=255):
        self.sdl.SDL_SetRenderDrawColor(self.renderer, color[0], color[1], color[2], int(alpha))
        r = SDL_Rect(int(x), int(y), int(w), int(h))
        self.sdl.SDL_RenderFillRect(self.renderer, byref(r))

    def draw_rect(self, x, y, w, h, color, alpha=255, thickness=1):
        self.sdl.SDL_SetRenderDrawColor(self.renderer, color[0], color[1], color[2], int(alpha))
        for i in range(thickness):
            r = SDL_Rect(int(x + i), int(y + i), int(w - 2 * i), int(h - 2 * i))
            self.sdl.SDL_RenderDrawRect(self.renderer, byref(r))

    def draw_line(self, x1, y1, x2, y2, color, alpha=255):
        self.sdl.SDL_SetRenderDrawColor(self.renderer, color[0], color[1], color[2], int(alpha))
        self.sdl.SDL_RenderDrawLine(self.renderer, int(x1), int(y1), int(x2), int(y2))

    def draw_thick_line(self, x1, y1, x2, y2, thickness, color, alpha=255):
        """Draw a thick glowing line using offset parallel strokes."""
        self.sdl.SDL_SetRenderDrawColor(self.renderer, color[0], color[1], color[2], int(alpha))
        half = thickness // 2
        dx = abs(x2 - x1)
        dy = abs(y2 - y1)
        if dx >= dy:
            for o in range(-half, half + 1):
                self.sdl.SDL_RenderDrawLine(self.renderer, int(x1), int(y1 + o), int(x2), int(y2 + o))
        else:
            for o in range(-half, half + 1):
                self.sdl.SDL_RenderDrawLine(self.renderer, int(x1 + o), int(y1), int(x2 + o), int(y2))

    def blit(self, tex: Texture, x, y, w=None, h=None, angle=0.0, alpha=255, color=(255, 255, 255)):
        tex.set_alpha(alpha)
        tex.set_color(color[0], color[1], color[2])
        dw = tex.w if w is None else int(w)
        dh = tex.h if h is None else int(h)
        dst = SDL_Rect(int(x), int(y), dw, dh)
        if angle == 0.0:
            self.sdl.SDL_RenderCopy(self.renderer, tex.ptr, None, byref(dst))
        else:
            self.sdl.SDL_RenderCopyEx(self.renderer, tex.ptr, None, byref(dst), float(angle), None, SDL_FLIP_NONE)

    def poll_events(self):
        ev = SDL_Event()
        events = []
        while self.sdl.SDL_PollEvent(byref(ev)):
            t = ev.type
            if t == SDL_QUIT:
                events.append(("quit", None))
            elif t == SDL_KEYDOWN and ev.key.repeat == 0:
                events.append(("keydown", ev.key.keysym.sym))
            elif t == SDL_KEYUP:
                events.append(("keyup", ev.key.keysym.sym))
            elif t == SDL_CONTROLLERBUTTONDOWN:
                events.append(("cbtn_down", ev.cbutton.button))
            elif t == SDL_CONTROLLERBUTTONUP:
                events.append(("cbtn_up", ev.cbutton.button))
            elif t == SDL_CONTROLLERAXISMOTION:
                events.append(("caxis", (ev.caxis.axis, ev.caxis.value)))
            elif t == SDL_CONTROLLERDEVICEADDED:
                self.open_controller(ev.cdevice.which)
            elif t == SDL_JOYBUTTONDOWN and not self.controllers:
                events.append(("jbtn_down", ev.jbutton.button))
            elif t == SDL_JOYHATMOTION and not self.controllers:
                events.append(("jhat", ev.jhat.value))
        return events

    def capture_rgba(self) -> bytes:
        """Read current backbuffer pixels (for automated visual testing)."""
        buf = ctypes.create_string_buffer(self.width * self.height * 4)
        self.sdl.SDL_RenderReadPixels(self.renderer, None, SDL_PIXELFORMAT_ABGR8888, buf, self.width * 4)
        return buf.raw

    def ticks(self) -> int:
        return self.sdl.SDL_GetTicks()

    def delay(self, ms: int):
        if ms > 0:
            self.sdl.SDL_Delay(int(ms))

    def close(self):
        if self.audio_dev:
            self.sdl.SDL_CloseAudioDevice(self.audio_dev)
            self.audio_dev = 0
        for c in self.controllers.values():
            self.sdl.SDL_GameControllerClose(c)
        for j in self.joysticks.values():
            self.sdl.SDL_JoystickClose(j)
        if self.renderer:
            self.sdl.SDL_DestroyRenderer(self.renderer)
        if self.window:
            self.sdl.SDL_DestroyWindow(self.window)
        self.sdl.SDL_Quit()
