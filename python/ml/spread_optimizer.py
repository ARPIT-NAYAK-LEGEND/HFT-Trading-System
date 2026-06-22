"""
Spread Optimizer — LightGBM model for quoting spread.

Predicts the optimal quoting spread (in bps) based on volatility,
inventory, order book imbalance, and volume profile.
"""
from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd
from typing import Dict, Any, Tuple


class SpreadOptimizer:
    """LightGBM regression model to predict optimal spread."""
    
    def __init__(self, model_path: str | None = None):
        self.model: lgb.Booster | None = None
        if model_path:
            self.model = lgb.Booster(model_file=model_path)

    def train(self, X_train: pd.DataFrame, y_train: pd.Series, 
              X_val: pd.DataFrame | None = None, y_val: pd.Series | None = None,
              params: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """Train the LightGBM model with optional validation set for early stopping."""
        if params is None:
            params = {
                'objective': 'regression',
                'metric': 'rmse',
                'learning_rate': 0.05,
                'num_leaves': 31,
                'max_depth': -1,
                'feature_fraction': 0.8,
                'bagging_fraction': 0.8,
                'bagging_freq': 5,
                'verbose': -1,
                'seed': 42
            }
        
        train_data = lgb.Dataset(X_train, label=y_train)
        valid_sets = [train_data]
        valid_names = ['train']
        
        if X_val is not None and y_val is not None:
            val_data = lgb.Dataset(X_val, label=y_val, reference=train_data)
            valid_sets.append(val_data)
            valid_names.append('valid')
            
        evals_result = {}
        
        # Use early_stopping via callback
        callbacks = [lgb.record_evaluation(evals_result)]
        if X_val is not None:
            callbacks.append(lgb.early_stopping(stopping_rounds=20, verbose=False))
            callbacks.append(lgb.log_evaluation(period=10))

        self.model = lgb.train(
            params, 
            train_data, 
            num_boost_round=500,
            valid_sets=valid_sets,
            valid_names=valid_names,
            callbacks=callbacks
        )
        
        return evals_result

    def predict_optimal_spread(self, features: np.ndarray | pd.DataFrame) -> np.ndarray:
        """Predict optimal spread in bps."""
        if not self.model:
            raise RuntimeError("Model not trained or loaded.")
            
        if isinstance(features, np.ndarray) and features.ndim == 1:
            features = features.reshape(1, -1)
            
        preds = self.model.predict(features)
        
        # Ensure spread is positive and has a reasonable floor
        return np.maximum(0.5, preds)
        
    def get_feature_importance(self) -> pd.DataFrame:
        """Return feature importance as a DataFrame."""
        if not self.model:
            raise RuntimeError("Model not trained.")
            
        importance = self.model.feature_importance(importance_type='gain')
        names = self.model.feature_name()
        
        df = pd.DataFrame({'feature': names, 'importance': importance})
        df = df.sort_values('importance', ascending=False).reset_index(drop=True)
        return df

    def save(self, path: str) -> None:
        """Save model to file."""
        if self.model:
            self.model.save_model(path)


def cv_train_spread_optimizer(
    X: pd.DataFrame, 
    y: pd.Series, 
    n_splits: int = 5
) -> Tuple[SpreadOptimizer, pd.DataFrame]:
    """
    Time-Series Cross-Validation for the Spread Optimizer.
    """
    from sklearn.model_selection import TimeSeriesSplit
    
    tscv = TimeSeriesSplit(n_splits=n_splits)
    
    rmses = []
    best_model = None
    best_rmse = float('inf')
    
    for fold, (train_index, val_index) in enumerate(tscv.split(X)):
        X_train, X_val = X.iloc[train_index], X.iloc[val_index]
        y_train, y_val = y.iloc[train_index], y.iloc[val_index]
        
        opt = SpreadOptimizer()
        evals = opt.train(X_train, y_train, X_val, y_val)
        
        val_rmse = evals['valid']['rmse'][-1]
        rmses.append(val_rmse)
        
        print(f"Fold {fold+1} | Val RMSE: {val_rmse:.4f}")
        
        if val_rmse < best_rmse:
            best_rmse = val_rmse
            best_model = opt
            
    print(f"Mean CV RMSE: {np.mean(rmses):.4f} +/- {np.std(rmses):.4f}")
    
    return best_model, best_model.get_feature_importance()
