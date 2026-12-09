"""Standard-form conversion.

General LP accepted here:
    min c'x + constant    s.t.  a_i'x (<=, >=, =) b_i,   x_j >= 0, or x_j free

Standard form produced:
    min c's z             s.t.  A z = b,  z >= 0,  b >= 0

Steps:
    1. A free variable x becomes x_plus - x_minus, both non-negative.
    2. A row with b < 0 is multiplied by -1, which also flips its direction.
    3. A "<=" row gains a slack variable: a'x + s = b.
    4. A ">=" row gains a surplus variable: a'x - s = b.
Artificial variables are not added here. They belong to Phase I in revised.py.
"""
from dataclasses import dataclass, field

import numpy as np


@dataclass
class GeneralLP:
    c: np.ndarray
    A: np.ndarray
    senses: list  # one of "<=", ">=", "=" for each row
    b: np.ndarray
    variable_names: list = None
    row_names: list = None
    free: list = field(default_factory=list)  # indices of free variables
    constant: float = 0.0

    def __post_init__(self):
        self.c = np.asarray(self.c, dtype=float)
        self.A = np.asarray(self.A, dtype=float)
        self.b = np.asarray(self.b, dtype=float)
        rows, cols = self.A.shape
        if self.variable_names is None:
            self.variable_names = [f"x{j + 1}" for j in range(cols)]
        if self.row_names is None:
            self.row_names = [f"r{i + 1}" for i in range(rows)]
        if len(self.c) != cols or len(self.b) != rows or len(self.senses) != rows:
            raise ValueError("Inconsistent LP dimensions")
        if any(s not in ("<=", ">=", "=") for s in self.senses):
            raise ValueError("Row senses must be <=, >= or =")


@dataclass
class StandardForm:
    A: np.ndarray
    b: np.ndarray
    c: np.ndarray
    names: list
    row_names: list
    row_sign: np.ndarray  # -1 where the original row was multiplied by -1
    kind: list  # "original", "free_minus", "slack" or "surplus", per column
    source: list  # index of the original variable or row each column came from
    original_count: int
    constant: float = 0.0

    def recover(self, z):
        """Turn a standard-form solution back into the original variables."""
        x = np.zeros(self.original_count)
        for j, (kind, source) in enumerate(zip(self.kind, self.source)):
            if kind == "original":
                x[source] += z[j]
            elif kind == "free_minus":
                x[source] -= z[j]
        return x


def to_standard_form(lp):
    rows, cols = lp.A.shape
    columns, costs, names, kinds, sources = [], [], [], [], []

    row_sign = np.where(lp.b < 0, -1.0, 1.0)
    A = lp.A * row_sign[:, None]
    b = lp.b * row_sign
    senses = []
    for sense, sign in zip(lp.senses, row_sign):
        if sign < 0 and sense != "=":
            sense = ">=" if sense == "<=" else "<="
        senses.append(sense)

    free = set(lp.free)
    for j in range(cols):
        columns.append(A[:, j])
        costs.append(lp.c[j])
        names.append(lp.variable_names[j])
        kinds.append("original")
        sources.append(j)
        if j in free:
            columns.append(-A[:, j])
            costs.append(-lp.c[j])
            names.append(f"{lp.variable_names[j]}_minus")
            kinds.append("free_minus")
            sources.append(j)

    for i, sense in enumerate(senses):
        if sense == "=":
            continue
        unit = np.zeros(rows)
        unit[i] = 1.0 if sense == "<=" else -1.0
        columns.append(unit)
        costs.append(0.0)
        names.append(f"{'slack' if sense == '<=' else 'surplus'}[{lp.row_names[i]}]")
        kinds.append("slack" if sense == "<=" else "surplus")
        sources.append(i)

    matrix = np.column_stack(columns) if columns else np.zeros((rows, 0))
    return StandardForm(matrix, b, np.array(costs), names, list(lp.row_names), row_sign, kinds, sources, cols, lp.constant)
