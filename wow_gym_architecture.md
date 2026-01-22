# WoWGym: OpenAI Gym Environment for World of Warcraft

## Architecture Design Document

**Target Client**: WotLK 3.3.5a (AzerothCore)  
**Platform**: Linux (with Wine) or Windows  
**Goal**: Train RL, BC, and VLM agents for PVE gameplay

---

## 1. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         WoWGym Environment (Python)                      │
│  ┌──────────────┐  ┌──────────────────┐  ┌───────────────────────────┐  │
│  │ Action Space │  │ Observation Space │  │ Reward/Episode Manager   │  │
│  │  (Hybrid)    │  │  (Dict: img+state)│  │ (task-specific rewards)  │  │
│  └──────┬───────┘  └────────┬─────────┘  └───────────────────────────┘  │
│         │                   │                                            │
│  ┌──────▼───────────────────▼─────────────────────────────────────────┐ │
│  │                    Communication Layer                              │ │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌────────────┐ │ │
│  │  │Input Inject │  │Screen Grab  │  │Memory Reader│  │Addon Bridge│ │ │
│  │  └─────────────┘  └─────────────┘  └─────────────┘  └────────────┘ │ │
│  └────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
          ┌─────────────┐  ┌──────────────┐  ┌─────────────────┐
          │  WoW Client │  │  Lua Addon   │  │ AzerothCore     │
          │  (wow.exe)  │  │ (state ext.) │  │ Server          │
          │             │◄─┤              │  │ ┌─────────────┐ │
          │  DirectX 9  │  │ WoWGymAddon  │  │ │ authserver  │ │
          │  Game Loop  │  │              │  │ │ worldserver │ │
          └─────────────┘  └──────────────┘  │ │ [GM cmds]   │ │
                                             │ └─────────────┘ │
                                             └─────────────────┘
```

---

## 2. Observation System

### 2.1 Visual Observations (Screen Capture)

**Option A: High-Level Screenshot (Recommended Start)**
```python
# Using mss for cross-platform, fast capture
import mss
import numpy as np

class ScreenCapture:
    def __init__(self, region=None):
        self.sct = mss.mss()
        self.region = region or {"top": 0, "left": 0, "width": 1920, "height": 1080}
    
    def grab(self) -> np.ndarray:
        img = self.sct.grab(self.region)
        return np.array(img)[:, :, :3]  # RGB, drop alpha
```

**Option B: DirectX Hook (Advanced, Lower Latency)**
- Use `dxcam` (Windows) for GPU-accelerated capture
- Hook into D3D9 present calls for frame-perfect capture
- ~240+ FPS capture possible vs ~30-60 with mss

```python
# dxcam example (Windows only)
import dxcam

class DXScreenCapture:
    def __init__(self, target_fps=60):
        self.camera = dxcam.create(output_idx=0, output_color="RGB")
        self.camera.start(target_fps=target_fps)
    
    def grab(self) -> np.ndarray:
        return self.camera.get_latest_frame()
```

**Linux Consideration**: If running WoW via Wine/Proton, use `mss` or X11 capture. DXVK translates D3D9→Vulkan, making DirectX hooks impractical.

### 2.2 Structured Game State

This is the critical differentiator from pure vision-based approaches. You have **three extraction methods**:

#### Method 1: Memory Reading (Fastest, Most Reliable)

WotLK 3.3.5a has well-documented memory structures. Use `pymem` (Windows) or `/proc/[pid]/mem` (Linux+Wine).

```python
# Simplified memory reader structure
import pymem

