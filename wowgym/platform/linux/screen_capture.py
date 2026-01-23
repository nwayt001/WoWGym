"""
Screen capture for WoW running under Linux.

Uses mss for X11 screen capture with automatic window detection
via xdotool.
"""

import subprocess
import re
from typing import Tuple, Optional, Dict
import numpy as np

try:
    import mss
    MSS_AVAILABLE = True
except ImportError:
    MSS_AVAILABLE = False
    print("Warning: mss not installed. Run: pip install mss")

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False
    print("Warning: opencv not installed. Run: pip install opencv-python")


class LinuxScreenCapture:
    """
    Screen capture optimized for Linux + Wine WoW window.
    Uses mss for X11 capture with automatic window detection.
    
    Usage:
        capture = LinuxScreenCapture(window_name="World of Warcraft")
        frame = capture.grab()  # Returns numpy array (H, W, 3) RGB
    """
    
    def __init__(
        self,
        window_name: str = "World of Warcraft",
        target_size: Optional[Tuple[int, int]] = (224, 224),
        capture_cursor: bool = False,
    ):
        """
        Initialize screen capture.
        
        Args:
            window_name: Window title to capture (partial match)
            target_size: Size to resize captures to (H, W), None for no resize
            capture_cursor: Whether to include cursor in capture
        """
        if not MSS_AVAILABLE:
            raise ImportError("mss is required for screen capture")
        
        self.window_name = window_name
        self.target_size = target_size
        self.capture_cursor = capture_cursor
        
        self.sct = mss.mss()
        self._window_id: Optional[str] = None
        self._window_geometry: Optional[Dict] = None
        
        # Try to find window on init
        self._update_window_geometry()
    
    def _update_window_geometry(self) -> Optional[Dict]:
        """Find WoW window geometry using xdotool"""
        try:
            # Find window ID by name
            result = subprocess.run(
                ["xdotool", "search", "--name", self.window_name],
                capture_output=True,
                text=True,
                timeout=5,
            )

            if not result.stdout.strip():
                print(f"Window not found: {self.window_name}")
                return None

            # Filter to find window with exact name match
            # (avoids matching terminal windows that contain the name in their path)
            window_ids = result.stdout.strip().split('\n')
            self._window_id = None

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
                    break

            if self._window_id is None:
                print(f"No exact match for window: {self.window_name}")
                print(f"Found {len(window_ids)} partial matches")
                return None
            
            # Get window geometry
            result = subprocess.run(
                ["xdotool", "getwindowgeometry", self._window_id],
                capture_output=True,
                text=True,
                timeout=5,
            )
            
            # Parse output format:
            # Window 12345678
            #   Position: 100,200 (screen: 0)
            #   Geometry: 1920x1080
            position_match = re.search(r'Position: (\d+),(\d+)', result.stdout)
            geometry_match = re.search(r'Geometry: (\d+)x(\d+)', result.stdout)
            
            if position_match and geometry_match:
                self._window_geometry = {
                    "left": int(position_match.group(1)),
                    "top": int(position_match.group(2)),
                    "width": int(geometry_match.group(1)),
                    "height": int(geometry_match.group(2)),
                }
                return self._window_geometry
            
        except subprocess.TimeoutExpired:
            print("xdotool timed out")
        except FileNotFoundError:
            print("xdotool not found. Install with: sudo apt install xdotool")
        except Exception as e:
            print(f"Error finding window: {e}")
        
        return None
    
    def grab(self, resize: bool = True) -> np.ndarray:
        """
        Capture the WoW window.
        
        Args:
            resize: Whether to resize to target_size
        
        Returns:
            numpy array of shape (H, W, 3) in RGB format
        """
        # Update window geometry if not found
        if self._window_geometry is None:
            self._update_window_geometry()
            if self._window_geometry is None:
                raise RuntimeError(
                    f"WoW window not found. Is the game running? "
                    f"Looking for: '{self.window_name}'"
                )
        
        # Capture the window region
        img = self.sct.grab(self._window_geometry)
        
        # Convert to numpy array (mss returns BGRA)
        frame = np.array(img)
        
        # Convert BGRA to RGB
        frame = frame[:, :, :3]  # Drop alpha
        frame = frame[:, :, ::-1]  # BGR to RGB
        
        # Resize if requested
        if resize and self.target_size and CV2_AVAILABLE:
            frame = cv2.resize(
                frame,
                (self.target_size[1], self.target_size[0]),  # cv2 uses (W, H)
                interpolation=cv2.INTER_AREA,
            )
        
        return frame
    
    def get_window_size(self) -> Tuple[int, int]:
        """Get the current window size (width, height)"""
        if self._window_geometry is None:
            self._update_window_geometry()
        if self._window_geometry:
            return (
                self._window_geometry["width"],
                self._window_geometry["height"],
            )
        return (0, 0)
    
    def refresh_window(self):
        """Refresh window detection (call if window moved/resized)"""
        self._update_window_geometry()
    
    def get_fps_estimate(self, num_frames: int = 100) -> float:
        """
        Benchmark capture speed.
        
        Args:
            num_frames: Number of frames to capture for benchmark
        
        Returns:
            Estimated FPS
        """
        import time
        
        start = time.perf_counter()
        for _ in range(num_frames):
            self.grab(resize=False)
        elapsed = time.perf_counter() - start
        
        return num_frames / elapsed
    
    def __del__(self):
        """Cleanup"""
        if hasattr(self, 'sct'):
            self.sct.close()


