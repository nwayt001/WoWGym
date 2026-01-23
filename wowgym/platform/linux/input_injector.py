"""
Input injection for WoW running under Linux + Wine.

Uses xdotool for sending keyboard and mouse input to the WoW window.
Can optionally use evdev for lower-latency input if permissions allow.
"""

import subprocess
import time
from typing import Set, Optional, Dict
from enum import IntEnum


class MouseButton(IntEnum):
    LEFT = 1
    MIDDLE = 2
    RIGHT = 3


class LinuxInputInjector:
    """
    Input injection for WoW running under Wine on Linux.
    Uses xdotool for keyboard/mouse input to specific window.
    
    Usage:
        injector = LinuxInputInjector(window_name="World of Warcraft")
        injector.press_key("w")  # Press and release W
        injector.hold_key("w")   # Hold W down
        injector.release_key("w")  # Release W
        injector.right_click_drag(50, 0)  # Camera pan
    """
    
    # Key name mapping for xdotool
    # Maps common key names to xdotool key identifiers
    KEY_MAP = {
        # Letters
        'a': 'a', 'b': 'b', 'c': 'c', 'd': 'd', 'e': 'e',
        'f': 'f', 'g': 'g', 'h': 'h', 'i': 'i', 'j': 'j',
        'k': 'k', 'l': 'l', 'm': 'm', 'n': 'n', 'o': 'o',
        'p': 'p', 'q': 'q', 'r': 'r', 's': 's', 't': 't',
        'u': 'u', 'v': 'v', 'w': 'w', 'x': 'x', 'y': 'y', 'z': 'z',
        
        # Numbers
        '1': '1', '2': '2', '3': '3', '4': '4', '5': '5',
        '6': '6', '7': '7', '8': '8', '9': '9', '0': '0',
        
        # Special characters
        '-': 'minus', '=': 'equal', '[': 'bracketleft', ']': 'bracketright',
        ';': 'semicolon', "'": 'apostrophe', ',': 'comma', '.': 'period',
        '/': 'slash', '\\': 'backslash', '`': 'grave',
        
        # Function keys
        'f1': 'F1', 'f2': 'F2', 'f3': 'F3', 'f4': 'F4',
        'f5': 'F5', 'f6': 'F6', 'f7': 'F7', 'f8': 'F8',
        'f9': 'F9', 'f10': 'F10', 'f11': 'F11', 'f12': 'F12',
        
        # Modifiers and special keys
        'shift': 'shift', 'ctrl': 'ctrl', 'alt': 'alt',
        'space': 'space', 'tab': 'Tab', 'enter': 'Return',
        'escape': 'Escape', 'esc': 'Escape',
        'backspace': 'BackSpace', 'delete': 'Delete',
        
        # Arrow keys
        'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right',
        
        # Other
        'home': 'Home', 'end': 'End',
        'pageup': 'Page_Up', 'pagedown': 'Page_Down',
    }
    
    def __init__(
        self,
        window_name: str = "World of Warcraft",
        use_window_focus: bool = True,
    ):
        """
        Initialize input injector.

        Args:
            window_name: Window title to send input to (partial match)
            use_window_focus: Whether to use --window flag (requires focus)
        """
        self.window_name = window_name
        self.use_window_focus = use_window_focus
        self._window_id: Optional[str] = None
        self._held_keys: Set[str] = set()

        # Check xdotool is available
        self._check_xdotool()

        # Find window
        self._find_window()
    
    def _check_xdotool(self):
        """Verify xdotool is installed"""
        try:
            subprocess.run(
                ["xdotool", "--version"],
                capture_output=True,
                timeout=5,
            )
        except FileNotFoundError:
            raise RuntimeError(
                "xdotool not found. Install with: sudo apt install xdotool"
            )
    
    def _find_window(self) -> bool:
        """Find WoW window ID"""
        try:
            result = subprocess.run(
                ["xdotool", "search", "--name", self.window_name],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if not result.stdout.strip():
                return False

            # Filter to find window with exact name match
            # (avoids matching terminal windows that contain the name in their path)
            window_ids = result.stdout.strip().split('\n')

            for wid in window_ids:
                name_result = subprocess.run(
                    ["xdotool", "getwindowname", wid],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                window_name = name_result.stdout.strip()
                if window_name == self.window_name:
                    self._window_id = wid
                    return True

            print(f"No exact match for window: {self.window_name}")
            print(f"Found {len(window_ids)} partial matches")
            return False
        except Exception as e:
            print(f"Could not find window: {e}")
        return False
    
    def _xdotool(self, *args, use_window: bool = True):
        """
        Run xdotool command, optionally targeting WoW window.

        Args:
            *args: Command arguments
            use_window: Whether to add --window flag
        """
        cmd = ["xdotool"]
        cmd.extend(args)

        if use_window and self.use_window_focus and self._window_id:
            # For key commands, add --window
            if args[0] in ("key", "keydown", "keyup", "type"):
                cmd.extend(["--window", self._window_id])

        try:
            subprocess.run(cmd, capture_output=True, timeout=1)
        except subprocess.TimeoutExpired:
            pass
        except Exception as e:
            print(f"xdotool command failed: {e}")
    
    def _get_xkey(self, key: str) -> str:
        """Convert key name to xdotool key identifier"""
        return self.KEY_MAP.get(key.lower(), key)
    
    def press_key(self, key: str, duration: float = 0.05):
        """
        Press and release a key.
        
        Args:
            key: Key to press (e.g., 'w', 'space', 'f1')
            duration: How long to hold the key (seconds)
        """
        xkey = self._get_xkey(key)
        delay_ms = int(duration * 1000)
        self._xdotool("key", "--delay", str(delay_ms), xkey)
    
    def hold_key(self, key: str):
        """
        Hold a key down (call release_key to release).
        
        Args:
            key: Key to hold
        """
        if key not in self._held_keys:
            xkey = self._get_xkey(key)
            self._xdotool("keydown", xkey)
            self._held_keys.add(key)
    
    def release_key(self, key: str):
        """
        Release a held key.
        
        Args:
            key: Key to release
        """
        if key in self._held_keys:
            xkey = self._get_xkey(key)
            self._xdotool("keyup", xkey)
            self._held_keys.discard(key)
    
    def release_all(self):
        """Release all held keys"""
        for key in list(self._held_keys):
            self.release_key(key)
    
    def type_text(self, text: str, delay: float = 0.05):
        """
        Type a string of text.
        
        Args:
            text: Text to type
            delay: Delay between characters (seconds)
        """
        delay_ms = int(delay * 1000)
        self._xdotool("type", "--delay", str(delay_ms), text)
    
    def move_mouse_relative(self, dx: int, dy: int):
        """
        Move mouse relative to current position.

        Args:
            dx: Horizontal movement (positive = right)
            dy: Vertical movement (positive = down)
        """
        self._xdotool("mousemove_relative", "--", str(dx), str(dy), use_window=False)
    
    def move_mouse_absolute(self, x: int, y: int):
        """
        Move mouse to absolute position within window.

        Args:
            x: X coordinate
            y: Y coordinate
        """
        if self._window_id:
            self._xdotool(
                "mousemove", "--window", self._window_id,
                str(x), str(y),
                use_window=False
            )
        else:
            self._xdotool("mousemove", str(x), str(y), use_window=False)
    
    def click(self, button: int = MouseButton.LEFT):
        """
        Click a mouse button.

        Args:
            button: Mouse button (1=left, 2=middle, 3=right)
        """
        self._xdotool("click", str(button), use_window=False)
    
    def mouse_down(self, button: int = MouseButton.LEFT):
        """
        Press and hold a mouse button.

        Args:
            button: Mouse button
        """
        self._xdotool("mousedown", str(button), use_window=False)

    def mouse_up(self, button: int = MouseButton.LEFT):
        """
        Release a mouse button.

        Args:
            button: Mouse button
        """
        self._xdotool("mouseup", str(button), use_window=False)
    
    def right_click_drag(self, dx: int, dy: int, duration: float = 0.02):
        """
        Hold right-click and drag (WoW camera control).
        
        This is the standard way to rotate the camera in WoW:
        hold right mouse button and move mouse.
        
        Args:
            dx: Horizontal movement (positive = rotate right)
            dy: Vertical movement (positive = look down)
            duration: Time to hold between press and move
        """
        self.mouse_down(MouseButton.RIGHT)
        time.sleep(duration)
        self.move_mouse_relative(dx, dy)
        time.sleep(duration)
        self.mouse_up(MouseButton.RIGHT)
    
    def focus_window(self):
        """Bring WoW window to focus"""
        if self._window_id:
            subprocess.run(
                ["xdotool", "windowactivate", self._window_id],
                capture_output=True,
            )

    def send_key_combo(self, *keys: str):
        """
        Send a key combination (e.g., ctrl+shift+1).
        
        Args:
            *keys: Keys to press simultaneously
        """
        combo = "+".join(self._get_xkey(k) for k in keys)
        self._xdotool("key", combo)
    
    def get_held_keys(self) -> Set[str]:
        """Get set of currently held keys"""
        return self._held_keys.copy()


class EvdevInputInjector:
    """
    Lower-latency input injection using uinput/evdev.
    Requires root or uinput group membership.
    Creates virtual input devices that send events directly.
    
    This bypasses the X server for potentially lower latency,
    but requires additional setup:
    
    1. Add user to input group: sudo usermod -a -G input $USER
    2. Create udev rule for uinput access:
       echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | \\
           sudo tee /etc/udev/rules.d/99-uinput.rules
    3. Reload rules: sudo udevadm control --reload-rules
    4. Log out and back in
    """
    
    def __init__(self):
        """Initialize evdev input injector"""
        try:
            import evdev
            from evdev import UInput, ecodes as e
            
            self._evdev = evdev
            self._e = e
            
            # Create virtual keyboard
            self._keyboard = UInput(
                {e.EV_KEY: list(range(e.KEY_ESC, e.KEY_MICMUTE + 1))},
                name="WoWGym Virtual Keyboard"
            )
            
            # Create virtual mouse
            self._mouse = UInput(
                {
                    e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE],
                    e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL],
                },
                name="WoWGym Virtual Mouse"
            )
            
            self._available = True
            self._held_keys: Set[int] = set()
            
        except ImportError:
            print("evdev not available. Install with: pip install evdev")
            self._available = False
        except PermissionError:
            print("Permission denied for uinput. See class docstring for setup.")
            self._available = False
    
    def is_available(self) -> bool:
        """Check if evdev injection is available"""
        return self._available
    
    def _key_code(self, key: str) -> int:
        """Convert key name to evdev key code"""
        # This is a simplified mapping
        key_codes = {
            'w': self._e.KEY_W, 's': self._e.KEY_S,
            'a': self._e.KEY_A, 'd': self._e.KEY_D,
            'q': self._e.KEY_Q, 'e': self._e.KEY_E,
            '1': self._e.KEY_1, '2': self._e.KEY_2,
            '3': self._e.KEY_3, '4': self._e.KEY_4,
            '5': self._e.KEY_5, '6': self._e.KEY_6,
            '7': self._e.KEY_7, '8': self._e.KEY_8,
            '9': self._e.KEY_9, '0': self._e.KEY_0,
            'space': self._e.KEY_SPACE,
            'tab': self._e.KEY_TAB,
        }
        return key_codes.get(key.lower(), self._e.KEY_SPACE)
    
    def press_key(self, key: str, duration: float = 0.05):
        """Press and release a key"""
        if not self._available:
            return
        
        code = self._key_code(key)
        self._keyboard.write(self._e.EV_KEY, code, 1)  # Press
        self._keyboard.syn()
        time.sleep(duration)
        self._keyboard.write(self._e.EV_KEY, code, 0)  # Release
        self._keyboard.syn()
    
    def hold_key(self, key: str):
        """Hold a key down"""
        if not self._available:
            return
        
        code = self._key_code(key)
        if code not in self._held_keys:
            self._keyboard.write(self._e.EV_KEY, code, 1)
            self._keyboard.syn()
            self._held_keys.add(code)
    
    def release_key(self, key: str):
        """Release a held key"""
        if not self._available:
            return
        
        code = self._key_code(key)
        if code in self._held_keys:
            self._keyboard.write(self._e.EV_KEY, code, 0)
            self._keyboard.syn()
            self._held_keys.discard(code)
    
    def release_all(self):
        """Release all held keys"""
        if not self._available:
            return
        
        for code in list(self._held_keys):
            self._keyboard.write(self._e.EV_KEY, code, 0)
        self._keyboard.syn()
        self._held_keys.clear()
    
    def move_mouse_relative(self, dx: int, dy: int):
        """Move mouse relative to current position"""
        if not self._available:
            return
        
        self._mouse.write(self._e.EV_REL, self._e.REL_X, dx)
        self._mouse.write(self._e.EV_REL, self._e.REL_Y, dy)
        self._mouse.syn()
    
    def mouse_down(self, button: int = 1):
        """Press mouse button"""
        if not self._available:
            return
        
        btn = {1: self._e.BTN_LEFT, 2: self._e.BTN_MIDDLE, 3: self._e.BTN_RIGHT}
        self._mouse.write(self._e.EV_KEY, btn.get(button, self._e.BTN_LEFT), 1)
        self._mouse.syn()
    
    def mouse_up(self, button: int = 1):
        """Release mouse button"""
        if not self._available:
            return
        
        btn = {1: self._e.BTN_LEFT, 2: self._e.BTN_MIDDLE, 3: self._e.BTN_RIGHT}
        self._mouse.write(self._e.EV_KEY, btn.get(button, self._e.BTN_LEFT), 0)
        self._mouse.syn()
    
    def right_click_drag(self, dx: int, dy: int, duration: float = 0.02):
        """Hold right-click and drag for camera control"""
        self.mouse_down(3)
        time.sleep(duration)
        self.move_mouse_relative(dx, dy)
        time.sleep(duration)
        self.mouse_up(3)
    
    def close(self):
        """Clean up virtual devices"""
        if self._available:
            self.release_all()
            self._keyboard.close()
            self._mouse.close()


