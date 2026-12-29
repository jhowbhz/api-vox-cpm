"""Check that low-memory checkpoint loading preserves PyTorch's tensor shapes and dtypes."""

import tempfile
import unittest
from pathlib import Path

import torch
from safetensors.torch import save_file

from src.voxcpm.model import voxcpm2


class StreamWeightsTests(unittest.TestCase):
    def test_streaming_casts_weights_and_preserves_unrelated_parameters(self):
        model = torch.nn.Sequential(torch.nn.Linear(3, 2))
        bias = model[0].bias.detach().clone()
        weight = torch.arange(6, dtype=torch.bfloat16).reshape(2, 3)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model.safetensors"
            save_file({"0.weight": weight}, path)
            voxcpm2.load_streaming_weights(model, path)
        torch.testing.assert_close(model[0].weight, weight.float())
        torch.testing.assert_close(model[0].bias, bias)

    def test_incompatible_checkpoint_cannot_silently_broadcast(self):
        model = torch.nn.Linear(3, 2)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model.safetensors"
            save_file({"weight": torch.ones(1, 3)}, path)
            with self.assertRaises(RuntimeError):
                voxcpm2.load_streaming_weights(model, path)