class FullscreenCapture:
    """
    Fallback capture for fullscreen games or when window detection fails.
    Captures the entire primary monitor.
    """
    
    def __init__(
        self,
        monitor: int = 1,
        target_size: Optional[Tuple[int, int]] = (224, 224),
        crop_region: Optional[Tuple[int, int, int, int]] = None,
    ):
        """
        Initialize fullscreen capture.
        
        Args:
            monitor: Monitor index (1 = primary)
            target_size: Size to resize captures to (H, W)
            crop_region: Optional (left, top, width, height) to crop
        """
        if not MSS_AVAILABLE:
            raise ImportError("mss is required for screen capture")
        
        self.monitor = monitor
        self.target_size = target_size
        self.crop_region = crop_region
        self.sct = mss.mss()
    
    def grab(self, resize: bool = True) -> np.ndarray:
        """Capture the screen"""
        if self.crop_region:
            region = {
                "left": self.crop_region[0],
                "top": self.crop_region[1],
                "width": self.crop_region[2],
                "height": self.crop_region[3],
            }
        else:
            region = self.sct.monitors[self.monitor]
        
        img = self.sct.grab(region)
        frame = np.array(img)[:, :, :3][:, :, ::-1]  # BGRA -> RGB
        
        if resize and self.target_size and CV2_AVAILABLE:
            frame = cv2.resize(
                frame,
                (self.target_size[1], self.target_size[0]),
                interpolation=cv2.INTER_AREA,
            )
        
        return frame


def test_screen_capture():
    """Test screen capture functionality"""
    print("Testing screen capture...")
    
    try:
        capture = LinuxScreenCapture(window_name="World of Warcraft", target_size=(1080, 1920))
        print(f"Window geometry: {capture._window_geometry}")
        
        frame = capture.grab()
        print(f"Captured frame shape: {frame.shape}")
        print(f"Frame dtype: {frame.dtype}")
        print(f"Frame range: [{frame.min()}, {frame.max()}]")
        
        fps = capture.get_fps_estimate(50)
        print(f"Estimated FPS: {fps:.1f}")
        
        # Save test image
        if CV2_AVAILABLE:
            import os
            screenshot_dir = os.path.join(os.path.dirname(__file__), "..", "..", "..", "screenshots")
            os.makedirs(screenshot_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshot_dir, "wow_capture_test.png")
            cv2.imwrite(screenshot_path, frame[:, :, ::-1])  # RGB to BGR
            print(f"Saved test capture to {screenshot_path}")
        
        return True
        
    except Exception as e:
        print(f"Screen capture test failed: {e}")
        return False


if __name__ == "__main__":
    test_screen_capture()
