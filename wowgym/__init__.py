"""
WoWGym: OpenAI Gym Environment for World of Warcraft
=====================================================

A reinforcement learning benchmark environment for WoW (WotLK 3.3.5a).

Quick Start:
    >>> import gymnasium as gym
    >>> import wowgym
    >>> env = gym.make("WoWGym-v0", task="static_target_dummy")
    >>> obs, info = env.reset()
    >>> action = env.action_space.sample()
    >>> obs, reward, terminated, truncated, info = env.step(action)

For more information, see: https://github.com/yourusername/wowgym
"""

__version__ = "0.1.0"
__author__ = "Nicholas"

from wowgym.env import WoWGymEnv
from wowgym.utils.config import WoWGymConfig, TaskConfig, TASK_CONFIGS

__all__ = [
    "WoWGymEnv",
    "WoWGymConfig", 
    "TaskConfig",
    "TASK_CONFIGS",
]
