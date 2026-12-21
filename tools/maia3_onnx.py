# SPDX-License-Identifier: AGPL-3.0-or-later
"""Export Maia-3 to ONNX for the browser (web/maia3/maia3-5m.onnx).

Maia-3 (https://github.com/CSSLab/maia3) is AGPL-3, so this script is too.
It needs PyTorch, onnx and the maia3 package (``pip install
git+https://github.com/CSSLab/maia3``), and the 5M weights::

    python tools/maia3_onnx.py --checkpoint maia3-5m.pt --out web/maia3/maia3-5m.onnx

The export keeps the model's 8-position history input (the third-party
export drops it, which changes the top move in about 1 position in 5).
PyTorch's RMSNorm has no ONNX export, so its forward is replaced by the same
maths in plain operations.  Weights are then stored as fp16 and cast back to
fp32 inside the graph, which halves the file (21 MB to 10.8 MB) and changed
no probability by more than 0.0011 on 423 positions x 21 ratings; converting
the whole graph to fp16 does not load in ONNX Runtime.  Afterwards update
MAIA3_MODEL's hash in web/browserAssets.ts.
"""

from __future__ import annotations

import argparse
import os
import tempfile

import numpy as np
import onnx
import torch
from onnx import TensorProto, helper, numpy_helper
from torch.nn import RMSNorm

from maia3.model_registry import resolve_model_spec
from maia3.models import MAIA3Model


def rms_forward(self, x):
    eps = self.eps if self.eps is not None else torch.finfo(x.dtype).eps
    y = x * torch.rsqrt(x.pow(2).mean(-1, keepdim=True) + eps)
    return y * self.weight if self.weight is not None else y


class Wrapper(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.m = model

    def forward(self, tokens, elo_self, elo_oppo):
        logits, value, _ = self.m(tokens, elo_self, elo_oppo)
        return logits, value


def fp16_weights(model: onnx.ModelProto) -> onnx.ModelProto:
    """Store every float weight (16 values or more) as fp16, with a Cast back to fp32 in front of the graph."""
    graph = model.graph
    inits, casts = [], []
    for init in graph.initializer:
        array = numpy_helper.to_array(init)
        if array.dtype == np.float32 and array.size >= 16:
            half = numpy_helper.from_array(array.astype(np.float16), init.name + "_fp16")
            inits.append(half)
            casts.append(helper.make_node("Cast", [half.name], [init.name], to=TensorProto.FLOAT))
        else:
            inits.append(init)
    del graph.initializer[:]
    graph.initializer.extend(inits)
    nodes = list(graph.node)
    del graph.node[:]
    graph.node.extend(casts + nodes)
    return model


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--checkpoint", required=True, help="maia3-5m.pt")
    p.add_argument("--model", default="5m")
    p.add_argument("--out", default="web/maia3/maia3-5m.onnx")
    args = p.parse_args()
    RMSNorm.forward = rms_forward
    cfg = argparse.Namespace(**resolve_model_spec(args.model).config)
    model = MAIA3Model(cfg)
    state = torch.load(args.checkpoint, map_location="cpu", weights_only=True)
    state = state.get("model_state_dict", state) if isinstance(state, dict) else state
    model.load_state_dict({k.replace("smolgen", "gab"): v for k, v in state.items()}, strict=False)
    model.eval()
    batch = 3
    sample = (torch.zeros(batch, 64, cfg.history * 12 + 1), torch.tensor([1100, 1500, 1900]),
              torch.tensor([1500] * batch))
    fd, fp32 = tempfile.mkstemp(suffix=".onnx")
    os.close(fd)
    torch.onnx.export(Wrapper(model), sample, fp32, input_names=["tokens", "elo_self", "elo_oppo"],
                      output_names=["logits_move", "logits_value"], opset_version=17, dynamo=False,
                      dynamic_axes={name: {0: "b"} for name in ("tokens", "elo_self", "elo_oppo", "logits_move",
                                                                "logits_value")})
    onnx.save(fp16_weights(onnx.load(fp32)), args.out)
    os.remove(fp32)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
