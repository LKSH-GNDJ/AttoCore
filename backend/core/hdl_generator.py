"""
backend/core/hdl_generator.py

Implements the PRD's "Dynamic HDL Code Generation" feature: as the user
changes parameters in the GUI, this renders a fresh, synthesizable Verilog
file from backend/templates/lif_neuron.v.j2 using Jinja2 (BSD-3-Clause
licensed).

Original template + generator, not copied from any third-party project.
"""

from __future__ import annotations
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    autoescape=select_autoescape(disabled_extensions=("v.j2",)),
    trim_blocks=True,
    lstrip_blocks=True,
)


def generate_verilog(width: int, shift_n: int, in_width: int) -> str:
    if width < 2 or width > 32:
        raise ValueError("width must be between 2 and 32")
    if shift_n < 1 or shift_n >= width:
        raise ValueError("shift_n must be >= 1 and < width")
    if in_width < 2 or in_width > 32:
        raise ValueError("in_width must be between 2 and 32")

    template = _env.get_template("lif_neuron.v.j2")
    beta = round(2.0 ** (-shift_n), 6)
    max_val = (1 << width) - 1
    return template.render(
        width=width,
        shift_n=shift_n,
        in_width=in_width,
        beta=beta,
        max_val=max_val,
    )
