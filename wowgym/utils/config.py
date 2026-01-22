"""
Configuration for WoWGym environment.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional


@dataclass
class WoWGymConfig:
    """Configuration for the WoWGym environment"""
    
    # Window settings
    window_name: str = "World of Warcraft"
    
    # Screen capture
    screen_width: int = 224
    screen_height: int = 224
    capture_fps: int = 30
    
    # Input settings
    input_method: str = "xdotool"  # or "evdev"
    key_press_duration: float = 0.05
    camera_sensitivity: float = 50.0
    
    # Memory reader
    use_memory_reader: bool = True
    memory_read_interval: float = 0.033  # ~30Hz
    
    # Episode settings
    max_episode_steps: int = 1000
    frame_skip: int = 4
    
    # Action space
    num_spell_slots: int = 12
    movement_keys: Dict[str, str] = field(default_factory=lambda: {
        "forward": "w",
        "backward": "s",
        "strafe_left": "q",
        "strafe_right": "e",
        "turn_left": "a",
        "turn_right": "d",
    })
    
    # Reward settings
    damage_dealt_reward: float = 10.0
    damage_taken_penalty: float = 5.0
    death_penalty: float = 100.0
    kill_reward: float = 50.0
    idle_penalty: float = 0.1
    
    # Server settings (for episode reset)
    server_host: str = "127.0.0.1"
    server_rcon_port: int = 3443
    server_rcon_password: str = ""


@dataclass  
class TaskConfig:
    """Configuration for a specific task"""
    name: str
    description: str
    spawn_location: Tuple[float, float, float, int]  # x, y, z, map_id
    max_steps: int = 1000
    time_limit: float = 300.0  # seconds
    
    # Task-specific reward weights
    reward_weights: Dict[str, float] = field(default_factory=dict)
    
    # Success criteria
    success_metric: str = "target_killed"
    success_threshold: float = 1.0


# Predefined task configs
TASK_CONFIGS = {
    "static_target_dummy": TaskConfig(
        name="static_target_dummy",
        description="Kill a stationary training dummy",
        spawn_location=(-8826.0, 626.0, 94.0, 0),  # Stormwind
        max_steps=500,
        time_limit=60.0,
        success_metric="target_killed",
    ),
    "single_mob_combat": TaskConfig(
        name="single_mob_combat",
        description="Kill a hostile NPC that fights back",
        spawn_location=(-9449.0, 64.0, 56.0, 0),  # Elwynn Forest
        max_steps=800,
        time_limit=120.0,
        reward_weights={"survival_bonus": 0.1},
    ),
    "navigate_waypoint": TaskConfig(
        name="navigate_waypoint",
        description="Navigate to a waypoint in open terrain",
        spawn_location=(-9449.0, 64.0, 56.0, 0),
        max_steps=1000,
        time_limit=120.0,
        success_metric="reached_goal",
        reward_weights={"distance_reward": 1.0},
    ),
}