class WoWMemoryReader:
    # WotLK 3.3.5a (12340) known offsets - VERIFY FOR YOUR BUILD
    OFFSETS = {
        "player_base": 0x00CF7C00,
        "player_guid": 0x00CA1238,
        "target_guid": 0x00BD07B0,
        "camera_ptr": 0x00B7436C,
        "object_manager": 0x00BD07A8,
    }
    
    UNIT_FIELDS = {
        "health": 0x58,
        "max_health": 0x70,
        "mana": 0x5C,
        "max_mana": 0x74,
        "level": 0xD8,
        "position_x": 0x9B8,
        "position_y": 0x9BC,
        "position_z": 0x9C0,
        "rotation": 0x9C4,
    }
    
    def __init__(self):
        self.pm = pymem.Pymem("wow.exe")
        self.base = self.pm.base_address
    
    def get_player_state(self) -> dict:
        player_ptr = self.pm.read_uint(self.base + self.OFFSETS["player_base"])
        return {
            "health": self.pm.read_uint(player_ptr + self.UNIT_FIELDS["health"]),
            "max_health": self.pm.read_uint(player_ptr + self.UNIT_FIELDS["max_health"]),
            "mana": self.pm.read_uint(player_ptr + self.UNIT_FIELDS["mana"]),
            "position": (
                self.pm.read_float(player_ptr + self.UNIT_FIELDS["position_x"]),
                self.pm.read_float(player_ptr + self.UNIT_FIELDS["position_y"]),
                self.pm.read_float(player_ptr + self.UNIT_FIELDS["position_z"]),
            ),
            "rotation": self.pm.read_float(player_ptr + self.UNIT_FIELDS["rotation"]),
        }
    
    def get_nearby_units(self, max_distance=50) -> list:
        """Iterate object manager to find nearby NPCs/enemies"""
        # Implementation involves walking the object linked list
        pass
```

**Important**: Memory offsets vary by exact client build. You'll need to verify these for your specific wow.exe. Tools like Cheat Engine can help find patterns.

#### Method 2: Lua Addon with Screen Encoding (Clever Workaround)

WoW addons cannot write files in real-time, but they CAN render frames. Encode state as colored pixels!

```lua
-- WoWGymAddon/WoWGymAddon.lua
local frame = CreateFrame("Frame", "WoWGymStateFrame", UIParent)
frame:SetSize(64, 64)  -- 64x64 = 4096 values we can encode
frame:SetPoint("TOPLEFT", 0, 0)

local pixels = {}
for i = 1, 64 do
    pixels[i] = {}
    for j = 1, 64 do
        local tex = frame:CreateTexture(nil, "BACKGROUND")
        tex:SetSize(1, 1)
        tex:SetPoint("TOPLEFT", i-1, -(j-1))
        tex:SetColorTexture(0, 0, 0, 1)
        pixels[i][j] = tex
    end
end

local function EncodeFloat(value, min, max, row, col)
    -- Normalize to 0-1, then encode as RGB
    local normalized = (value - min) / (max - min)
    normalized = math.max(0, math.min(1, normalized))
    
    -- 24-bit precision across RGB channels
    local r = math.floor(normalized * 255) / 255
    local g = math.floor((normalized * 255 - math.floor(normalized * 255)) * 255) / 255
    pixels[row][col]:SetColorTexture(r, g, 0, 1)
end

local function UpdateState()
    local hp = UnitHealth("player")
    local maxHp = UnitHealthMax("player")
    local mana = UnitPower("player")
    local maxMana = UnitPowerMax("player")
    local x, y = GetPlayerMapPosition("player")
    local facing = GetPlayerFacing()
    local inCombat = UnitAffectingCombat("player") and 1 or 0
    
    -- Target info
    local targetExists = UnitExists("target") and 1 or 0
    local targetHp = UnitHealth("target") or 0
    local targetMaxHp = UnitHealthMax("target") or 1
    local targetHostile = UnitCanAttack("player", "target") and 1 or 0
    
    -- Encode into pixel grid
    EncodeFloat(hp, 0, maxHp, 1, 1)
    EncodeFloat(mana, 0, maxMana, 1, 2)
    EncodeFloat(x, 0, 1, 1, 3)
    EncodeFloat(y, 0, 1, 1, 4)
    EncodeFloat(facing, 0, 2*math.pi, 1, 5)
    EncodeFloat(inCombat, 0, 1, 1, 6)
    EncodeFloat(targetExists, 0, 1, 1, 7)
    EncodeFloat(targetHp / targetMaxHp, 0, 1, 1, 8)
    EncodeFloat(targetHostile, 0, 1, 1, 9)
    
    -- Nearby enemies (rows 2-10)
    -- Spell cooldowns (rows 11-20)
    -- Buff/debuff info (rows 21-30)
    -- etc.
end

