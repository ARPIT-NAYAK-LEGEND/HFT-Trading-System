"""
Model Registry — Store, version, and export ML models.

Manages model versions, tracks training metrics, handles promotion to
production, and exports PyTorch models to ONNX for C++ integration.
"""
from __future__ import annotations

import torch
import torch.onnx
from pathlib import Path
import json
import shutil
import time
from typing import Dict, Any, List, Optional


class ModelRegistry:
    """Versioned model store with metrics tracking and ONNX export."""
    
    def __init__(self, registry_path: str | Path):
        self.registry_path = Path(registry_path)
        self.registry_path.mkdir(parents=True, exist_ok=True)
        self.metadata_file = self.registry_path / "metadata.json"
        self.metadata: Dict[str, Dict[str, Any]] = {}
        self._load_metadata()

    def _load_metadata(self):
        if self.metadata_file.exists():
            try:
                with open(self.metadata_file, "r") as f:
                    self.metadata = json.load(f)
            except json.JSONDecodeError:
                self.metadata = {}
        else:
            self.metadata = {}

    def _save_metadata(self):
        with open(self.metadata_file, "w") as f:
            json.dump(self.metadata, f, indent=4)

    def _generate_version(self) -> str:
        """Generate a simple timestamp-based version string."""
        return time.strftime("v%Y%m%d_%H%M%S")

    def register_model(
        self, 
        model_name: str, 
        model_path: str | Path, 
        metrics: Dict[str, float],
        hyperparameters: Dict[str, Any] = None
    ) -> str:
        """
        Register a new model version.
        Copies the model file into the registry.
        """
        if model_name not in self.metadata:
            self.metadata[model_name] = {
                "versions": {},
                "production_version": None
            }
            
        version = self._generate_version()
        model_dir = self.registry_path / model_name / version
        model_dir.mkdir(parents=True, exist_ok=True)
        
        # Copy model file
        src_path = Path(model_path)
        dst_path = model_dir / src_path.name
        shutil.copy2(src_path, dst_path)
        
        self.metadata[model_name]["versions"][version] = {
            "path": str(dst_path.relative_to(self.registry_path)),
            "metrics": metrics,
            "hyperparameters": hyperparameters or {},
            "registered_at": time.time(),
            "status": "staging"
        }
        self._save_metadata()
        return version

    def promote_to_production(self, model_name: str, version: str) -> None:
        """Promote a specific model version to production."""
        if model_name not in self.metadata:
            raise ValueError(f"Model '{model_name}' not found in registry.")
        if version not in self.metadata[model_name]["versions"]:
            raise ValueError(f"Version '{version}' not found for model '{model_name}'.")
            
        self.metadata[model_name]["production_version"] = version
        self.metadata[model_name]["versions"][version]["status"] = "production"
        self._save_metadata()

    def get_production_model(self, model_name: str) -> Optional[Path]:
        """Get the path to the current production model."""
        if model_name not in self.metadata:
            return None
            
        prod_version = self.metadata[model_name]["production_version"]
        if not prod_version:
            return None
            
        rel_path = self.metadata[model_name]["versions"][prod_version]["path"]
        return self.registry_path / rel_path

    def export_pytorch_to_onnx(
        self, 
        model: torch.nn.Module, 
        sample_input: torch.Tensor, 
        export_path: str | Path,
        input_names: List[str] = None,
        output_names: List[str] = None,
        dynamic_axes: Dict[str, Dict[int, str]] = None
    ) -> Path:
        """
        Export PyTorch model to ONNX format for low-latency C++ inference.
        """
        export_path = Path(export_path)
        
        if input_names is None:
            input_names = ['input']
        if output_names is None:
            output_names = ['output']
        if dynamic_axes is None:
            dynamic_axes = {'input': {0: 'batch_size'}, 'output': {0: 'batch_size'}}
            
        torch.onnx.export(
            model, 
            sample_input, 
            str(export_path),
            export_params=True,
            opset_version=14,
            do_constant_folding=True,
            input_names=input_names,
            output_names=output_names,
            dynamic_axes=dynamic_axes
        )
        return export_path
