#!/usr/bin/env python3
"""
PPO Training Example
====================

Train a PPO agent on WoWGym using Stable-Baselines3.

Requirements:
    pip install stable-baselines3 wandb tensorboard

Usage:
    python examples/train_ppo.py
    python examples/train_ppo.py --task single_mob_combat --timesteps 500000
    python examples/train_ppo.py --wandb  # Enable W&B logging
"""

import argparse
import os
from datetime import datetime
from pathlib import Path

import gymnasium as gym
import numpy as np

try:
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import DummyVecEnv, VecFrameStack
    from stable_baselines3.common.callbacks import (
        EvalCallback, 
        CheckpointCallback,
        CallbackList,
    )
    from stable_baselines3.common.monitor import Monitor
    SB3_AVAILABLE = True
except ImportError:
    SB3_AVAILABLE = False
    print("stable-baselines3 not installed. Run: pip install stable-baselines3")

try:
    import wandb
    from wandb.integration.sb3 import WandbCallback
    WANDB_AVAILABLE = True
except ImportError:
    WANDB_AVAILABLE = False

import wowgym


def make_env(task: str, seed: int = 0, log_dir: str = None):
    """Create a wrapped environment"""
    def _init():
        env = gym.make(
            "WoWGym-v0",
            task=task,
            screen_size=(84, 84),
            use_memory_reader=True,
            frame_skip=4,
        )
        if log_dir:
            env = Monitor(env, log_dir)
        env.reset(seed=seed)
        return env
    return _init


def train_ppo(
    task: str = "static_target_dummy",
    total_timesteps: int = 100_000,
    use_wandb: bool = False,
    save_dir: str = "./models",
    log_dir: str = "./logs",
):
    """
    Train a PPO agent on the specified task.
    
    Args:
        task: Task name
        total_timesteps: Total training timesteps
        use_wandb: Whether to log to Weights & Biases
        save_dir: Directory to save models
        log_dir: Directory for tensorboard logs
    """
    if not SB3_AVAILABLE:
        print("Error: stable-baselines3 is required for training")
        return
    
    # Create directories
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_name = f"ppo_{task}_{timestamp}"
    
    model_dir = Path(save_dir) / run_name
    model_dir.mkdir(parents=True, exist_ok=True)
    
    tb_log_dir = Path(log_dir) / "tensorboard"
    tb_log_dir.mkdir(parents=True, exist_ok=True)
    
    monitor_dir = Path(log_dir) / "monitor" / run_name
    monitor_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Training PPO on task: {task}")
    print(f"Total timesteps: {total_timesteps:,}")
    print(f"Model directory: {model_dir}")
    print()
    
    # Initialize wandb if requested
    if use_wandb and WANDB_AVAILABLE:
        run = wandb.init(
            project="wowgym",
            name=run_name,
            config={
                "algorithm": "PPO",
                "task": task,
                "total_timesteps": total_timesteps,
                "policy": "MultiInputPolicy",
            },
            sync_tensorboard=True,
        )
    
    # Create training environment
    print("Creating training environment...")
    train_env = DummyVecEnv([make_env(task, seed=42, log_dir=str(monitor_dir))])
    
    # Optional: Stack frames for temporal information
    # train_env = VecFrameStack(train_env, n_stack=4)
    
    # Create evaluation environment
    print("Creating evaluation environment...")
    eval_env = DummyVecEnv([make_env(task, seed=123)])
    
    # Setup callbacks
    callbacks = []
    
    # Evaluation callback
    eval_callback = EvalCallback(
        eval_env,
        best_model_save_path=str(model_dir / "best"),
        log_path=str(model_dir / "eval"),
        eval_freq=5000,
        n_eval_episodes=5,
        deterministic=True,
    )
    callbacks.append(eval_callback)
    
    # Checkpoint callback
    checkpoint_callback = CheckpointCallback(
        save_freq=10000,
        save_path=str(model_dir / "checkpoints"),
        name_prefix="ppo",
    )
    callbacks.append(checkpoint_callback)
    
    # Wandb callback
    if use_wandb and WANDB_AVAILABLE:
        wandb_callback = WandbCallback(
            gradient_save_freq=1000,
            model_save_path=str(model_dir / "wandb"),
            verbose=2,
        )
        callbacks.append(wandb_callback)
    
    # Create PPO model
    print("Creating PPO model...")
    model = PPO(
        policy="MultiInputPolicy",
        env=train_env,
        learning_rate=3e-4,
        n_steps=2048,
        batch_size=64,
        n_epochs=10,
        gamma=0.99,
        gae_lambda=0.95,
        clip_range=0.2,
        clip_range_vf=None,
        ent_coef=0.01,
        vf_coef=0.5,
        max_grad_norm=0.5,
        verbose=1,
        tensorboard_log=str(tb_log_dir),
    )
    
    print(f"Model parameters: {sum(p.numel() for p in model.policy.parameters()):,}")
    print()
    
    # Train
    print("Starting training...")
    print("=" * 50)
    
    try:
        model.learn(
            total_timesteps=total_timesteps,
            callback=CallbackList(callbacks),
            progress_bar=True,
        )
    except KeyboardInterrupt:
        print("\nTraining interrupted by user")
    
    # Save final model
    final_path = model_dir / "final_model"
    model.save(str(final_path))
    print(f"\nSaved final model to: {final_path}")
    
    # Cleanup
    train_env.close()
    eval_env.close()
    
    if use_wandb and WANDB_AVAILABLE:
        wandb.finish()
    
    return model