frame:SetScript("OnUpdate", function(self, elapsed)
    self.elapsed = (self.elapsed or 0) + elapsed
    if self.elapsed > 0.033 then  -- ~30 Hz
        UpdateState()
        self.elapsed = 0
    end
end)
```

Python decoder:
```python
def decode_addon_pixels(screenshot, region=(0, 0, 64, 64)):
    """Extract encoded state from addon pixel grid"""
    pixels = screenshot[region[1]:region[3], region[0]:region[2]]
    
    state = {}
    # Decode row 1
    state["health_pct"] = decode_float(pixels[0, 0])
    state["mana_pct"] = decode_float(pixels[0, 1])
    # ... etc
    return state

def decode_float(pixel):
    """Decode RGB back to float"""
    r, g, b = pixel[0] / 255, pixel[1] / 255, pixel[2] / 255
    return r + g / 255
```

#### Method 3: Server-Side Scripting (AzerothCore Lua/C++)

Your AzerothCore server can expose state via custom scripts:

```cpp
// src/server/scripts/Custom/WoWGymBridge.cpp
class WoWGymWorldScript : public WorldScript {
public:
    WoWGymWorldScript() : WorldScript("WoWGymBridge") {}
    
    void OnUpdate(uint32 diff) override {
        // Write player states to shared memory or socket
        // Update every tick (~50ms)
    }
};
```

Or use Eluna (Lua scripting for AzerothCore):
```lua
-- scripts/wowgym_bridge.lua
local function DumpPlayerState(event, player)
    local state = {
        guid = player:GetGUID(),
        x = player:GetX(),
        y = player:GetY(),
        z = player:GetZ(),
        health = player:GetHealth(),
        -- ... etc
    }
    -- Write to file or send via socket
end

RegisterPlayerEvent(PLAYER_EVENT_ON_UPDATE, DumpPlayerState)
```

### 2.3 Observation Space Definition

```python
from gymnasium import spaces
import numpy as np

observation_space = spaces.Dict({
    # Visual: Resized game screen (224x224 for VLM compatibility, or 84x84 for classic RL)
    "screen": spaces.Box(low=0, high=255, shape=(224, 224, 3), dtype=np.uint8),
    
    # Player state
    "player": spaces.Dict({
        "health_pct": spaces.Box(0, 1, shape=(1,), dtype=np.float32),
        "mana_pct": spaces.Box(0, 1, shape=(1,), dtype=np.float32),
        "position": spaces.Box(-20000, 20000, shape=(3,), dtype=np.float32),  # x, y, z
        "rotation": spaces.Box(0, 2*np.pi, shape=(1,), dtype=np.float32),
        "in_combat": spaces.Discrete(2),
        "is_casting": spaces.Discrete(2),
        "is_moving": spaces.Discrete(2),
    }),
    
    # Target state
    "target": spaces.Dict({
        "exists": spaces.Discrete(2),
        "health_pct": spaces.Box(0, 1, shape=(1,), dtype=np.float32),
        "distance": spaces.Box(0, 100, shape=(1,), dtype=np.float32),
        "is_hostile": spaces.Discrete(2),
        "level_diff": spaces.Box(-100, 100, shape=(1,), dtype=np.float32),  # relative to player
    }),
    
    # Nearby units (fixed-size array, sorted by distance)
    "nearby_units": spaces.Box(
        low=-1,  # -1 indicates empty slot
        high=1,
        shape=(20, 8),  # 20 units, 8 features each: [exists, x, y, z, health%, hostile, npc_type, distance]
        dtype=np.float32
    ),
    
    # Action bar / spell availability (assuming 12 action slots)
    "spell_ready": spaces.MultiBinary(12),  # 1 if spell off cooldown, 0 if not
    "spell_in_range": spaces.MultiBinary(12),  # 1 if target in range for spell
    
    # Buffs/Debuffs (simplified: presence of key buffs)
    "buffs": spaces.MultiBinary(20),
    "debuffs": spaces.MultiBinary(20),
})
```

---

## 3. Action System

### 3.1 Input Injection Methods

**Method A: OS-Level Input (pynput/pyautogui)**

Works universally but requires game window focus.

```python
from pynput.keyboard import Key, Controller as KeyController
from pynput.mouse import Button, Controller as MouseController
import time

