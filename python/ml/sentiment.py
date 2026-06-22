"""
Sentiment Analyzer — Financial NLP using FinBERT.

Supports batch inference, caching for identical headlines, 
and confidence thresholding to filter weak signals.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Dict, List, Any, Optional

try:
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
    import torch
    HAS_TRANSFORMERS = True
except ImportError:
    HAS_TRANSFORMERS = False


class FinBERTSentiment:
    """FinBERT for financial news/tweet sentiment analysis."""
    
    def __init__(self, cache_dir: str | Path = "data/sentiment_cache", device: str = None):
        if not HAS_TRANSFORMERS:
            raise ImportError("transformers or torch not installed.")
            
        if device is None:
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        else:
            self.device = torch.device(device)
            
        self.tokenizer = AutoTokenizer.from_pretrained("ProsusAI/finbert")
        self.model = AutoModelForSequenceClassification.from_pretrained("ProsusAI/finbert")
        self.model.to(self.device)
        self.model.eval()
        
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_file = self.cache_dir / "sentiment_cache.json"
        
        self._cache: Dict[str, Dict[str, float]] = {}
        self._load_cache()

    def _load_cache(self) -> None:
        if self.cache_file.exists():
            try:
                with open(self.cache_file, "r") as f:
                    self._cache = json.load(f)
            except json.JSONDecodeError:
                self._cache = {}

    def _save_cache(self) -> None:
        with open(self.cache_file, "w") as f:
            json.dump(self._cache, f)

    def _hash_text(self, text: str) -> str:
        return hashlib.md5(text.encode('utf-8')).hexdigest()

    def get_sentiment(self, text: str, threshold: float = 0.0) -> Optional[Dict[str, float]]:
        """
        Returns positive, negative, neutral probabilities.
        If max probability < threshold, returns None (signal too weak).
        """
        text_hash = self._hash_text(text)
        
        if text_hash in self._cache:
            result = self._cache[text_hash]
        else:
            inputs = self.tokenizer(text, return_tensors="pt", padding=True, truncation=True)
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
            
            with torch.no_grad():
                outputs = self.model(**inputs)
                
            probs = torch.nn.functional.softmax(outputs.logits, dim=-1)
            
            result = {
                "positive": float(probs[0][0]),
                "negative": float(probs[0][1]),
                "neutral": float(probs[0][2])
            }
            
            self._cache[text_hash] = result
            # Periodically save cache in a real system; doing it here for simplicity
            self._save_cache()
            
        if max(result.values()) < threshold:
            return None
            
        return result

    def get_sentiment_batch(self, texts: List[str], batch_size: int = 16) -> List[Dict[str, float]]:
        """Perform batched inference for high throughput."""
        results = [None] * len(texts)
        to_process = []
        indices = []
        
        # Check cache first
        for i, text in enumerate(texts):
            text_hash = self._hash_text(text)
            if text_hash in self._cache:
                results[i] = self._cache[text_hash]
            else:
                to_process.append(text)
                indices.append(i)
                
        # Process remaining in batches
        for i in range(0, len(to_process), batch_size):
            batch_texts = to_process[i:i+batch_size]
            batch_indices = indices[i:i+batch_size]
            
            inputs = self.tokenizer(batch_texts, return_tensors="pt", padding=True, truncation=True)
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
            
            with torch.no_grad():
                outputs = self.model(**inputs)
                
            probs = torch.nn.functional.softmax(outputs.logits, dim=-1).cpu().numpy()
            
            for j, prob in enumerate(probs):
                orig_idx = batch_indices[j]
                text_hash = self._hash_text(batch_texts[j])
                res = {
                    "positive": float(prob[0]),
                    "negative": float(prob[1]),
                    "neutral": float(prob[2])
                }
                self._cache[text_hash] = res
                results[orig_idx] = res
                
        self._save_cache()
        return results

    def get_sentiment_score(self, text: str) -> float:
        """
        Get a single scalar score in [-1, 1].
        score = positive - negative
        """
        res = self.get_sentiment(text)
        if res is None:
            return 0.0
        return res["positive"] - res["negative"]