def test_input_injector():
    """Test input injection functionality"""
    print("Testing input injection...")
    print("Make sure WoW is running and visible!")
    print()
    
    injector = LinuxInputInjector(window_name="World of Warcraft")
    
    if injector._window_id:
        print(f"Found window: {injector._window_id}")
    else:
        print("Window not found. Tests will run anyway.")
    
    print("Testing key press in 3 seconds...")
    time.sleep(3)
    
    # Test single key press
    print("Pressing 'w' briefly...")
    injector.press_key("w")
    time.sleep(1)
    

    # Test key hold
    print("Holding 'w' for 1 second...")
    injector.hold_key("w")
    time.sleep(1)
    injector.release_key("w")
    
    # Test mouse movement
    print("Testing camera movement...")
    injector.right_click_drag(100, 0)  # Pan right
    time.sleep(1)
    injector.right_click_drag(-100, 0)  # Pan left
    
    time.sleep(1)
    injector.right_click_drag(500, 0)  # Pan right
    time.sleep(1)
    injector.right_click_drag(-500, 0)  # Pan left

    # Test spell key
    print("Pressing '3' briefly...")
    injector.press_key("3")
    time.sleep(1)
    
    print("Pressing '3' briefly...")
    injector.press_key("3")
    time.sleep(1)
    
    print("Input test complete!")


if __name__ == "__main__":
    test_input_injector()