class InputInjector:
    def __init__(self):
        self.keyboard = KeyController()
        self.mouse = MouseController()
        self.held_keys = set()
    
    def press_key(self, key: str, duration: float = 0.05):
        """Press and release a key"""
        self.keyboard.press(key)
        time.sleep(duration)
        self.keyboard.release(key)
    
    def hold_key(self, key: str):
        """Hold a key (for movement)"""
        if key not in self.held_keys:
            self.keyboard.press(key)
            self.held_keys.add(key)
    
    def release_key(self, key: str):
        """Release a held key"""
        if key in self.held_keys:
            self.keyboard.release(key)
            self.held_keys.discard(key)
    
    def release_all(self):
        """Release all held keys"""
        for key in list(self.held_keys):
            self.release_key(key)
    
    def move_mouse(self, dx: int, dy: int):
        """Relative mouse movement (for camera)"""
        self.mouse.move(dx, dy)
    
    def click(self, button: str = "left"):
        """Mouse click"""
        btn = Button.left if button == "left" else Button.right
        self.mouse.click(btn)
    
    def right_click_hold_move(self, dx: int, dy: int):
        """Hold right-click and drag (WoW camera control)"""
        self.mouse.press(Button.right)
        self.mouse.move(dx, dy)
        self.mouse.release(Button.right)
```

**Method B: Window Messages (Windows-specific)**

Send input directly to wow.exe without needing focus:

```python
import win32gui
import win32api
import win32con

class DirectInputInjector:
    def __init__(self):
        self.hwnd = win32gui.FindWindow(None, "World of Warcraft")
    
    def send_key(self, vk_code: int, press: bool = True):
        msg = win32con.WM_KEYDOWN if press else win32con.WM_KEYUP
        win32api.PostMessage(self.hwnd, msg, vk_code, 0)
    
    def send_mouse_move(self, x: int, y: int):
        lParam = win32api.MAKELONG(x, y)
        win32api.PostMessage(self.hwnd, win32con.WM_MOUSEMOVE, 0, lParam)
```

**Method C: Memory Injection (Most Direct)**

Write movement/action commands directly to game memory:

```python
class MemoryInputInjector:
    """Inject inputs by writing to game memory structures"""
    
    # WotLK click-to-move / action execution addresses
    CTM_BASE = 0x00CA11D8
    ACTION_BAR_EXEC = 0x00481420
    
    def __init__(self, pm: pymem.Pymem):
        self.pm = pm
    
    def click_to_move(self, x: float, y: float, z: float):
        """Write coordinates to click-to-move structure"""
        # This bypasses input entirely - character moves directly
        pass
    
    def execute_action_slot(self, slot: int):
        """Call the action bar execution function"""
        # Requires code injection / function calling
        pass
```

### 3.2 Action Space Definition

I recommend a **hybrid action space** that mirrors how humans play:

```python
from gymnasium import spaces

# Option 1: Discrete action space (simpler, good for initial experiments)
# Total: 4 movement + 12 spells + 4 camera + 2 target + 1 jump + 1 noop = 24 actions
discrete_action_space = spaces.Discrete(24)

ACTION_MAP = {
    0: "noop",
    1: "move_forward",
    2: "move_backward",
    3: "strafe_left",
    4: "strafe_right",
    5: "spell_1",  # Action bar slot 1
    6: "spell_2",
    7: "spell_3",
    8: "spell_4",
    9: "spell_5",
    10: "spell_6",
    11: "spell_7",
    12: "spell_8",
    13: "spell_9",
    14: "spell_10",
    15: "spell_11",
    16: "spell_12",
    17: "camera_left",
    18: "camera_right",
    19: "camera_up",
    20: "camera_down",
    21: "target_nearest_enemy",
    22: "target_next",
    23: "jump",
}

# Option 2: Multi-discrete (allows simultaneous actions)
multi_discrete_action_space = spaces.MultiDiscrete([
    3,   # Movement forward/back: 0=none, 1=forward, 2=backward
    3,   # Movement strafe: 0=none, 1=left, 2=right
    13,  # Spell: 0=none, 1-12=spell slot
    5,   # Camera horizontal: 0=none, 1-2=left(slow/fast), 3-4=right(slow/fast)
    3,   # Camera vertical: 0=none, 1=up, 2=down
    3,   # Targeting: 0=none, 1=nearest enemy, 2=cycle
    2,   # Jump: 0=no, 1=yes
])

