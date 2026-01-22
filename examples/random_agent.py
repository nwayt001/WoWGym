#!/usr/bin/env python3
"""
Random Agent Example
====================

Demonstrates basic environment usage with a random policy.
Use this to verify the environment is working correctly.

Usage:
    python examples/random_agent.py
    python examples/random_agent.py --task single_mob_combat --episodes 10
"""

import argparse
import time
import gymnasium as gym
import numpy as np

# Import to register the environment
import wowgym


def run_random_agent(
    task: str = "static_target_dummy",
    num_episodes: int = 5,
    render: bool = False,
    verbose: bool = True,
):
    """
    Run a random agent on the WoW environment.
    
    Args:
        task: Task name
        num_episodes: Number of episodes to run
        render: Whether to save screenshots
        verbose: Print step-by-step info
    """
    print(f"Creating environment with task: {task}")
    
    env = gym.make(
        "WoWGym-v0",
        task=task,
        screen_size=(84, 84),
        use_memory_reader=True,
        frame_skip=4,
    )
    
    print(f"Observation space: {env.observation_space}")
    print(f"Action space: {env.action_space}")
    print()
    
    episode_rewards = []
    episode_lengths = []
    
    for episode in range(num_episodes):
        print(f"=== Episode {episode + 1}/{num_episodes} ===")
        
        obs, info = env.reset()
        done = False
        total_reward = 0
        step_count = 0
        
        while not done:
            # Sample random action
            action = env.action_space.sample()
            
            # Take step
            obs, reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
            
            total_reward += reward
            step_count += 1
            
            if verbose and step_count % 10 == 0:
                player_hp = obs.get("player", {}).get("health_pct", [1.0])[0]
                target_hp = obs.get("target", {}).get("health_pct", [0.0])[0]
                print(f"  Step {step_count}: reward={reward:.2f}, "
                      f"player_hp={player_hp:.1%}, target_hp={target_hp:.1%}")
            
            if render and step_count % 50 == 0:
                # Save screenshot
                import cv2
                cv2.imwrite(
                    f"/tmp/wowgym_ep{episode}_step{step_count}.png",
                    obs["screen"][:, :, ::-1]
                )
        
        episode_rewards.append(total_reward)
        episode_lengths.append(step_count)
        
        print(f"  Finished: steps={step_count}, reward={total_reward:.2f}")
        print()
    
    env.close()
    
    # Summary
    print("=" * 50)
    print("Summary")
    print("=" * 50)
    print(f"Episodes: {num_episodes}")
    print(f"Mean reward: {np.mean(episode_rewards):.2f} ± {np.std(episode_rewards):.2f}")
    print(f"Mean length: {np.mean(episode_lengths):.1f} ± {np.std(episode_lengths):.1f}")
    
    return episode_rewards, episode_lengths


def main():
    parser = argparse.ArgumentParser(description="Run random agent on WoWGym")
    parser.add_argument("--task", type=str, default="static_target_dummy",
                        help="Task to run")
    parser.add_argument("--episodes", type=int, default=5,
                        help="Number of episodes")
    parser.add_argument("--render", action="store_true",
                        help="Save screenshots")
    parser.add_argument("--quiet", action="store_true",
                        help="Less verbose output")
    
    args = parser.parse_args()
    
    run_random_agent(
        task=args.task,
        num_episodes=args.episodes,
        render=args.render,
        verbose=not args.quiet,
    )


if __name__ == "__main__":
    main()
