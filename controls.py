import threading
import time

import keyboard
import win32gui

BUTTONS = {
    "up": "DPAD_UP",
    "down": "DPAD_DOWN",
    "left": "DPAD_LEFT",
    "right": "DPAD_RIGHT",
    "k": "A",
    "l": "B",
    "j": "X",
    "i": "Y",
    "q": "LEFT_SHOULDER",
    "e": "RIGHT_SHOULDER",
    "2": "LEFT_THUMB",
    "4": "RIGHT_THUMB",
    "backspace": "BACK",
    "enter": "START",
}
TRIGGERS = {"1": "left", "3": "right"}
STICKS = {
    "w": ("left", 0, 1),
    "s": ("left", 0, -1),
    "a": ("left", -1, 0),
    "d": ("left", 1, 0),
    "t": ("right", 0, 1),
    "g": ("right", 0, -1),
    "f": ("right", -1, 0),
    "h": ("right", 1, 0),
}
QUIT_KEY = "esc"
DIAGONAL = 0.7071


class PadUnavailable(Exception):
    pass


class XboxPad:
    def __init__(self, attempts=3):
        try:
            import vgamepad
        except Exception as error:
            raise PadUnavailable("Virtual controller unavailable. Install vgamepad and the ViGEmBus driver.") from error
        self._buttons = vgamepad.XUSB_BUTTON
        for attempt in range(attempts):
            try:
                self._pad = vgamepad.VX360Gamepad()
                self._settle()
                return
            except Exception as error:
                if attempt == attempts - 1:
                    raise PadUnavailable("Virtual controller could not be plugged in. Try restarting Windows.") from error
                time.sleep(0.5)

    def _settle(self):
        self._pad.left_joystick(x_value=1, y_value=0)
        self._pad.update()
        self._pad.reset()
        self._pad.update()

    def apply(self, buttons, triggers, sticks):
        pad = self._pad
        pad.reset()
        for name in buttons:
            pad.press_button(button=getattr(self._buttons, f"XUSB_GAMEPAD_{name}"))
        pad.left_trigger_float(value_float=triggers["left"])
        pad.right_trigger_float(value_float=triggers["right"])
        pad.left_joystick_float(x_value_float=sticks["left"][0], y_value_float=sticks["left"][1])
        pad.right_joystick_float(x_value_float=sticks["right"][0], y_value_float=sticks["right"][1])
        pad.update()


def scan_codes(name):
    return keyboard.key_to_scan_codes(name)[:1]


def stick_value(x, y):
    x = max(-1, min(1, x))
    y = max(-1, min(1, y))
    if x and y:
        return x * DIAGONAL, y * DIAGONAL
    return float(x), float(y)


class Controller:
    def __init__(self, pad, focus_hwnd):
        self.pad = pad
        self.focus_hwnd = focus_hwnd
        self.quit_requested = threading.Event()
        self._lock = threading.Lock()
        self._pad_lock = threading.Lock()
        self._held = set()
        self._actions = {}
        for key, button in BUTTONS.items():
            self._bind(key, ("button", button))
        for key, side in TRIGGERS.items():
            self._bind(key, ("trigger", side))
        for key, direction in STICKS.items():
            self._bind(key, ("stick", direction))
        self._quit_codes = set(scan_codes(QUIT_KEY))
        self._hook = None

    def _bind(self, key, action):
        for code in scan_codes(key):
            self._actions[code] = action

    def focused(self):
        return win32gui.GetForegroundWindow() == self.focus_hwnd

    def start(self):
        self._push()
        self._hook = keyboard.hook(self._on_event, suppress=True)

    def stop(self):
        if self._hook is not None:
            keyboard.unhook(self._hook)
            self._hook = None
        self.release_all()

    def release_all(self):
        with self._lock:
            had_input = bool(self._held)
            self._held.clear()
        if had_input:
            self._push()

    def check_focus(self):
        if not self.focused():
            self.release_all()

    def _on_event(self, event):
        if not self.focused():
            self.release_all()
            return True
        code = event.scan_code
        down = event.event_type == keyboard.KEY_DOWN
        if code in self._quit_codes:
            if down:
                self.quit_requested.set()
            return False
        if code not in self._actions:
            return True
        with self._lock:
            changed = (code in self._held) != down
            if down:
                self._held.add(code)
            else:
                self._held.discard(code)
        if changed:
            self._push()
        return False

    def state(self):
        buttons = set()
        triggers = {"left": 0.0, "right": 0.0}
        directions = {"left": [0, 0], "right": [0, 0]}
        with self._lock:
            held = list(self._held)
        for code in held:
            kind, value = self._actions[code]
            if kind == "button":
                buttons.add(value)
            elif kind == "trigger":
                triggers[value] = 1.0
            else:
                side, dx, dy = value
                directions[side][0] += dx
                directions[side][1] += dy
        sticks = {side: stick_value(*xy) for side, xy in directions.items()}
        return buttons, triggers, sticks

    def _push(self):
        with self._pad_lock:
            self.pad.apply(*self.state())