# Option 3: Dict space with continuous camera (most expressive)
hybrid_action_space = spaces.Dict({
    "movement": spaces.MultiDiscrete([3, 3]),  # [forward/back, strafe]
    "spell": spaces.Discrete(13),  # 0=none, 1-12=spell
    "camera": spaces.Box(low=-1, high=1, shape=(2,), dtype=np.float32),  # [yaw, pitch]
    "target": spaces.Discrete(3),  # 0=none, 1=nearest, 2=cycle
    "jump": spaces.Discrete(2),
})
```

### 3.3 Action Executor

```python
class ActionExecutor:
    MOVEMENT_KEYS = {
        "forward": "w",
        "backward": "s",
        "strafe_left": "q",
        "strafe_right": "e",
    }
    
    SPELL_KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "="]
    
    def __init__(self, input_injector: InputInjector):
        self.input = input_injector
        self.current_movement = set()
    
    def execute(self, action: dict):
        """Execute a hybrid action"""
        # Movement
        self._handle_movement(action["movement"])
        
        # Spell
        if action["spell"] > 0:
            self.input.press_key(self.SPELL_KEYS[action["spell"] - 1])
        
        # Camera
        if abs(action["camera"][0]) > 0.1 or abs(action["camera"][1]) > 0.1:
            dx = int(action["camera"][0] * 50)  # Scale to pixels
            dy = int(action["camera"][1] * 30)
            self.input.right_click_hold_move(dx, dy)
        
        # Targeting
        if action["target"] == 1:
            self.input.press_key("tab")  # Assuming tab = target nearest
        elif action["target"] == 2:
            self.input.press_key("tab")  # Could differentiate
        
        # Jump
        if action["jump"] == 1:
            self.input.press_key("space")
    
    def _handle_movement(self, movement):
        """Handle continuous movement with key holds"""
        # movement[0]: 0=none, 1=forward, 2=backward
        # movement[1]: 0=none, 1=left, 2=right
        
        desired = set()
        if movement[0] == 1:
            desired.add("forward")
        elif movement[0] == 2:
            desired.add("backward")
        if movement[1] == 1:
            desired.add("strafe_left")
        elif movement[1] == 2:
            desired.add("strafe_right")
        
        # Release keys no longer needed
        for key in self.current_movement - desired:
            self.input.release_key(self.MOVEMENT_KEYS[key])
        
        # Press new keys
        for key in desired - self.current_movement:
            self.input.hold_key(self.MOVEMENT_KEYS[key])
        
        self.current_movement = desired
```

---

## 4. Episode Management & Rewards

### 4.1 Episode Reset Strategies

Since you control the server, you have powerful reset options:

```python
class EpisodeManager:
    def __init__(self, server_rcon=None, memory_reader=None):
        self.rcon = server_rcon  # Remote console connection to worldserver
        self.memory = memory_reader
    
    def reset_to_location(self, x: float, y: float, z: float, map_id: int):
        """Teleport player to specific location via GM command"""
        # Method 1: RCON/console command
        self.rcon.send(f".tele coordinates {map_id} {x} {y} {z}")
        
        # Method 2: Memory write (instant, no command lag)
        # self.memory.write_position(x, y, z)
    
    def reset_health_mana(self):
        """Full heal and restore mana"""
        self.rcon.send(".die")  # Kill to reset
        self.rcon.send(".revive")  # Revive at full
        # Or: .modify hp 100000 / .modify mana 100000
    
    def reset_cooldowns(self):
        """Reset all spell cooldowns"""
        self.rcon.send(".cooldown")
    
    def spawn_enemy(self, npc_id: int, x: float, y: float, z: float):
        """Spawn training enemy"""
        self.rcon.send(f".npc add temp {npc_id}")
    
    def clear_area(self):
        """Remove all temp NPCs"""
        self.rcon.send(".npc delete all temp")
    
    def create_training_scenario(self, scenario: str):
        """Setup predefined training scenarios"""
        scenarios = {
            "single_target_dummy": lambda: self.spawn_enemy(31146, *self.get_player_pos()),
            "multi_target_pack": lambda: [self.spawn_enemy(31146, x, y, z) for x,y,z in self._pack_positions()],
            "dungeon_pull": lambda: self._setup_dungeon_pull(),
        }
        scenarios[scenario]()