def evaluate_model(model_path: str, task: str, num_episodes: int = 10):
    """
    Evaluate a trained model.
    
    Args:
        model_path: Path to saved model
        task: Task name
        num_episodes: Number of evaluation episodes
    """
    if not SB3_AVAILABLE:
        print("Error: stable-baselines3 is required")
        return
    
    print(f"Loading model from: {model_path}")
    model = PPO.load(model_path)
    
    env = gym.make(
        "WoWGym-v0",
        task=task,
        screen_size=(84, 84),
        use_memory_reader=True,
    )
    
    rewards = []
    lengths = []
    
    for ep in range(num_episodes):
        obs, info = env.reset()
        done = False
        total_reward = 0
        steps = 0
        
        while not done:
            action, _ = model.predict(obs, deterministic=True)
            obs, reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
            total_reward += reward
            steps += 1
        
        rewards.append(total_reward)
        lengths.append(steps)
        print(f"Episode {ep+1}: reward={total_reward:.2f}, steps={steps}")
    
    env.close()
    
    print()
    print(f"Mean reward: {np.mean(rewards):.2f} ± {np.std(rewards):.2f}")
    print(f"Mean length: {np.mean(lengths):.1f} ± {np.std(lengths):.1f}")


def main():
    parser = argparse.ArgumentParser(description="Train PPO on WoWGym")
    parser.add_argument("--task", type=str, default="static_target_dummy",
                        help="Task to train on")
    parser.add_argument("--timesteps", type=int, default=100_000,
                        help="Total training timesteps")
    parser.add_argument("--wandb", action="store_true",
                        help="Enable Weights & Biases logging")
    parser.add_argument("--save-dir", type=str, default="./models",
                        help="Directory to save models")
    parser.add_argument("--log-dir", type=str, default="./logs",
                        help="Directory for logs")
    parser.add_argument("--eval", type=str, default=None,
                        help="Path to model to evaluate (skip training)")
    
    args = parser.parse_args()
    
    if args.eval:
        evaluate_model(args.eval, args.task)
    else:
        train_ppo(
            task=args.task,
            total_timesteps=args.timesteps,
            use_wandb=args.wandb,
            save_dir=args.save_dir,
            log_dir=args.log_dir,
        )


if __name__ == "__main__":
    main()
