"""Runs the text finder in parts, so a full-size photo fits on a server with 512 MB. The result is the same as from the whole model.

Most of its layers only look at pixels nearby, so they can work on one strip of the photo at a time.
A few average the whole photo and must get all of it, or the finder misses text. The model is cut around those.
"""
import os
import pathlib

import numpy as np
from onnxruntime import InferenceSession, SessionOptions

BAND, STRIP = 32, 16       # the model halves the photo five times, so strips start at multiples of 32 pixels. A strip is 16 of those bands high
AVERAGE = "p2o.pd_op.hardsigmoid."
SMALL = ["Add.191", "Add.199", "Add.207"]
PARTS = [                  # names inside the model: what each part needs and what it gives
    (["x"], ["Add.11"]),
    (["Add.11"], [AVERAGE + "0.0"]),
    (["Add.11", AVERAGE + "0.0"], ["Add.33"]),
    (["Add.33"], ["Add.181", AVERAGE + "8.0", *SMALL]),
    (["Add.33", "Add.181", AVERAGE + "8.0"], ["p2o.pd_op.conv2d.62.0"]),
    (["p2o.pd_op.conv2d.62.0"], [AVERAGE + "12.0"]),
    (["p2o.pd_op.conv2d.62.0", AVERAGE + "12.0", *SMALL], ["fetch_name_0"]),
]


class Finder:
    def __init__(self, model):
        model = pathlib.Path(model)
        self.files = [model.with_name(f"{model.stem}-part{n}.onnx") for n in range(1, len(PARTS) + 1)]
        if not all(f.exists() for f in self.files):
            # this takes memory, so the container does it once while it is built
            from onnx.utils import extract_model
            for file, (needs, gives) in zip(self.files, PARTS):
                whole = file.with_suffix(f".{os.getpid()}.onnx")      # another process may be cutting too, and must not read half a file
                extract_model(str(model), str(whole), needs, gives)
                whole.replace(file)
        options = SessionOptions()
        options.intra_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False              # it would reserve 40% more memory from the second photo of a size on
        self.parts = [InferenceSession(str(f), options, providers=["CPUExecutionProvider"]) for f in self.files]

    def __call__(self, photo):
        """photo: rows, columns, colours as bytes, with sides that are multiples of 32. Gives how likely each pixel is to be text."""
        side = 2 if photo.shape[0] > photo.shape[1] else 3      # strips go across the longer side, so a long thin photo fits too
        bands = photo.shape[side - 2] // BAND

        def cut(m, a, b, bands):
            size = m.shape[side] // bands
            return m[:, :, a * size:b * size] if side == 2 else m[:, :, :, a * size:b * size]

        def run(n, *maps):
            return self.parts[n].run(None, dict(zip(PARTS[n][0], maps)))

        def strips(n, *maps):
            """Each strip sees one band more on both sides, so its own part comes out as it would from the whole photo."""
            done = []
            for top in range(0, bands, STRIP):
                a, b = max(0, top - 1), min(bands, top + STRIP + 1)
                seen = [m if m.shape[2:] == (1, 1) else cut(m, a, b, bands) for m in maps]
                if n == 0:
                    seen = [(seen[0].astype("float32") * (1 / 255) - .5) / .5]
                out = run(n, *seen)[0]
                done.append(cut(out, top - a, top - a + STRIP, b - a))
            return np.concatenate(done, side)

        near = strips(0, photo.transpose(2, 0, 1)[None])
        near = strips(2, near, *run(1, near))
        half, average, *small = run(3, near)
        near = strips(4, near, half, average)
        return strips(6, near, *run(5, near), *small)