```

### 4.2 Reward Functions

```python
class RewardCalculator:
    def __init__(self):
        self.prev_state = None
    
    def compute_reward(self, state: dict, action: dict, next_state: dict, task: str) -> float:
        """Compute task-specific reward"""
        reward_funcs = {
            "combat_dummy": self._combat_dummy_reward,
            "navigation": self._navigation_reward,
            "dungeon": self._dungeon_reward,
            "leveling": self._leveling_reward,
        }
        return reward_funcs[task](state, action, next_state)
    
    def _combat_dummy_reward(self, state, action, next_state) -> float:
        """Reward for fighting training dummies"""
        reward = 0.0
        
        # Reward for dealing damage (target HP decreased)
        if state["target"]["exists"] and next_state["target"]["exists"]:
            hp_diff = state["target"]["health_pct"] - next_state["target"]["health_pct"]
            reward += hp_diff * 10  # Scale appropriately
        
        # Penalty for taking damage
        player_hp_diff = state["player"]["health_pct"] - next_state["player"]["health_pct"]
        reward -= player_hp_diff * 5
        
        # Penalty for death
        if next_state["player"]["health_pct"] <= 0:
            reward -= 100
        
        # Small penalty for no action (encourage activity)
        if action["spell"] == 0 and action["movement"] == [0, 0]:
            reward -= 0.1
        
        # Reward for kill
        if state["target"]["exists"] and not next_state["target"]["exists"]:
            reward += 50
        
        return reward
    
    def _navigation_reward(self, state, action, next_state) -> float:
        """Reward for reaching waypoints"""
        # Distance-based reward
        goal = self.current_goal  # Set externally
        curr_dist = np.linalg.norm(np.array(state["player"]["position"][:2]) - goal[:2])
        next_dist = np.linalg.norm(np.array(next_state["player"]["position"][:2]) - goal[:2])
        
        reward = (curr_dist - next_dist) * 1.0  # Reward for getting closer
        
        # Bonus for reaching goal
        if next_dist < 5.0:
            reward += 100
        
        return reward
    
    def _dungeon_reward(self, state, action, next_state) -> float:
        """Complex reward for dungeon runs"""
        reward = 0.0
        
        # Combat component
        reward += self._combat_dummy_reward(state, action, next_state) * 0.5
        
        # Progress component (boss kills, trash cleared)
        # ...
        
        # Efficiency (time-based penalty)
        reward -= 0.01  # Small time penalty to encourage speed
        
        return reward
```

---

## 5. Core Gym Environment Implementation

```python
import gymnasium as gym
from gymnasium import spaces
import numpy as np
from typing import Optional, Tuple, Dict, Any
import time

