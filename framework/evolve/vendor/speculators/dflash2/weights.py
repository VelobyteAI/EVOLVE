import json
from pathlib import Path

from safetensors.torch import load_file


def load(native_dir, device):
    native = Path(native_dir)
    config = json.loads((native / "config.json").read_text())
    tensors = {}
    for path in sorted(native.glob("*.safetensors")):
        values = load_file(path, device=str(device))
        if values.keys() & tensors.keys():
            raise ValueError("Repeated auxiliary weights")
        tensors.update(values)
    return config, tensors
