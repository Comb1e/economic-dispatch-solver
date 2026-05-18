# Project Plan: Power System Economic Dispatch at t=12

## 1. Project Overview

This project implements a deterministic, single-period economic dispatch (ED) optimizer for a power system using real network, unit, and demand data from `P6.xls`. The goal is to compute the optimal generation output (MW) for each thermal unit at **dispatch period 12** (i.e., noon), minimizing total fuel cost while satisfying: (1) system power balance (load + losses ≈ generation), (2) unit operational limits (min/max output, ramping, initial status), (3) transmission line flow limits via PTDF-based DC power flow approximation, and (4) reserve requirement coverage. Target users include power system operators, energy analysts, and academic researchers validating ED formulations.

- ✅ Load allocation across 31 buses using `Sys_NetInfo`.`负载分配系数`  
- ✅ Unit feasibility filtering based on `Sys_ThUnitInfo`.`机组初始状态` and `机组初始发电量` for t=12  
- ✅ Quadratic fuel cost minimization with piecewise structure (`燃料费用分段数 = 3`)  
- ✅ Line flow constraints enforced via `Gama` PTDF matrix × nodal injection vector  
- ✅ Explicit modeling of `Case_Info`.`系统负荷` (t=12) and `系统备用` as hard constraints  
- ✅ Validation report comparing total generation vs. load + reserve, and line overloads  
- ✅ Visual dashboard showing unit outputs, cost breakdown, and critical line flows  
- ✅ Export of optimal dispatch solution to CSV/Excel for downstream use  

## 2. Technical Stack

| Category | Technology | Version/Notes | Justification |
|----------|------------|----------------|---------------|
| Frontend | Plotly Dash | 2.17+ | Enables interactive, responsive dashboard with live charts (bar, scatter, gauge) without requiring separate server/frontend stack; ideal for analytical reporting. |
| Backend | Python | 3.11+ | Dominant language in power systems optimization (Pyomo, Pandas, SciPy); mature ecosystem for numerical computing and Excel I/O. |
| Database | In-memory (Pandas DataFrames) | — | Input data is static, small-scale (<100 rows/sheet), and fully loaded at startup; no persistence or concurrency needed. |
| Auth | None | — | Standalone analytical tool; no user accounts, roles, or access control required. |
| DevOps/CI-CD | GitHub Actions | Ubuntu-latest | Lightweight CI for linting (ruff), type checking (mypy), and unit tests; sufficient for reproducible research-grade code. |
| Testing | pytest + Hypothesis | 8.0+ | Enables property-based testing of constraint feasibility (e.g., “sum(outputs) ≥ load + reserve”) and edge-case robustness (empty units, zero load). |

## 3. Module Division

### Data Loader Module  
**Responsibility**: Parse, validate, and harmonize all sheets from `P6.xls` into typed, indexed DataFrames with cross-sheet relationships resolved.  
**Key Components**: `src/data_loader.py`, `src/schemas.py` (Pydantic models for validation), `src/constants.py` (e.g., `TIME_SLOT_TARGET = 12`)  
**Depends On**: None  

### Constraint Builder Module  
**Responsibility**: Construct all mathematical constraints for the ED problem: power balance, unit bounds, ramping feasibility (from initial state → t=12), reserve coverage, and PTDF-based line flow limits.  
**Key Components**: `src/constraints.py`, `src/ptdf_utils.py` (Gama matrix alignment & sparse multiplication)  
**Depends On**: Data Loader Module  

### Optimizer Module  
**Responsibility**: Formulate and solve the mixed-integer quadratic program (MIQP) for economic dispatch using Pyomo + IPOPT/SCIP, handling piecewise quadratic costs via SOS2 or piecewise linearization.  
**Key Components**: `src/optimizer.py`, `src/cost_model.py` (fuel cost curve discretization logic)  
**Depends On**: Data Loader Module, Constraint Builder Module  

### Visualization & Reporting Module  
**Responsibility**: Generate interactive visualizations (unit output bar chart, line flow heatmap, cost composition pie chart) and compile a human-readable validation report.  
**Key Components**: `src/visualizer.py`, `src/report_generator.py`, `src/app.py` (Dash entry point)  
**Depends On**: Optimizer Module  

### Unified Entry Point  
**Responsibility**: Orchestrate full pipeline — load data → build constraints → run optimization → render dashboard and export results.  
**Key Components**: `main.py`  
**Depends On**: Data Loader Module, Constraint Builder Module, Optimizer Module, Visualization & Reporting Module  

## 4. Development Timeline

| Phase | Scope | Deliverables |
|-------|--------|--------------|
| Phase 1: Data Ingestion | Load and validate all sheets (`Sys_Info`, `Sys_NetInfo`, `Sys_ThUnitInfo`, `Sys_Line`, `Case_Info`, `Gama`); resolve keys (e.g., map `Gama` column headers → `Sys_NetInfo`.`节点编号`); extract t=12 demand/reserve | `./output/data_summary.md`, `./data/validated/` (clean Parquet files) |
| Phase 2: Feasibility & Constraints | Filter units feasible at t=12 using `机组初始状态`/`机组初始发电量`; compute nodal load allocation; build PTDF-constrained line flow expressions; verify constraint consistency | `./output/constraint_report.md`, `./output/feasible_units.csv` |
| Phase 3: Optimization Engine | Implement piecewise quadratic cost model; formulate MIQP; integrate Pyomo solver interface; add warm-start from initial generation; handle infeasibility fallback | `./output/optimization_log.txt`, `./models/ed_model.py` |
| Phase 4: Dashboard & Export | Build Dash app with tabs for “Dispatch Results”, “Line Flows”, “Cost Analysis”; export optimal outputs to `./output/dispatch_t12.csv` and `./output/dispatch_t12.xlsx` | `./app.py`, `./output/dispatch_t12.csv`, `./output/dispatch_t12.xlsx` |
| Phase 5: Documentation & Release | Write README with setup instructions, input/output spec, and screenshot of dashboard; package requirements; final integration test | `README.md`, `requirements.txt`, `./output/final_report.md` |

## 5. Implementation Order

1. `src/constants.py` — defines immutable project constants including `TIME_SLOT_TARGET = 12`, `INPUT_PATH = "input_data/P6.xls"`, and sheet names.
2. `src/data_loader.py` — implements `load_all_sheets()` returning validated DataFrames with correct dtypes (e.g., boolean for `是否为负载节点`, numeric for all coefficients), and resolves cross-sheet joins (e.g., `Sys_ThUnitInfo` → `Sys_NetInfo` on `节点编号`).
3. `src/constraints.py` — exports `build_power_balance_constraint()`, `build_line_flow_constraints()`, and `get_feasible_units_at_t12()` using loaded data and `TIME_SLOT_TARGET`.
4. `src/optimizer.py` — defines `solve_economic_dispatch()` that accepts constraint builders and returns an `OptimizationResult` object containing outputs, objective value, and solver status.
5. `src/visualizer.py` — provides `create_dispatch_dashboard()` returning a Dash `html.Div` with plots generated via Plotly Express from optimization results.
6. `main.py` — the unified entry point: imports and sequences `data_loader`, `constraints`, `optimizer`, and `visualizer`; launches Dash server and writes CSV/Excel outputs.
7. `./output/final_report.md` — consolidates key metrics: total cost ($), sum of generation (MW), load + reserve (MW), number of congested lines, and top-3 costliest units — rendered as FINAL OUTPUT.
8. `README.md` — contains title, one-line description, `pip install -r requirements.txt && python main.py` quick start, and clear I/O specification mapping sheets/columns to model inputs/outputs.