class WoWGymEnv(gym.Env):
    """
    OpenAI Gym environment for World of Warcraft (WotLK 3.3.5a)
    """
    
    metadata = {"render_modes": ["human", "rgb_array"], "render_fps": 30}
    
    def __init__(
        self,
        task: str = "combat_dummy",
        screen_size: Tuple[int, int] = (224, 224),
        use_memory_reader: bool = True,
        use_addon_state: bool = True,
        frame_skip: int = 4,
        render_mode: Optional[str] = None,
    ):
        super().__init__()
        
        self.task = task
        self.screen_size = screen_size
        self.frame_skip = frame_skip
        self.render_mode = render_mode
        
        # Initialize components
        self.screen_capture = ScreenCapture()
        self.input_injector = InputInjector()
        self.action_executor = ActionExecutor(self.input_injector)
        self.reward_calculator = RewardCalculator()
        self.episode_manager = EpisodeManager()
        
        if use_memory_reader:
            self.memory_reader = WoWMemoryReader()
        else:
            self.memory_reader = None
        
        # Define spaces
        self.observation_space = self._build_observation_space()
        self.action_space = self._build_action_space()
        
        # Episode state
        self.current_step = 0
        self.max_steps = 1000
        self.prev_obs = None
    
    def _build_observation_space(self) -> spaces.Dict:
        return spaces.Dict({
            "screen": spaces.Box(
                low=0, high=255,
                shape=(self.screen_size[0], self.screen_size[1], 3),
                dtype=np.uint8
            ),
            "player": spaces.Dict({
                "health_pct": spaces.Box(0, 1, shape=(1,), dtype=np.float32),
                "mana_pct": spaces.Box(0, 1, shape=(1,), dtype=np.float32),
                "position": spaces.Box(-20000, 20000, shape=(3,), dtype=np.float32),
                "rotation": spaces.Box(0, 2*np.pi, shape=(1,), dtype=np.float32),
                "in_combat": spaces.Discrete(2),
            }),
            "target": spaces.Dict({
                "exists": spaces.Discrete(2),
                "health_pct": spaces.Box(0, 1, shape=(1,), dtype=np.float32),
                "distance": spaces.Box(0, 100, shape=(1,), dtype=np.float32),
            }),
            "spell_ready": spaces.MultiBinary(12),
        })
    
    def _build_action_space(self) -> spaces.Dict:
        return spaces.Dict({
            "movement": spaces.MultiDiscrete([3, 3]),
            "spell": spaces.Discrete(13),
            "camera": spaces.Box(low=-1, high=1, shape=(2,), dtype=np.float32),
            "target": spaces.Discrete(3),
            "jump": spaces.Discrete(2),
        })
    
    def reset(
        self,
        seed: Optional[int] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict, Dict]:
        super().reset(seed=seed)
        
        # Release all held keys
        self.action_executor.input.release_all()
        
        # Reset game state via server commands
        self.episode_manager.reset_to_location(*self._get_spawn_location())
        self.episode_manager.reset_health_mana()
        self.episode_manager.reset_cooldowns()
        
        # Setup task-specific scenario
        if self.task == "combat_dummy":
            self.episode_manager.clear_area()
            self.episode_manager.create_training_scenario("single_target_dummy")
        
        # Wait for game to settle
        time.sleep(0.5)
        
        # Get initial observation
        self.current_step = 0
        obs = self._get_observation()
        self.prev_obs = obs
        
        info = {"task": self.task}
        return obs, info
    
    def step(self, action: Dict) -> Tuple[Dict, float, bool, bool, Dict]:
        # Execute action with frame skip
        for _ in range(self.frame_skip):
            self.action_executor.execute(action)
            time.sleep(1/60)  # ~60 FPS game tick
        
        # Get new observation
        obs = self._get_observation()
        
        # Calculate reward
        reward = self.reward_calculator.compute_reward(
            self.prev_obs, action, obs, self.task
        )
        
        # Check termination conditions
        terminated = self._check_terminated(obs)
        truncated = self.current_step >= self.max_steps
        
        # Update state
        self.current_step += 1
        self.prev_obs = obs
        
        info = {
            "step": self.current_step,
            "player_hp": obs["player"]["health_pct"],
        }
        
        return obs, reward, terminated, truncated, info
    
    def _get_observation(self) -> Dict:
        """Collect observation from all sources"""
        obs = {}
        
        # Screen capture
        screen = self.screen_capture.grab()
        screen = cv2.resize(screen, self.screen_size)
        obs["screen"] = screen
        
        # Game state from memory reader
        if self.memory_reader:
            player_state = self.memory_reader.get_player_state()
            target_state = self.memory_reader.get_target_state()
            obs["player"] = {
                "health_pct": np.array([player_state["health"] / player_state["max_health"]], dtype=np.float32),
                "mana_pct": np.array([player_state["mana"] / max(1, player_state["max_mana"])], dtype=np.float32),
                "position": np.array(player_state["position"], dtype=np.float32),
                "rotation": np.array([player_state["rotation"]], dtype=np.float32),
                "in_combat": int(player_state.get("in_combat", False)),
            }
            obs["target"] = target_state
            obs["spell_ready"] = self.memory_reader.get_spell_cooldowns()
        
        return obs
    
    def _check_terminated(self, obs: Dict) -> bool:
        """Check if episode should terminate"""
        # Death
        if obs["player"]["health_pct"][0] <= 0:
            return True
        
        # Task completion
        if self.task == "combat_dummy":
            if not obs["target"]["exists"]:
                return True  # Target killed
        
        return False
    
    def _get_spawn_location(self) -> Tuple[float, float, float, int]:
        """Get spawn location for current task"""
        locations = {
            "combat_dummy": (-8826.0, 626.0, 94.0, 0),  # Stormwind
            "navigation": (-9449.0, 64.0, 56.0, 0),  # Goldshire
        }
        return locations.get(self.task, locations["combat_dummy"])
    
    def render(self):
        if self.render_mode == "rgb_array":
            return self.screen_capture.grab()
        elif self.render_mode == "human":
            # Game window is already visible
            pass
    
    def close(self):
        self.action_executor.input.release_all()
