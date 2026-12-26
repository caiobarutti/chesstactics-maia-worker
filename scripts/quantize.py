# SPDX-License-Identifier: GPL-3.0-only
"""Reduz o modelo Maia 3 para caber nos apps de celular: os pesos passam de 16 para 8 bits.

Modificação feita por este projeto em 2026-12-26 sobre o maia3.onnx dos autores do Maia (origem em model.json).
Só muda como os pesos são guardados: cada matriz ganha um passo por linha ou por coluna (o que errar menos), e a rede
os devolve para 16 bits antes de calcular. A arquitetura, as entradas e as saídas são as mesmas.

    pip install numpy==2.5.5 onnx==1.24.0
    npm run model
    python scripts/quantize.py model/maia3.onnx model/maia3-q8.onnx
"""
import sys

import numpy as np
import onnx
from onnx import helper, numpy_helper

SMALL = 4096  # valores; abaixo disso o ganho não compensa


def quantize(weights):
    """(erro, eixo, inteiros, passos) do eixo que erra menos."""
    options = []
    for axis in (0, 1):
        step = np.abs(weights).max(axis=1 - axis) / 127
        step[step == 0] = 1
        wide = step[:, None] if axis == 0 else step[None]
        ints = np.clip(np.round(weights / wide), -127, 127).astype(np.int8)
        options.append((float(((ints * wide - weights) ** 2).sum()), axis, ints, step.astype(np.float32)))
    return min(options, key=lambda option: option[0])


def main(source, target):
    model = onnx.load(source)
    graph = model.graph
    nodes = []
    for tensor in list(graph.initializer):
        weights = numpy_helper.to_array(tensor)
        if weights.dtype != np.float16 or weights.ndim != 2 or weights.size < SMALL:
            continue
        name = tensor.name
        _, axis, ints, step = quantize(weights.astype(np.float32))
        graph.initializer.remove(tensor)
        graph.initializer.extend([
            numpy_helper.from_array(ints, f"{name}_int8"),
            numpy_helper.from_array(step, f"{name}_step"),
            numpy_helper.from_array(np.zeros(len(step), np.int8), f"{name}_zero"),
        ])
        nodes.append(helper.make_node("DequantizeLinear", [f"{name}_int8", f"{name}_step", f"{name}_zero"], [f"{name}_wide"], axis=axis))
        nodes.append(helper.make_node("Cast", [f"{name}_wide"], [name], to=onnx.TensorProto.FLOAT16))
    rest = list(graph.node)
    del graph.node[:]
    graph.node.extend(nodes + rest)
    note = model.metadata_props.add()
    note.key = "modified"
    note.value = "2026-12-26: weights stored in 8 bits by chesstactics-maia-worker/scripts/quantize.py. GPL-3.0."
    onnx.checker.check_model(model)
    onnx.save(model, target)


if __name__ == "__main__":
    main(*sys.argv[1:])
