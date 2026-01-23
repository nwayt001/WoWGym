#!/usr/bin/env python3
"""
WoWGym Component Test Script
============================

Tests each component of the WoWGym environment to verify setup.
Run this script to check if everything is working correctly.

Usage:
    python scripts/test_components.py
    python scripts/test_components.py --component screen
    python scripts/test_components.py --component input
    python scripts/test_components.py --component memory
    python scripts/test_components.py --component env
"""

import argparse
import time
import sys


def test_screen_capture():
    """Test screen capture functionality"""
    print("\n" + "="*60)
    print("TESTING SCREEN CAPTURE")
    print("="*60)
    
    try:
        from wowgym.platform.linux.screen_capture import LinuxScreenCapture
        import numpy as np
        
        print("Initializing screen capture...")
        capture = LinuxScreenCapture(
            window_name="World of Warcraft",
            target_size=(600, 800)
        )
        
        if capture._window_geometry:
            print(f"✓ Found WoW window")
            print(f"  Window geometry: {capture._window_geometry}")
        else:
            print("✗ WoW window not found!")
            print("  Make sure WoW is running")
            return False
        
        print("Capturing frame...")
        frame = capture.grab()
        
        print(f"✓ Captured frame")
        print(f"  Shape: {frame.shape}")
        print(f"  Dtype: {frame.dtype}")
        print(f"  Range: [{frame.min()}, {frame.max()}]")
        
        # Save test image
        try:
            import cv2
            import os
            screenshot_dir = os.path.join(os.path.dirname(__file__), "..", "screenshots")
            os.makedirs(screenshot_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshot_dir, "wow_capture_test2.png")
            cv2.imwrite(screenshot_path, frame[:, :, ::-1])  # RGB to BGR
            print(f"Saved test capture to {screenshot_path}")
        except:
            pass
        
        print("Benchmarking capture speed...")
        fps = capture.get_fps_estimate(50)
        print(f"✓ Capture FPS: {fps:.1f}")
        
        return True
        
    except Exception as e:
        print(f"✗ Screen capture test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_input_injection():
    """Test input injection functionality"""
    print("\n" + "="*60)
    print("TESTING INPUT INJECTION")
    print("="*60)
    
    try:
        from wowgym.platform.linux.input_injector import LinuxInputInjector
        
        print("Initializing input injector...")
        injector = LinuxInputInjector(window_name="World of Warcraft")
        
        if injector._window_id:
            print(f"✓ Found WoW window: {injector._window_id}")
        else:
            print("✗ WoW window not found!")
            return False
        
        print("\n⚠ INPUT TEST - WoW will receive inputs!")
        print("  Make sure your character is in a safe location.")
        response = input("  Continue? [y/N]: ")
        
        if response.lower() != 'y':
            print("Skipping input test")
            return True
        
        print("\nTesting key press in 3 seconds...")
        time.sleep(3)
        
        # Test single key
        print("Pressing 'w' briefly...")
        injector.press_key("w")
        time.sleep(0.3)
        print("✓ Key press sent")
        
        # Test hold/release
        print("Holding 'w' for 0.5 seconds...")
        injector.hold_key("w")
        time.sleep(0.5)
        injector.release_key("w")
        print("✓ Hold/release works")
        
        # Test mouse
        print("Testing camera pan...")
        injector.right_click_drag(50, 0)
        time.sleep(0.2)
        injector.right_click_drag(-50, 0)
        print("✓ Mouse control works")
        
        return True
        
    except Exception as e:
        print(f"✗ Input injection test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_memory_reader():
    """Test memory reading functionality"""
    print("\n" + "="*60)
    print("TESTING MEMORY READER")
    print("="*60)
    
    try:
        from wowgym.platform.linux.memory_reader import LinuxWineMemoryReader
        
        print("Initializing memory reader...")
        reader = LinuxWineMemoryReader()
        
        print(f"✓ Found WoW process: PID {reader.pid}")
        print(f"  Base address: 0x{reader.wow_base:X}")
        
        # Test player state
        print("\nReading player state...")
        player = reader.get_player_state()
        
        if "error" in player:
            print(f"✗ Not in game: {player['error']}")
            print("  Log into a character and try again")
            reader.close()
            return False
        
        print(f"✓ Player state read successfully")
        print(f"  Position: ({player['position'][0]:.1f}, {player['position'][1]:.1f}, {player['position'][2]:.1f})")
        print(f"  Rotation: {player['rotation']:.2f} rad")
        print(f"  Health: {player['health']}/{player['max_health']}")
        print(f"  Mana: {player['mana']}/{player['max_mana']}")
        print(f"  Level: {player['level']}")
        print(f"  In Combat: {player['in_combat']}")
        
        # Test target
        print("\nReading target state...")
        target = reader.get_target_state()
        print(f"  Target exists: {target['exists']}")
        if target['exists']:
            print(f"  Target health: {target['health']}/{target['max_health']}")
            print(f"  Target distance: {target['distance']:.1f}")
        
        # Test nearby units
        print("\nScanning nearby units...")
        enemies = reader.get_nearby_enemies(100)
        print(f"✓ Found {len(enemies)} nearby units")
        for enemy in enemies[:3]:
            print(f"  - Level {enemy.get('level', '?')} at {enemy['distance']:.1f}y")
        
        reader.close()
        return True
        
    except PermissionError as e:
        print(f"✗ Permission denied!")
        print("  Try: echo 0 | sudo tee /proc/sys/kernel/yama/ptrace_scope")
        return False
    except Exception as e:
        print(f"✗ Memory reader test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_environment():
    """Test the complete Gym environment"""
    print("\n" + "="*60)
    print("TESTING GYM ENVIRONMENT")
    print("="*60)
    
    try:
        import gymnasium as gym
        import numpy as np
        
        # Import to register the environment
        import wowgym
        
        print("Creating environment...")
        env = gym.make(
            "WoWGym-v0",
            task="static_target_dummy",
            screen_size=(84, 84),
            use_memory_reader=True,
            frame_skip=4,
        )
        
        print(f"✓ Environment created")
        print(f"  Observation space: {env.observation_space}")
        print(f"  Action space: {env.action_space}")
        
        print("\nResetting environment...")
        obs, info = env.reset()
        
        print(f"✓ Environment reset")
        print(f"  Observation keys: {obs.keys()}")
        print(f"  Screen shape: {obs['screen'].shape}")
        
        if 'player' in obs:
            print(f"  Player health: {obs['player']['health_pct'][0]:.2%}")
        
        print("\n⚠ STEP TEST - Agent will take random actions!")
        print("  Make sure your character is in a safe location.")
        response = input("  Run 10 random steps? [y/N]: ")
        
        if response.lower() == 'y':
            print("\nRunning 10 random steps...")
            total_reward = 0
            
            for i in range(10):
                action = env.action_space.sample()
                obs, reward, terminated, truncated, info = env.step(action)
                total_reward += reward
                
                print(f"  Step {i+1}: reward={reward:.2f}, terminated={terminated}")
                
                if terminated or truncated:
                    print("  Episode ended")
                    break
            
            print(f"\n✓ Completed {i+1} steps")
            print(f"  Total reward: {total_reward:.2f}")
        
        env.close()
        print("\n✓ Environment closed cleanly")
        return True
        
    except Exception as e:
        print(f"✗ Environment test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    parser = argparse.ArgumentParser(description="Test WoWGym components")
    parser.add_argument(
        "--component",
        choices=["all", "screen", "input", "memory", "env"],
        default="all",
        help="Component to test"
    )
    args = parser.parse_args()
    
    print("="*60)
    print("WoWGym Component Tests")
    print("="*60)
    print("\nPrerequisites:")
    print("  - WoW must be running under Wine")
    print("  - Character should be logged in (for memory tests)")
    print("  - xdotool must be installed (sudo apt install xdotool)")
    print()
    
    results = {}
    
    if args.component in ["all", "screen"]:
        results["screen"] = test_screen_capture()
    
    if args.component in ["all", "input"]:
        results["input"] = test_input_injection()
    
    if args.component in ["all", "memory"]:
        results["memory"] = test_memory_reader()
    
    if args.component in ["all", "env"]:
        results["env"] = test_environment()
    
    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    
    all_passed = True
    for component, passed in results.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"  {component}: {status}")
        if not passed:
            all_passed = False
    
    print()
    if all_passed:
        print("All tests passed! WoWGym is ready to use.")
    else:
        print("Some tests failed. See output above for details.")
        sys.exit(1)


if __name__ == "__main__":
    main()