```

---

## 6. Project Structure

```
wowgym/
├── wowgym/
│   ├── __init__.py
│   ├── env.py                    # Main Gym environment
│   ├── observations/
│   │   ├── __init__.py
│   │   ├── screen_capture.py     # Screenshot utilities
│   │   ├── memory_reader.py      # WoW memory reading
│   │   └── addon_decoder.py      # Decode addon pixel data
│   ├── actions/
│   │   ├── __init__.py
│   │   ├── input_injector.py     # Keyboard/mouse injection
│   │   └── executor.py           # High-level action execution
│   ├── episode/
│   │   ├── __init__.py
│   │   ├── manager.py            # Reset, spawn, teleport
│   │   └── rewards.py            # Reward functions
│   ├── server/
│   │   ├── __init__.py
│   │   └── rcon.py               # Server communication
│   └── utils/
│       ├── __init__.py
│       ├── offsets.py            # Memory offset definitions
│       └── config.py             # Configuration
├── addon/
│   └── WoWGymAddon/
│       ├── WoWGymAddon.toc
│       └── WoWGymAddon.lua
├── scripts/
│   ├── find_offsets.py           # Tool to find memory offsets
│   └── test_connection.py        # Test all components
├── examples/
│   ├── random_agent.py
│   ├── train_ppo.py
│   └── behavior_cloning.py
├── tests/
│   └── ...
├── setup.py
└── README.md
```

---

## 7. Implementation Roadmap

### Phase 1: Foundation (Week 1-2)
- [ ] Screen capture working (mss)
- [ ] Basic input injection (pynput)
- [ ] Minimal Gym env with screen-only observation
- [ ] Test with random agent

### Phase 2: State Extraction (Week 3-4)
- [ ] Memory reader for player state
- [ ] Memory reader for target state
- [ ] OR: Lua addon with pixel encoding
- [ ] Verify state accuracy

### Phase 3: Episode Management (Week 5-6)
- [ ] Server RCON connection
- [ ] Reset via GM commands
- [ ] Spawn/despawn NPCs
- [ ] Training scenarios

### Phase 4: Reward Engineering (Week 7-8)
- [ ] Combat dummy rewards
- [ ] Navigation rewards
- [ ] Experiment with reward shaping

### Phase 5: Agent Training (Week 9+)
- [ ] Train baseline PPO agent
- [ ] Collect human demonstrations for BC
- [ ] Experiment with VLM (GPT-4V, Qwen-VL) prompting
- [ ] Hybrid approaches

---

## 8. Notes & Considerations

### Performance
- Target 30 Hz environment step rate minimum
- Screen capture is often bottleneck; consider dxcam
- Memory reading is very fast (<1ms)
- Use frame skip (4-8) to reduce step frequency

### Linux + Wine
- wow.exe runs well under Wine/Proton
- Use `mss` for screen capture (X11)
- Memory reading requires accessing Wine process memory
- Consider running in VM with GPU passthrough

### Legal
- Private server = no Blizzard ToS concerns
- Memory reading is fine for private use
- Don't distribute modified client

### Debugging
- Log all observations and actions
- Record videos of training runs
- Visualize reward curves
- Test each component independently

### Future Extensions
- Multi-agent (party play)
- PvP (against other agents or humans)
- Full dungeon/raid completion
- Natural language instruction following
