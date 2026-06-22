"""
Reinforcement Learning Market Maker.

Proximal Policy Optimization (PPO) agent using gymnasium and Stable-Baselines3.
Agent learns to set optimal bid/ask spreads and handle inventory risk.
"""
from __future__ import annotations

import gymnasium as gym
from gymnasium import spaces
import numpy as np
import pandas as pd
from typing import Dict, Any, Tuple

try:
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import DummyVecEnv
    from stable_baselines3.common.callbacks import EvalCallback
    HAS_SB3 = True
except ImportError:
    HAS_SB3 = False


class MarketMakingEnv(gym.Env):
    """
    Custom Gymnasium Environment for RL Market Maker.
    
    Observation Space:
    - Order book state (mid price, spread, bid/ask volumes)
    - Inventory (current position)
    - Recent volatility
    - Time of day
    
    Action Space:
    - Bid spread (in bps from mid)
    - Ask spread (in bps from mid)
    """
    metadata = {"render_modes": ["human"]}

    def __init__(self, data: pd.DataFrame, config: Dict[str, Any] = None):
        super().__init__()
        
        self.data = data
        self.config = config or {}
        
        # Action space: Continuous [bid_spread_bps, ask_spread_bps]
        # Range: [0.5 bps, 20.0 bps]
        self.action_space = spaces.Box(low=0.5, high=20.0, shape=(2,), dtype=np.float32)
        
        # Observation space:
        # [mid_price_norm, spread_bps, book_imbalance, vol_5m, inventory_norm]
        self.observation_space = spaces.Box(low=-np.inf, high=np.inf, shape=(5,), dtype=np.float32)
        
        # Env state
        self.current_step = 0
        self.inventory = 0.0
        self.max_inventory = self.config.get('max_inventory', 10.0)
        self.base_reward_scaling = self.config.get('reward_scaling', 1000.0)
        self.inventory_penalty_factor = self.config.get('inventory_penalty', 0.1)
        
        # Metrics
        self.realized_pnl = 0.0
        self.total_trades = 0

    def _get_obs(self) -> np.ndarray:
        row = self.data.iloc[self.current_step]
        
        mid_price = row['close']
        # Normalize mid price relative to start of episode
        start_price = self.data.iloc[0]['close']
        mid_norm = (mid_price / start_price) - 1.0
        
        spread = row.get('spread_bps', 2.0)
        imbalance = row.get('book_imbalance', 0.0)
        vol = row.get('close_std_30', 0.001) / mid_price * 10000  # Vol in bps
        
        inv_norm = self.inventory / self.max_inventory
        
        return np.array([mid_norm, spread, imbalance, vol, inv_norm], dtype=np.float32)

    def reset(self, seed: int | None = None, options: dict | None = None) -> Tuple[np.ndarray, dict]:
        super().reset(seed=seed)
        
        self.current_step = 0
        self.inventory = 0.0
        self.realized_pnl = 0.0
        self.total_trades = 0
        
        obs = self._get_obs()
        return obs, {}

    def step(self, action: np.ndarray) -> Tuple[np.ndarray, float, bool, bool, dict]:
        row = self.data.iloc[self.current_step]
        mid_price = row['close']
        market_spread_bps = row.get('spread_bps', 2.0)
        
        bid_spread_action, ask_spread_action = action
        
        # Simulate fills (simplified for environment)
        # If our spread is tighter than market spread or random market taking hits us
        market_buy_vol = row.get('buy_vol', 0.0)
        market_sell_vol = row.get('sell_vol', 0.0)
        
        filled_buy = 0.0
        filled_sell = 0.0
        
        # We buy if someone sells to us
        if ask_spread_action <= market_spread_bps / 2 and market_sell_vol > 0:
            filled_buy = min(market_sell_vol, self.max_inventory - self.inventory)
            
        # We sell if someone buys from us
        if bid_spread_action <= market_spread_bps / 2 and market_buy_vol > 0:
            filled_sell = min(market_buy_vol, self.max_inventory + self.inventory)
            
        # Update state
        old_inventory = self.inventory
        self.inventory += filled_buy - filled_sell
        self.total_trades += (filled_buy > 0) + (filled_sell > 0)
        
        # Calculate Reward
        # 1. Spread capture (profit from trades)
        spread_profit = (filled_buy * bid_spread_action + filled_sell * ask_spread_action) / 10000.0 * mid_price
        
        # 2. Inventory penalty (quadratic)
        inventory_penalty = self.inventory_penalty_factor * (self.inventory / self.max_inventory) ** 2 * mid_price
        
        # 3. Mark to market on inventory (Adverse selection)
        next_mid = self.data.iloc[min(self.current_step + 1, len(self.data) - 1)]['close']
        mtm_pnl = old_inventory * (next_mid - mid_price)
        
        reward = (spread_profit + mtm_pnl - inventory_penalty) * self.base_reward_scaling
        self.realized_pnl += spread_profit + mtm_pnl
        
        self.current_step += 1
        
        terminated = self.current_step >= len(self.data) - 1
        truncated = False
        
        obs = self._get_obs()
        info = {
            'pnl': self.realized_pnl,
            'inventory': self.inventory,
            'trades': self.total_trades
        }
        
        return obs, float(reward), terminated, truncated, info


class RLAgent:
    """Wrapper for SB3 PPO Agent."""
    
    def __init__(self, model_path: str | None = None):
        if not HAS_SB3:
            raise ImportError("stable-baselines3 is not installed.")
            
        self.model = None
        if model_path:
            self.model = PPO.load(model_path)

    def train(self, data: pd.DataFrame, timesteps: int = 100000, 
              eval_data: pd.DataFrame | None = None) -> None:
        
        env = DummyVecEnv([lambda: MarketMakingEnv(data)])
        
        callbacks = []
        if eval_data is not None:
            eval_env = DummyVecEnv([lambda: MarketMakingEnv(eval_data)])
            eval_callback = EvalCallback(
                eval_env, best_model_save_path='./models/ppo_mm',
                log_path='./logs/', eval_freq=10000,
                deterministic=True, render=False
            )
            callbacks.append(eval_callback)
            
        self.model = PPO("MlpPolicy", env, verbose=1, 
                         learning_rate=3e-4, n_steps=2048, batch_size=64)
                         
        self.model.learn(total_timesteps=timesteps, callback=callbacks)

    def predict(self, observation: np.ndarray) -> np.ndarray:
        """Predict optimal bid/ask spreads."""
        if self.model is None:
            return np.array([5.0, 5.0]) # Default fallback
            
        action, _states = self.model.predict(observation, deterministic=True)
        return action
        
    def save(self, path: str) -> None:
        if self.model:
            self.model.save(path)
