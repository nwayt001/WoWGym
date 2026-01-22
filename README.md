# WoWGym: A Gym Environment for World of Warcraft

A reinforcement learning benchmark environment for World of Warcraft (WotLK 3.3.5a), designed for research on complex 3D game environments.

## Features

- **Multi-modal observations**: Screen capture + structured game state from memory
- **Configurable action spaces**: Discrete, multi-discrete, or hybrid
- **Benchmark tasks**: Combat, navigation, and combined scenarios
- **Linux + Wine support**: Designed for private server research setups

## Installation

### Prerequisites

1. **Linux system** with X11
2. **Wine** with WoW WotLK 3.3.5a client
3. **AzerothCore** server running locally
4. **xdotool** for input injection:
   ```bash
   sudo apt install xdotool
   ```

### Install WoWGym

```bash
# Clone the repository
git clone https://github.com/yourusername/wowgym.git
cd wowgym

# Install the package
pip install -e .

# Or with training dependencies
pip install -e ".[training]"
```

### Configure Memory Access

For memory reading to work, you need one of:

```bash
# Option 1: Disable ptrace restrictions (recommended for development)
echo 0 | sudo tee /proc/sys/kernel/yama/ptrace_scope

# Option 2: Grant capability to Python
sudo setcap cap_sys_ptrace=eip $(which python3)
```

## Quick Start

```python
import gymnasium as gym
import wowgym

# Create environment
env = gym.make(
    "WoWGym-v0",
    task="static_target_dummy",
    screen_size=(84, 84),
    use_memory_reader=True,
    frame_skip=4,
)

# Run random agent
obs, info = env.reset()
for _ in range(1000):
    action = env.action_space.sample()
    obs, reward, terminated, truncated, info = env.step(action)
    
    if terminated or truncated:
        obs, info = env.reset()

env.close()
```

## Testing Components

Before running the full environment, test individual components:

```bash
# Test all components
python scripts/test_components.py

# Test specific component
python scripts/test_components.py --component screen
python scripts/test_components.py --component input
python scripts/test_components.py --component memory
python scripts/test_components.py --component env
```

## Environment Details

### Observation Space

```python
{
    "screen": Box(0, 255, (H, W, 3), uint8),  # RGB screenshot
    "player": Dict({
        "health_pct": Box(0, 1, (1,), float32),
        "mana_pct": Box(0, 1, (1,), float32),
        "position": Box(-50000, 50000, (3,), float32),
        "rotation": Box(0, 2π, (1,), float32),
        "in_combat": Discrete(2),
        "is_moving": Discrete(2),
    }),
    "target": Dict({
        "exists": Discrete(2),
        "health_pct": Box(0, 1, (1,), float32),
        "distance": Box(0, 100, (1,), float32),
        "is_hostile": Discrete(2),
    }),
    "spell_ready": MultiBinary(12),
    "nearby_units": Box(-1, 1, (20, 6), float32),
}
```

### Action Space

```python
{
    "movement": MultiDiscrete([3, 3]),  # [forward/back, strafe]
    "spell": Discrete(13),              # 0=none, 1-12=spell slot
    "camera": Box(-1, 1, (2,), float32),  # [yaw, pitch]
    "target": Discrete(3),              # 0=none, 1=nearest, 2=cycle
    "jump": Discrete(2),
}
```

## Tasks

| Task | Description | Difficulty |
|------|-------------|------------|
| `static_target_dummy` | Kill a training dummy | Easy |
| `single_mob_combat` | Kill a hostile NPC | Easy-Medium |
| `navigate_waypoint` | Reach a destination | Easy |
| `multi_mob_combat` | AoE combat scenario | Medium |
| `survival_combat` | Endless wave survival | Medium |
| `kiting_combat` | Ranged combat with movement | Hard |

## Training Baselines

```bash
# Train PPO
python -m experiments.train_baseline --algorithm ppo --task static_target_dummy

# Train DQN
python -m experiments.train_baseline --algorithm dqn --task static_target_dummy

# Evaluate random baseline
python -m experiments.train_baseline --algorithm random --task static_target_dummy
```

## Project Structure

```
wowgym/
├── wowgym/
│   ├── env.py                 # Main Gym environment
│   ├── platform/linux/        # Linux-specific implementations
│   │   ├── screen_capture.py
│   │   ├── input_injector.py
│   │   └── memory_reader.py
│   ├── tasks/                 # Task definitions
│   └── utils/                 # Configuration
├── scripts/
│   └── test_components.py     # Component testing
├── experiments/               # Training scripts
├── demonstrations/            # Human demos (gitignored)
└── tests/
```

## Memory Offsets

This implementation uses WotLK 3.3.5a (build 12340) memory offsets. **You may need to verify these for your specific client:**

```python
OFFSETS = {
    "player_base_ptr": 0x00CF7C00,
    "player_guid": 0x00CA1238,
    "target_guid": 0x00BD07B0,
    "object_manager_ptr": 0x00BD07A8,
    # ... see memory_reader.py for full list
}
```

To find offsets for your build, use Cheat Engine or pattern scanning.

## Troubleshooting

### "WoW window not found"
- Ensure WoW is running and visible
- Check window title matches "World of Warcraft"
- Try: `xdotool search --name "World of Warcraft"`

### "Permission denied reading process memory"
- Run: `echo 0 | sudo tee /proc/sys/kernel/yama/ptrace_scope`
- Or grant CAP_SYS_PTRACE to Python

### "Memory offsets seem wrong"
- Verify your WoW client version (must be 3.3.5a build 12340)
- Use Cheat Engine to verify offsets
- Check if Wine is mapping memory differently

### Input not working
- Ensure WoW window has focus
- Check xdotool is installed: `which xdotool`
- Test manually: `xdotool key --window $(xdotool search --name "World") w`

## Citation

If you use WoWGym in your research, please cite:

```bibtex
@misc{wowgym2024,
  title={WoWGym: A Benchmark Environment for Reinforcement Learning in World of Warcraft},
  author={Your Name},
  year={2024},
  howpublished={\url{https://github.com/yourusername/wowgym}},
}
```

## License

MIT License - see LICENSE file for details.

## Disclaimer

This project is for research purposes only. It is designed for use with private servers (AzerothCore) and does not interact with official Blizzard servers. Use responsibly.
