"""
WoWGym: OpenAI Gym Environment for World of Warcraft
=====================================================

A reinforcement learning benchmark environment for WoW (WotLK 3.3.5a).
Designed for use with AzerothCore private servers on Linux+Wine.

Author: Nicholas
License: MIT
"""

import gymnasium as gym
from gymnasium import spaces
import numpy as np
from typing import Optional, Tuple, Dict, Any, List
import time
import cv2

from wowgym.platform.linux.screen_capture import LinuxScreenCapture
from wowgym.platform.linux.input_injector import LinuxInputInjector
from wowgym.platform.linux.memory_reader import LinuxWineMemoryReader
from wowgym.utils.config import WoWGymConfig


class WoWGymEnv(gym.Env):
    """
    World of Warcraft Gym Environment
    
    Observation Space (Dict):
        - screen: RGB image of game screen (H, W, 3)
        - player: Dict with health_pct, mana_pct, position, rotation, in_combat
        - target: Dict with exists, health_pct, distance, is_hostile
        - spell_ready: MultiBinary indicating spell availability
        - nearby_units: Array of nearby unit features
    
    Action Space (Dict):
        - movement: MultiDiscrete([3, 3]) for forward/back and strafe
        - spell: Discrete(13) for action bar slots 0=none, 1-12=spell
        - camera: Box(-1, 1, (2,)) for yaw/pitch
        - target: Discrete(3) for targeting commands
        - jump: Discrete(2)
    
    Example:
        >>> import gymnasium as gym
        >>> import wowgym
        >>> env = gym.make("WoWGym-v0", task="static_target_dummy")
        >>> obs, info = env.reset()
        >>> action = env.action_space.sample()
        >>> obs, reward, terminated, truncated, info = env.step(action)
    """
    
    metadata = {
        "render_modes": ["human", "rgb_array"],
        "render_fps": 30,
    }
    
    def __init__(
        self,
        task: str = "static_target_dummy",
        screen_size: Tuple[int, int] = (224, 224),
        use_memory_reader: bool = True,
        use_addon_state: bool = False,
        frame_skip: int = 4,
        render_mode: Optional[str] = None,
        config: Optional[WoWGymConfig] = None,
    ):
        """
        Initialize WoWGym environment.
        
        Args:
            task: Name of the task to run (see wowgym.tasks)
            screen_size: Size to resize screen captures to (H, W)
            use_memory_reader: Whether to use memory reading for state
            use_addon_state: Whether to use Lua addon for additional state
            frame_skip: Number of frames to skip between agent steps
            render_mode: "human" or "rgb_array"
            config: Optional configuration object
        """
        super().__init__()
        
        self.task = task
        self.screen_size = screen_size
        self.frame_skip = frame_skip
        self.render_mode = render_mode
        self.config = config or WoWGymConfig()
        
        # Initialize platform components
        self._init_screen_capture()
        self._init_input_injector()
        
        if use_memory_reader:
            self._init_memory_reader()
        else:
            self.memory_reader = None
        
        self.use_addon_state = use_addon_state
        
        # Define observation and action spaces
        self.observation_space = self._build_observation_space()
        self.action_space = self._build_action_space()
        
        # Episode state
        self.current_step = 0
        self.max_steps = 1000
        self.episode_reward = 0.0
        self._prev_obs = None
        
        # Movement key state tracking
        self._held_keys = set()
    
    def _init_screen_capture(self):
        """Initialize screen capture component"""
        self.screen_capture = LinuxScreenCapture(
            window_name="World of Warcraft",
            target_size=self.screen_size,
        )
    
    def _init_input_injector(self):
        """Initialize input injection component"""
        self.input_injector = LinuxInputInjector(
            window_name="World of Warcraft"
        )
    
    def _init_memory_reader(self):
        """Initialize memory reader component"""
        try:
            self.memory_reader = LinuxWineMemoryReader()
        except Exception as e:
            print(f"Warning: Could not initialize memory reader: {e}")
            print("Falling back to screen-only observations")
            self.memory_reader = None
    
    def _build_observation_space(self) -> spaces.Dict:
        """Build the observation space"""
        obs_dict = {
            # Visual observation
            "screen": spaces.Box(
                low=0,
                high=255,
                shape=(self.screen_size[0], self.screen_size[1], 3),
                dtype=np.uint8,
            ),
        }
        
        # Structured state (if memory reader available)
        if self.memory_reader is not None:
            obs_dict.update({
                "player": spaces.Dict({
                    "health_pct": spaces.Box(0, 1, shape=(1,), dtype=np.float32),
                    "mana_pct": spaces.Box(0, 1, shape=(1,), dtype=np.float32),
                    "position": spaces.Box(-50000, 50000, shape=(3,), dtype=np.float32),
                    "rotation": spaces.Box(0, 2*np.pi, shape=(1,), dtype=np.float32),
                    "in_combat": spaces.Discrete(2),
                    "is_moving": spaces.Discrete(2),
                }),
                "target": spaces.Dict({
                    "exists": spaces.Discrete(2),
                    "health_pct": spaces.Box(0, 1, shape=(1,), dtype=np.float32),
                    "distance": spaces.Box(0, 100, shape=(1,), dtype=np.float32),
                    "is_hostile": spaces.Discrete(2),
                }),
                "spell_ready": spaces.MultiBinary(12),
                "nearby_units": spaces.Box(
                    low=-1,
                    high=1,
                    shape=(20, 6),  # 20 units, 6 features each
                    dtype=np.float32,
                ),
            })
        
        return spaces.Dict(obs_dict)
    
    def _build_action_space(self) -> spaces.Dict:
        """Build the action space"""
        return spaces.Dict({
            # Movement: [forward/back, strafe]
            # 0=none, 1=forward/left, 2=backward/right
            "movement": spaces.MultiDiscrete([3, 3]),
            
            # Spell casting: 0=none, 1-12=spell slot
            "spell": spaces.Discrete(13),
            
            # Camera control: [yaw, pitch] in range [-1, 1]
            "camera": spaces.Box(
                low=-1.0,
                high=1.0,
                shape=(2,),
                dtype=np.float32,
            ),
            
            # Targeting: 0=none, 1=nearest enemy, 2=cycle next
            "target": spaces.Discrete(3),
            
            # Jump: 0=no, 1=yes
            "jump": spaces.Discrete(2),
        })
    
    def reset(
        self,
        seed: Optional[int] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict, Dict]:
        """
        Reset the environment for a new episode.
        
        Args:
            seed: Random seed for reproducibility
            options: Additional options for reset
        
        Returns:
            observation: Initial observation
            info: Additional information
        """
        super().reset(seed=seed)
        
        # Release all held keys
        self._release_all_keys()
        
        # Reset episode state
        self.current_step = 0
        self.episode_reward = 0.0
        
        # TODO: Implement server-side reset via GM commands
        # For now, just wait a moment for the game to settle
        time.sleep(0.5)
        
        # Get initial observation
        obs = self._get_observation()
        self._prev_obs = obs
        
        info = {
            "task": self.task,
            "step": 0,
        }
        
        return obs, info
    
    def step(
        self,
        action: Dict,
    ) -> Tuple[Dict, float, bool, bool, Dict]:
        """
        Execute one environment step.
        
        Args:
            action: Action dict with movement, spell, camera, target, jump
        
        Returns:
            observation: New observation
            reward: Reward for this step
            terminated: Whether episode ended (task completion or failure)
            truncated: Whether episode was cut short (max steps)
            info: Additional information
        """
        # Execute action with frame skip
        for _ in range(self.frame_skip):
            self._execute_action(action)
            time.sleep(1.0 / 60.0)  # ~60 FPS tick rate
        
        # Get new observation
        obs = self._get_observation()
        
        # Calculate reward
        reward = self._compute_reward(self._prev_obs, action, obs)
        self.episode_reward += reward
        
        # Check termination conditions
        terminated = self._check_terminated(obs)
        truncated = self.current_step >= self.max_steps
        
        # Update state
        self.current_step += 1
        self._prev_obs = obs
        
        info = {
            "step": self.current_step,
            "episode_reward": self.episode_reward,
        }
        
        # Add task-specific info
        if self.memory_reader:
            info["player_hp"] = obs["player"]["health_pct"][0]
            if obs["target"]["exists"]:
                info["target_hp"] = obs["target"]["health_pct"][0]
        
        return obs, reward, terminated, truncated, info
    
    def _execute_action(self, action: Dict):
        """Execute the action in the game"""
        # Handle movement
        self._handle_movement(action["movement"])
        
        # Handle spell casting
        if action["spell"] > 0:
            spell_key = self._get_spell_key(action["spell"])
            self.input_injector.press_key(spell_key)
        
        # Handle camera
        if np.abs(action["camera"]).max() > 0.1:
            dx = int(action["camera"][0] * 50)  # Scale to pixels
            dy = int(action["camera"][1] * 30)
            self.input_injector.right_click_drag(dx, dy)
        
        # Handle targeting
        if action["target"] == 1:
            self.input_injector.press_key("tab")  # Target nearest
        elif action["target"] == 2:
            self.input_injector.press_key("tab")  # Cycle (could differentiate)
        
        # Handle jump
        if action["jump"] == 1:
            self.input_injector.press_key("space")
    
    def _handle_movement(self, movement: np.ndarray):
        """
        Handle movement with key hold/release.
        
        movement[0]: 0=none, 1=forward, 2=backward
        movement[1]: 0=none, 1=strafe left, 2=strafe right
        """
        # Map movement values to keys
        forward_back_keys = {1: "w", 2: "s"}
        strafe_keys = {1: "q", 2: "e"}
        
        desired_keys = set()
        
        if movement[0] in forward_back_keys:
            desired_keys.add(forward_back_keys[movement[0]])
        if movement[1] in strafe_keys:
            desired_keys.add(strafe_keys[movement[1]])
        
        # Release keys that are no longer needed
        for key in self._held_keys - desired_keys:
            self.input_injector.release_key(key)
        
        # Press new keys
        for key in desired_keys - self._held_keys:
            self.input_injector.hold_key(key)
        
        self._held_keys = desired_keys
    
    def _get_spell_key(self, slot: int) -> str:
        """Map spell slot (1-12) to keyboard key"""
        keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "="]
        return keys[slot - 1] if 1 <= slot <= 12 else "1"
    
    def _release_all_keys(self):
        """Release all held movement keys"""
        for key in list(self._held_keys):
            self.input_injector.release_key(key)
        self._held_keys = set()
        self.input_injector.release_all()
    
    def _get_observation(self) -> Dict:
        """Collect observation from all sources"""
        obs = {}
        
        # Screen capture
        try:
            screen = self.screen_capture.grab(resize=True)
            obs["screen"] = screen
        except Exception as e:
            print(f"Screen capture failed: {e}")
            obs["screen"] = np.zeros(
                (self.screen_size[0], self.screen_size[1], 3),
                dtype=np.uint8
            )
        
        # Memory-based state
        if self.memory_reader:
            try:
                player_state = self.memory_reader.get_player_state()
                target_state = self.memory_reader.get_target_state()
                
                obs["player"] = {
                    "health_pct": np.array(
                        [player_state["health"] / max(1, player_state["max_health"])],
                        dtype=np.float32
                    ),
                    "mana_pct": np.array(
                        [player_state["mana"] / max(1, player_state["max_mana"])],
                        dtype=np.float32
                    ),
                    "position": np.array(player_state["position"], dtype=np.float32),
                    "rotation": np.array([player_state["rotation"]], dtype=np.float32),
                    "in_combat": int(player_state.get("in_combat", False)),
                    "is_moving": int(player_state.get("movement_flags", 0) != 0),
                }
                
                obs["target"] = {
                    "exists": int(target_state.get("exists", False)),
                    "health_pct": np.array(
                        [target_state.get("health", 0) / max(1, target_state.get("max_health", 1))],
                        dtype=np.float32
                    ),
                    "distance": np.array(
                        [target_state.get("distance", 0)],
                        dtype=np.float32
                    ),
                    "is_hostile": int(target_state.get("is_hostile", False)),
                }
                
                # Placeholder for spell cooldowns
                obs["spell_ready"] = np.ones(12, dtype=np.int8)
                
                # Placeholder for nearby units
                obs["nearby_units"] = np.zeros((20, 6), dtype=np.float32)
                
            except Exception as e:
                print(f"Memory read failed: {e}")
                obs.update(self._get_default_state_obs())
        
        return obs
    
    def _get_default_state_obs(self) -> Dict:
        """Return default structured observation (all zeros)"""
        return {
            "player": {
                "health_pct": np.array([1.0], dtype=np.float32),
                "mana_pct": np.array([1.0], dtype=np.float32),
                "position": np.zeros(3, dtype=np.float32),
                "rotation": np.zeros(1, dtype=np.float32),
                "in_combat": 0,
                "is_moving": 0,
            },
            "target": {
                "exists": 0,
                "health_pct": np.zeros(1, dtype=np.float32),
                "distance": np.zeros(1, dtype=np.float32),
                "is_hostile": 0,
            },
            "spell_ready": np.ones(12, dtype=np.int8),
            "nearby_units": np.zeros((20, 6), dtype=np.float32),
        }
    
    def _compute_reward(
        self,
        prev_obs: Dict,
        action: Dict,
        obs: Dict,
    ) -> float:
        """
        Compute reward for the current step.
        Override this in task-specific subclasses.
        """
        reward = 0.0
        
        if self.memory_reader is None:
            return reward
        
        # Default combat-oriented reward
        # Reward for dealing damage
        if prev_obs["target"]["exists"] and obs["target"]["exists"]:
            damage_dealt = (
                prev_obs["target"]["health_pct"][0] - 
                obs["target"]["health_pct"][0]
            )
            reward += damage_dealt * 10.0
        
        # Penalty for taking damage
        damage_taken = (
            prev_obs["player"]["health_pct"][0] - 
            obs["player"]["health_pct"][0]
        )
        reward -= damage_taken * 5.0
        
        # Large penalty for death
        if obs["player"]["health_pct"][0] <= 0:
            reward -= 100.0
        
        # Bonus for killing target
        if prev_obs["target"]["exists"] and not obs["target"]["exists"]:
            reward += 50.0
        
        # Small penalty for no action (encourage activity)
        if action["spell"] == 0 and np.all(action["movement"] == 0):
            reward -= 0.1
        
        return reward
    
    def _check_terminated(self, obs: Dict) -> bool:
        """Check if episode should terminate"""
        if self.memory_reader is None:
            return False
        
        # Death
        if obs["player"]["health_pct"][0] <= 0:
            return True
        
        # Task completion (target killed in combat tasks)
        if self.task in ["static_target_dummy", "single_mob_combat"]:
            if not obs["target"]["exists"]:
                return True
        
        return False
    
    def render(self):
        """Render the environment"""
        if self.render_mode == "rgb_array":
            return self.screen_capture.grab(resize=False)
        elif self.render_mode == "human":
            # Game window is already visible
            pass
        return None
    
    def close(self):
        """Clean up resources"""
        self._release_all_keys()
        if self.memory_reader:
            self.memory_reader.close()


# Register the environment
gym.register(
    id="WoWGym-v0",
    entry_point="wowgym.env:WoWGymEnv",
    max_episode_steps=10000,
)
