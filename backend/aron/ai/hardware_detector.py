"""
Hardware Detector — Detect local hardware capabilities for model selection.

Probes GPU (NVIDIA), RAM, CPU to recommend appropriate model sizes
and quantization levels for local inference.
"""

import logging
import subprocess
import shutil
from dataclasses import dataclass, field

import psutil

logger = logging.getLogger(__name__)


@dataclass
class HardwareProfile:
    """Detected hardware capabilities."""
    gpu_available: bool = False
    gpu_name: str = ""
    gpu_vram_gb: float = 0.0
    gpu_driver: str = ""
    ram_gb: float = 0.0
    cpu_cores: int = 0
    cpu_name: str = ""
    recommended_quantization: str = "Q4_K_M"
    recommended_max_params: str = "7B"


@dataclass
class ModelRecommendation:
    """A recommended model for the user's hardware."""
    model_id: str
    name: str
    parameter_count: str
    quantization: str
    estimated_vram_gb: float
    reason: str


class HardwareDetector:
    """Detects hardware capabilities and recommends models."""

    def __init__(self):
        self._profile: HardwareProfile | None = None

    def detect(self) -> HardwareProfile:
        """Detect current hardware and return a profile."""
        if self._profile is not None:
            return self._profile

        profile = HardwareProfile()

        # ── CPU ──────────────────────────────────────────────────────────
        profile.cpu_cores = psutil.cpu_count(logical=True) or 1
        try:
            import platform
            profile.cpu_name = platform.processor() or "Unknown"
        except Exception:
            profile.cpu_name = "Unknown"

        # ── RAM ──────────────────────────────────────────────────────────
        mem = psutil.virtual_memory()
        profile.ram_gb = round(mem.total / (1024 ** 3), 1)

        # ── GPU (try torch first, then nvidia-smi) ───────────────────────
        profile.gpu_available, profile.gpu_name, profile.gpu_vram_gb, profile.gpu_driver = \
            self._detect_gpu()

        # ── Recommendations ──────────────────────────────────────────────
        profile.recommended_quantization = self._recommend_quantization(profile)
        profile.recommended_max_params = self._recommend_max_params(profile)

        self._profile = profile
        logger.info(
            "Hardware detected: GPU=%s (%.1f GB VRAM), RAM=%.1f GB, CPU=%d cores",
            profile.gpu_name or "None",
            profile.gpu_vram_gb,
            profile.ram_gb,
            profile.cpu_cores,
        )
        return profile

    def _detect_gpu(self) -> tuple[bool, str, float, str]:
        """Try to detect NVIDIA GPU via torch, then nvidia-smi."""
        # Method 1: PyTorch
        try:
            import torch
            if torch.cuda.is_available():
                props = torch.cuda.get_device_properties(0)
                vram = round(props.total_mem / (1024 ** 3), 1)
                driver = ""
                try:
                    driver = torch.version.cuda or ""
                except Exception:
                    pass
                return True, props.name, vram, f"CUDA {driver}"
        except ImportError:
            pass

        # Method 2: nvidia-smi CLI
        nvidia_smi = shutil.which("nvidia-smi")
        if nvidia_smi:
            try:
                result = subprocess.run(
                    [nvidia_smi, "--query-gpu=name,memory.total,driver_version",
                     "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=10,
                )
                if result.returncode == 0 and result.stdout.strip():
                    parts = result.stdout.strip().split(",")
                    if len(parts) >= 3:
                        name = parts[0].strip()
                        vram_mb = float(parts[1].strip())
                        driver = parts[2].strip()
                        return True, name, round(vram_mb / 1024, 1), f"Driver {driver}"
            except (subprocess.TimeoutExpired, ValueError, OSError):
                pass

        return False, "", 0.0, ""

    def _recommend_quantization(self, profile: HardwareProfile) -> str:
        """Recommend quantization level based on VRAM."""
        if profile.gpu_vram_gb >= 24:
            return "FP16"
        elif profile.gpu_vram_gb >= 16:
            return "Q8_0"
        elif profile.gpu_vram_gb >= 8:
            return "Q4_K_M"
        elif profile.gpu_vram_gb >= 4:
            return "Q4_0"
        else:
            # CPU-only or very low VRAM
            return "Q4_0"

    def _recommend_max_params(self, profile: HardwareProfile) -> str:
        """Recommend maximum model parameter count."""
        if profile.gpu_available:
            vram = profile.gpu_vram_gb
            if vram >= 48:
                return "70B"
            elif vram >= 24:
                return "34B"
            elif vram >= 16:
                return "14B"
            elif vram >= 8:
                return "8B"
            elif vram >= 4:
                return "3B"
            else:
                return "1B"
        else:
            # CPU-only: use RAM as the constraint
            ram = profile.ram_gb
            if ram >= 64:
                return "14B"
            elif ram >= 32:
                return "8B"
            elif ram >= 16:
                return "7B"
            elif ram >= 8:
                return "3B"
            else:
                return "1B"

    def recommend_models(self, profile: HardwareProfile | None = None) -> list[ModelRecommendation]:
        """Suggest specific models based on detected hardware."""
        if profile is None:
            profile = self.detect()

        recommendations: list[ModelRecommendation] = []

        if profile.gpu_available and profile.gpu_vram_gb >= 48:
            recommendations.extend([
                ModelRecommendation("llama3.1:70b", "Llama 3.1 70B", "70B", "Q4_K_M", 40.0,
                                    "Flagship quality, fits in your VRAM"),
                ModelRecommendation("qwen2.5-coder:32b", "Qwen 2.5 Coder 32B", "32B", "Q4_K_M", 20.0,
                                    "Best local coding model"),
            ])
        elif profile.gpu_available and profile.gpu_vram_gb >= 24:
            recommendations.extend([
                ModelRecommendation("llama3.1:70b", "Llama 3.1 70B", "70B", "Q4_0", 42.0,
                                    "May need CPU offloading but very capable"),
                ModelRecommendation("qwen2.5-coder:14b", "Qwen 2.5 Coder 14B", "14B", "Q8_0", 16.0,
                                    "Excellent coding model, fits comfortably"),
                ModelRecommendation("deepseek-coder-v2:16b", "DeepSeek Coder V2 16B", "16B", "Q4_K_M", 10.0,
                                    "Strong code generation"),
            ])
        elif profile.gpu_available and profile.gpu_vram_gb >= 8:
            recommendations.extend([
                ModelRecommendation("llama3.1:8b", "Llama 3.1 8B", "8B", "Q4_K_M", 5.0,
                                    "Best general model for 8GB VRAM"),
                ModelRecommendation("qwen2.5-coder:7b", "Qwen 2.5 Coder 7B", "7B", "Q4_K_M", 4.5,
                                    "Great coding model for your VRAM"),
                ModelRecommendation("phi3:mini", "Phi-3 Mini", "3.8B", "Q4_K_M", 2.5,
                                    "Fast and efficient for simple tasks"),
            ])
        elif profile.gpu_available and profile.gpu_vram_gb >= 4:
            recommendations.extend([
                ModelRecommendation("phi3:mini", "Phi-3 Mini", "3.8B", "Q4_K_M", 2.5,
                                    "Best model for 4GB VRAM"),
                ModelRecommendation("gemma2:2b", "Gemma 2 2B", "2B", "Q4_K_M", 1.5,
                                    "Lightweight and fast"),
            ])
        else:
            # CPU-only recommendations
            recommendations.extend([
                ModelRecommendation("llama3.1:8b", "Llama 3.1 8B", "8B", "Q4_0", 0.0,
                                    f"CPU inference with {profile.ram_gb:.0f}GB RAM (slower but works)"),
                ModelRecommendation("phi3:mini", "Phi-3 Mini", "3.8B", "Q4_0", 0.0,
                                    "Fast on CPU, good quality for size"),
            ])

        return recommendations

    def get_summary(self) -> str:
        """Human-readable hardware summary."""
        p = self.detect()
        lines = [
            f"CPU: {p.cpu_name} ({p.cpu_cores} cores)",
            f"RAM: {p.ram_gb:.1f} GB",
        ]
        if p.gpu_available:
            lines.append(f"GPU: {p.gpu_name} ({p.gpu_vram_gb:.1f} GB VRAM, {p.gpu_driver})")
        else:
            lines.append("GPU: None detected (CPU-only inference)")
        lines.append(f"Recommended quantization: {p.recommended_quantization}")
        lines.append(f"Recommended max model: {p.recommended_max_params} parameters")
        return "\n".join(lines)
