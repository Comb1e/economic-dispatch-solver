# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Deterministic single-period economic dispatch (ED) optimizer for a power system. Computes optimal generator output (MW) at dispatch period **t=12** (noon) minimizing total fuel cost, subject to power balance, unit limits, ramping, reserve, and PTDF-based DC line flow constraints.

Input: `input_data/P6.xls` (6-sheet Excel workbook with `.xls` format, requires `xlrd` engine).
Output: `output/dispatch_t12.csv`, `output/dispatch_t12.xlsx`, `output/optimization_log.txt`, plus an interactive Dash dashboard at `http://127.0.0.1:8050`.

## Commands

```bash
# Run the full pipeline (data → optimize → dashboard → export)
python main.py

# Test individual modules (each has a __main__ self-test block)
python src/data_loader.py
python src/constraints.py
python src/optimizer.py
python src/visualizer.py

# Install required solver
conda install -c conda-forge ipopt
```

No test suite, linter config, or CI exists yet.

## Architecture

Pipeline in `main.py`: load data → filter feasible units → build constraints → solve optimization → render Dash dashboard → export CSV/Excel.

### Data flow

**`src/data_loader.py`** — Parses `P6.xls` with `pd.ExcelFile(..., engine='xlrd')`. Returns `Dict[str, pd.DataFrame]` keyed by sheet name. Handles Chinese column names, boolean conversion for `是否为负载节点`, numeric coercion, and Gama's unnamed first column → `LineID`. Exports `validate_data_integrity()` for cross-sheet key checks and `get_t12_demand_and_reserve()` for extracting t=12 load/reserve.

**`src/constants.py`** — `TIME_SLOT_TARGET = 12`, `INPUT_PATH`, sheet name constants, and the `col` dict mapping internal English keys to Chinese Excel column headers.

### Constraint building

**`src/constraints.py`** exports four functions:
- `get_feasible_units_at_t12(data)` — filters units by initial status + ramping reachability at t=12, computes `t12_min_output_mw` / `t12_max_output_mw` (intersection of `[min, max]` ∩ `[initial ± ramp×12]`). The initial_in_bounds check only applies to online units (`init_status > 0`); offline units with `init_output=0` are valid. Also validates min-up/min-down time constraints at t=12.
- `classify_commitment_units(feasible_units)` — splits feasible units into **base** (forced ON: `init_status > 0`, startup cost already sunk) and **optional** (offline at t=0, may be started). Returns dict with `base`, `optional` DataFrames and `n_combinations` (2^|optional|).
- `build_power_balance_constraint(data, feasible_units)` — extracts t=12 load (8300 MW) + reserve (830 MW) from Case_Info, allocates load to nodes via `负载分配系数` from Sys_NetInfo.
- `build_line_flow_constraints(data, feasible_units)` — extracts PTDF matrix from Gama sheet, maps line capacities from Sys_Line. Returns dict with `ptdf_matrix` (numpy array, 39×31), `line_capacities_mw`, `line_ids`, and `bus_ids`.

### Optimization

**`src/optimizer.py`** — Two-layer architecture:

- `_solve_ed_single(committed_units, ...)` — builds a Pyomo `ConcreteModel` for one commitment combination. Quadratic objective `Σ(a·P² + b·P + c)`. Constraints: unit bounds (ramping-constrained), power balance **equality** (`sum(P) == system_load`), reserve (`Σ(max-P) >= reserve`), PTDF line flow inequality. Solver auto-detection: `ipopt → scip` (IPOPT required; GLPK/CBC cannot handle quadratic objectives).

- `solve_economic_dispatch(data_sheets, feasible_units, ...)` — UC enumeration wrapper. Enumerates all 2^|optional| combinations of optional offline units, solves each via `_solve_ed_single`, adds amortized startup costs (`hot_start_cost / max(min_on, 1)`), returns the cheapest feasible combination.

Returns `OptimizationResult` with: `success`, `objective_value`, `unit_outputs` (Dict[int, float]), `total_cost` (gen + startup), `line_flows` (Dict[int, float]), `congested_lines` (utilization > 95%), `cost_breakdown`, `top_costly_units`, `committed_units`, `startup_cost`, `generation_sum`, `system_load`, `system_reserve`, `reserve_provided`, `solver_status`.

Line flow constraints are built inside `_solve_ed_single()` (not in `constraints.py`) because they need Pyomo variable references. Nodal injection is computed for ALL buses (generation buses and load buses), with zero load at non-load buses. The PTDF mapping uses Gama's `BusN` column names matched to `Sys_NetInfo.节点编号`.

The 39 transmission lines in `Sys_Line` are matched 1:1 with Gama rows via `f"Line{line_id}"`.

### Visualization

**`src/visualizer.py`** — `create_dispatch_dashboard()` creates a Dash app and returns it (not just the layout Div). Contains: unit output bar chart (colored by cost), line flow utilization scatter (sized by absolute flow), cost pie chart (top-3 + others), and summary metrics table.

## Key constraints

- **Solver**: Requires IPOPT (`conda install -c conda-forge ipopt`). The problem is a nonlinear program (QP) with PTDF-based line flow inequality constraints. 16 variables, 56 constraints.
- **The objective is quadratic** (`a·P² + b·P + c`), not piecewise-linear. Despite `燃料费用分段数 = 3` in the data, the current implementation uses simple quadratic cost curves.
- **Gama column format**: Columns are `Bus1`–`Bus31` (string prefix + integer node number). First column is renamed from `"Unnamed: 0"` to `"LineID"` by data_loader.
- **`.xls` format** (not `.xlsx`): Requires `xlrd` engine. `openpyxl` will not work.
- **Chinese column names**: All Excel columns use Chinese. The `col` dict in `constants.py` maps them to English keys but most modules use raw Chinese strings directly.
- **Offline units**: Units with `机组初始状态 < 0` have `机组初始发电量 = 0` (valid — they are offline). The feasibility filter correctly allows them through if ramping can reach min_output within 12 hours.
- **Line flow sign**: PTDF-calculated flows can be negative. Plotly `size` parameter must use `abs()` of the flow values.
- **Power balance is equality** (`sum(P) == system_load`), not inequality. The reserve constraint separately ensures `Σ(max-P) >= reserve`.
- **UC enumeration**: `solve_economic_dispatch` enumerates 2^n combinations of optional offline units (n=units with `init_status <= 0`). Startup costs are amortized as `hot_start_cost / max(min_on, 1)`. The combination with lowest total cost wins.
