"""
L2 Limit Order Book Predictor.

CNN + Transformer hybrid model for predicting short-term price direction
from high-frequency L2 order book snapshots.
"""
from __future__ import annotations

import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, TensorDataset
import numpy as np
from typing import Tuple, Dict, Any


class L2LOBPredictor(nn.Module):
    """
    DeepLOB-inspired CNN + Transformer architecture.
    """
    def __init__(self, num_levels: int = 10, d_model: int = 64, nhead: int = 4, num_layers: int = 2):
        super().__init__()
        self.num_levels = num_levels
        
        # Spatial feature extraction (prices & sizes across levels)
        # Input: (batch, 1, num_levels, 4) -> 4 channels (bid_p, bid_q, ask_p, ask_q)
        self.conv1 = nn.Sequential(
            nn.Conv2d(1, 16, kernel_size=(1, 2), stride=(1, 2)),
            nn.LeakyReLU(0.01),
            nn.Conv2d(16, 32, kernel_size=(4, 1)),
            nn.LeakyReLU(0.01),
            nn.Conv2d(32, d_model, kernel_size=(4, 1)),
            nn.LeakyReLU(0.01)
        )
        
        # Calculate resulting sequence length from conv layers
        conv_out_len = num_levels - 3 - 3
        if conv_out_len <= 0:
            raise ValueError(f"num_levels={num_levels} is too small for the CNN structure.")
            
        # Transformer for temporal/depth relationships
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model, nhead=nhead, dim_feedforward=d_model*4, batch_first=True
        )
        self.transformer = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)
        
        # Classification head (Up, Down, Neutral)
        self.fc = nn.Sequential(
            nn.Linear(d_model * conv_out_len, 64),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Linear(64, 3)
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x shape: (batch_size, 1, num_levels, 4)
        x = self.conv1(x)  # Shape: (batch, d_model, L, 1)
        x = x.squeeze(-1).permute(0, 2, 1)  # Shape: (batch, L, d_model)
        
        x = self.transformer(x)
        
        x = x.flatten(start_dim=1)
        return self.fc(x)


class L2LOBTrainer:
    """Training pipeline for L2LOB Predictor."""
    
    def __init__(self, model: L2LOBPredictor, lr: float = 1e-3, device: str = 'cuda' if torch.cuda.is_available() else 'cpu'):
        self.device = torch.device(device)
        self.model = model.to(self.device)
        self.criterion = nn.CrossEntropyLoss()
        self.optimizer = optim.AdamW(self.model.parameters(), lr=lr)
        
    def train_epoch(self, dataloader: DataLoader) -> float:
        self.model.train()
        total_loss = 0.0
        
        for X_batch, y_batch in dataloader:
            X_batch, y_batch = X_batch.to(self.device), y_batch.to(self.device)
            
            self.optimizer.zero_grad()
            outputs = self.model(X_batch)
            loss = self.criterion(outputs, y_batch)
            
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), 1.0)
            self.optimizer.step()
            
            total_loss += loss.item()
            
        return total_loss / len(dataloader)
        
    def evaluate(self, dataloader: DataLoader) -> Dict[str, float]:
        self.model.eval()
        total_loss = 0.0
        correct = 0
        total = 0
        
        with torch.no_grad():
            for X_batch, y_batch in dataloader:
                X_batch, y_batch = X_batch.to(self.device), y_batch.to(self.device)
                
                outputs = self.model(X_batch)
                loss = self.criterion(outputs, y_batch)
                total_loss += loss.item()
                
                _, predicted = torch.max(outputs.data, 1)
                total += y_batch.size(0)
                correct += (predicted == y_batch).sum().item()
                
        return {
            'loss': total_loss / len(dataloader),
            'accuracy': correct / total
        }

    def fit(self, train_loader: DataLoader, val_loader: DataLoader, epochs: int = 10) -> Dict[str, list]:
        history = {'train_loss': [], 'val_loss': [], 'val_acc': []}
        
        for epoch in range(epochs):
            train_loss = self.train_epoch(train_loader)
            val_metrics = self.evaluate(val_loader)
            
            history['train_loss'].append(train_loss)
            history['val_loss'].append(val_metrics['loss'])
            history['val_acc'].append(val_metrics['accuracy'])
            
            print(f"Epoch {epoch+1}/{epochs} | Train Loss: {train_loss:.4f} | Val Loss: {val_metrics['loss']:.4f} | Val Acc: {val_metrics['accuracy']:.4f}")
            
        return history

def prepare_tensors(X_np: np.ndarray, y_np: np.ndarray, batch_size: int = 256) -> Tuple[DataLoader, DataLoader]:
    """Convert numpy arrays to DataLoaders. Assumes shape (N, 1, levels, 4)."""
    # 80/20 split
    split_idx = int(len(X_np) * 0.8)
    
    X_train = torch.FloatTensor(X_np[:split_idx])
    y_train = torch.LongTensor(y_np[:split_idx])
    X_val = torch.FloatTensor(X_np[split_idx:])
    y_val = torch.LongTensor(y_np[split_idx:])
    
    train_dataset = TensorDataset(X_train, y_train)
    val_dataset = TensorDataset(X_val, y_val)
    
    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False)
    
    return train_loader, val_loader
