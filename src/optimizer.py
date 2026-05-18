'''
src/optimizer.py
Defines solve_economic_dispatch() with unit commitment enumeration.
Internal _solve_ed_single() handles the single-commitment QP via Pyomo+IPOPT.
'''
import logging
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

try:
    from pyomo.environ import (
        ConcreteModel, Var, Objective, Constraint, Param, Set, NonNegativeReals,
        minimize, value, SolverFactory, Suffix
    )
except ImportError as e:
    raise ImportError(
        "Pyomo is required. Install it with: pip install pyomo"
    ) from e

from src.constants import TIME_SLOT_TARGET
from src.data_loader import load_all_sheets
from src.constraints import (
    get_feasible_units_at_t12,
    classify_commitment_units,
)


class OptimizationResult:
    """Container for optimization results."""

    def __init__(
        self,
        success: bool,
        objective_value: float,
        unit_outputs: Dict[int, float],
        total_cost: float,
        line_flows: Dict[int, float],
        congested_lines: List[int],
        solver_status: str,
        solver_message: str,
        generation_sum: float,
        system_load: float,
        system_reserve: float,
        reserve_provided: float,
        cost_breakdown: Dict[str, float],
        top_costly_units: List[Tuple[int, float]],
        committed_units: Optional[List[int]] = None,
        startup_cost: float = 0.0,
        marginal_costs: Optional[Dict[int, float]] = None,
        system_lambda: Optional[float] = None,
    ):
        self.success = success
        self.objective_value = objective_value
        self.unit_outputs = unit_outputs
        self.total_cost = total_cost
        self.line_flows = line_flows
        self.congested_lines = congested_lines
        self.solver_status = solver_status
        self.solver_message = solver_message
        self.generation_sum = generation_sum
        self.system_load = system_load
        self.system_reserve = system_reserve
        self.reserve_provided = reserve_provided
        self.cost_breakdown = cost_breakdown
        self.top_costly_units = top_costly_units
        self.committed_units = committed_units if committed_units is not None else []
        self.startup_cost = startup_cost
        self.marginal_costs = marginal_costs if marginal_costs is not None else {}
        self.system_lambda = system_lambda

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "objective_value": self.objective_value,
            "unit_outputs": self.unit_outputs,
            "total_cost": self.total_cost,
            "line_flows": self.line_flows,
            "congested_lines": self.congested_lines,
            "solver_status": self.solver_status,
            "solver_message": self.solver_message,
            "generation_sum": self.generation_sum,
            "system_load": self.system_load,
            "system_reserve": self.system_reserve,
            "reserve_provided": self.reserve_provided,
            "cost_breakdown": self.cost_breakdown,
            "top_costly_units": self.top_costly_units,
            "committed_units": self.committed_units,
            "startup_cost": self.startup_cost,
            "marginal_costs": self.marginal_costs,
            "system_lambda": self.system_lambda,
        }


def _solve_ed_single(
    committed_units: pd.DataFrame,
    system_load: float,
    system_reserve: float,
    bus_loads: Dict[int, float],
    gama_matrix: pd.DataFrame,
    sys_line: pd.DataFrame,
    solver_name: str = "ipopt",
    time_limit: int = 30,
) -> OptimizationResult:
    """
    Solve single economic dispatch QP for one commitment combination.

    Uses ramping-constrained t12_min_output_mw / t12_max_output_mw as bounds.
    Power balance: sum(P) == system_load.
    """
    logger = logging.getLogger(__name__)

    if committed_units.empty:
        return OptimizationResult(
            success=False, objective_value=0.0, unit_outputs={},
            total_cost=0.0, line_flows={}, congested_lines=[],
            solver_status="error", solver_message="No committed units",
            generation_sum=0.0, system_load=system_load,
            system_reserve=system_reserve, reserve_provided=0.0,
            cost_breakdown={}, top_costly_units=[],
            committed_units=[], startup_cost=0.0,
        )

    try:
        model = ConcreteModel()
        unit_ids = committed_units["机组编号"].astype(int).tolist()
        model.units = Set(initialize=unit_ids)
        model.lines = Set(initialize=sys_line["传输线编号"].astype(int).tolist())

        # --- Parameters (use ramping-constrained bounds) ---
        def _init_param(units_df, col):
            return {int(row["机组编号"]): float(row[col]) for _, row in units_df.iterrows()}

        model.min_output = Param(model.units, initialize=_init_param(committed_units, "t12_min_output_mw"))
        model.max_output = Param(model.units, initialize=_init_param(committed_units, "t12_max_output_mw"))
        model.a_coeff = Param(model.units, initialize=_init_param(committed_units, "燃料费用曲线二次项系数"))
        model.b_coeff = Param(model.units, initialize=_init_param(committed_units, "燃料费用曲线一次项系数"))
        model.c_coeff = Param(model.units, initialize=_init_param(committed_units, "燃料费用曲线常数项"))

        model.line_capacity = Param(
            model.lines,
            initialize={int(row["传输线编号"]): float(row["传输线容量(MW)"])
                        for _, row in sys_line.iterrows()}
        )

        # --- Variables ---
        model.P = Var(model.units, domain=NonNegativeReals)

        # --- Objective: quadratic fuel cost ---
        def objective_rule(model):
            return sum(
                model.a_coeff[u] * model.P[u]**2 +
                model.b_coeff[u] * model.P[u] +
                model.c_coeff[u]
                for u in model.units
            )
        model.objective = Objective(rule=objective_rule, sense=minimize)

        # --- Constraints ---
        # 1. Unit bounds
        def output_bounds_rule(model, u):
            return (model.min_output[u], model.P[u], model.max_output[u])
        model.output_bounds = Constraint(model.units, rule=output_bounds_rule)

        # 2. Power balance (equality)
        def power_balance_rule(model):
            return sum(model.P[u] for u in model.units) == system_load
        model.power_balance = Constraint(rule=power_balance_rule)

        # 3. Reserve
        def system_reserve_rule(model):
            return sum(model.max_output[u] - model.P[u] for u in model.units) >= system_reserve
        model.system_reserve = Constraint(rule=system_reserve_rule)

        # 4. PTDF line flow constraints
        bus_unit_map = {}
        for _, row in committed_units.iterrows():
            bus_id = int(row["节点编号"])
            unit_id = int(row["机组编号"])
            bus_unit_map.setdefault(bus_id, []).append(unit_id)

        # Identify Bus columns from Gama — columns are "Bus1".."Bus31"
        bus_cols = [c for c in gama_matrix.columns if c.startswith("Bus")]

        def line_flow_rule(model, line):
            flow = 0.0
            line_label = f"Line{line}"
            matching = gama_matrix[gama_matrix.iloc[:, 0].astype(str) == line_label]
            if matching.empty:
                return (-model.line_capacity[line], 0.0, model.line_capacity[line])
            ptdf_row = matching.iloc[0]
            for bc in bus_cols:
                try:
                    bus_num = int(bc[3:])
                except (ValueError, IndexError):
                    continue
                ptdf_coeff = float(ptdf_row[bc])
                gen = sum(model.P[uid] for uid in bus_unit_map.get(bus_num, []))
                load_mw = bus_loads.get(bus_num, 0.0)
                flow += ptdf_coeff * (gen - load_mw)
            return (-model.line_capacity[line], flow, model.line_capacity[line])

        model.line_flow_constraints = Constraint(model.lines, rule=line_flow_rule)

        # Declare suffix to export dual variables from solver
        model.dual = Suffix(direction=Suffix.IMPORT)

        # --- Solve ---
        solver = SolverFactory(solver_name)
        if not solver.available():
            return OptimizationResult(
                success=False, objective_value=0.0, unit_outputs={},
                total_cost=0.0, line_flows={}, congested_lines=[],
                solver_status="no_solver", solver_message=f"Solver '{solver_name}' not available",
                generation_sum=0.0, system_load=system_load,
                system_reserve=system_reserve, reserve_provided=0.0,
                cost_breakdown={}, top_costly_units=[],
                committed_units=[], startup_cost=0.0,
            )

        results = solver.solve(model, tee=False)

        if (results.solver.status == 'ok' and
                results.solver.termination_condition in ('optimal', 'feasible')):
            unit_outputs = {u: float(value(model.P[u])) for u in model.units}
            generation_sum = sum(unit_outputs.values())
            reserve_provided = sum(
                float(value(model.max_output[u])) - unit_outputs[u]
                for u in model.units
            )
            objective_value = float(value(model.objective))

            # Compute line flows for reporting
            line_flows = {}
            congested_lines = []
            for line in model.lines:
                line_label = f"Line{line}"
                matching = gama_matrix[gama_matrix.iloc[:, 0].astype(str) == line_label]
                if matching.empty:
                    continue
                ptdf_row = matching.iloc[0]
                flow = 0.0
                for bc in bus_cols:
                    try:
                        bus_num = int(bc[3:])
                    except (ValueError, IndexError):
                        continue
                    ptdf_coeff = float(ptdf_row[bc])
                    gen = sum(unit_outputs.get(uid, 0.0) for uid in bus_unit_map.get(bus_num, []))
                    load_mw = bus_loads.get(bus_num, 0.0)
                    flow += ptdf_coeff * (gen - load_mw)
                line_flows[line] = float(flow)
                capacity = float(value(model.line_capacity[line]))
                if abs(flow) > capacity * 0.95:
                    congested_lines.append(line)

            # Cost breakdown
            total_gen_cost = 0.0
            cost_breakdown = {}
            top_costly_units = []
            for u in model.units:
                p = unit_outputs[u]
                cost = (float(value(model.a_coeff[u])) * p**2 +
                        float(value(model.b_coeff[u])) * p +
                        float(value(model.c_coeff[u])))
                total_gen_cost += cost
                cost_breakdown[f"Unit{u}"] = float(cost)
                top_costly_units.append((u, float(cost)))
            top_costly_units.sort(key=lambda x: x[1], reverse=True)

            # Extract system lambda (dual of power balance constraint)
            system_lambda = None
            try:
                system_lambda = float(model.dual[model.power_balance])
            except (KeyError, ValueError, TypeError, AttributeError):
                system_lambda = None

            # Compute marginal cost per unit: MC_i = 2*a_i*P_i + b_i
            marginal_costs = {}
            for u in model.units:
                p = unit_outputs[u]
                mc = 2.0 * float(value(model.a_coeff[u])) * p + float(value(model.b_coeff[u]))
                marginal_costs[u] = float(mc)

            return OptimizationResult(
                success=True,
                objective_value=objective_value,
                unit_outputs=unit_outputs,
                total_cost=total_gen_cost,
                line_flows=line_flows,
                congested_lines=congested_lines,
                solver_status="optimal",
                solver_message="Optimization successful",
                generation_sum=generation_sum,
                system_load=system_load,
                system_reserve=system_reserve,
                reserve_provided=reserve_provided,
                cost_breakdown=cost_breakdown,
                top_costly_units=top_costly_units[:3],
                committed_units=unit_ids,
                startup_cost=0.0,
                marginal_costs=marginal_costs,
                system_lambda=system_lambda,
            )
        else:
            return OptimizationResult(
                success=False, objective_value=0.0, unit_outputs={},
                total_cost=0.0, line_flows={}, congested_lines=[],
                solver_status=str(results.solver.status),
                solver_message=str(results.solver.message),
                generation_sum=0.0, system_load=system_load,
                system_reserve=system_reserve, reserve_provided=0.0,
                cost_breakdown={}, top_costly_units=[],
                committed_units=[], startup_cost=0.0,
            )

    except Exception as e:
        logger.error(f"QP solve failed: {str(e)}", exc_info=True)
        return OptimizationResult(
            success=False, objective_value=0.0, unit_outputs={},
            total_cost=0.0, line_flows={}, congested_lines=[],
            solver_status="error", solver_message=str(e),
            generation_sum=0.0, system_load=system_load,
            system_reserve=system_reserve, reserve_provided=0.0,
            cost_breakdown={}, top_costly_units=[],
            committed_units=[], startup_cost=0.0,
        )


def solve_economic_dispatch(
    data_sheets: Dict[str, pd.DataFrame],
    feasible_units: pd.DataFrame,
    power_balance_constraint: Dict[str, Any],
    line_flow_constraints: Dict[str, Any],
    solver_name: str = "ipopt",
    time_limit: int = 300,
) -> OptimizationResult:
    """
    Solve economic dispatch with unit commitment at t=12.

    Enumerates all combinations of optional offline units (2^n),
    solves each as a QP, adds amortized startup costs,
    and returns the cheapest feasible combination.

    Power balance: sum(P) == system_load.
    Unit bounds use ramping-constrained t12_min/max_output_mw.
    Startup cost amortized as hot_start_cost / max(min_on, 1).
    """
    logger = logging.getLogger(__name__)

    try:
        categories = classify_commitment_units(feasible_units)
        base = categories["base"]
        optional = categories["optional"]
        n_combinations = categories["n_combinations"]

        logger.info(f"UC: {categories['n_base']} base units, "
                     f"{categories['n_optional']} optional, "
                     f"{n_combinations} combinations to evaluate")

        system_load = power_balance_constraint["total_load_mw"]
        system_reserve = power_balance_constraint["total_reserve_mw"]

        # --- Pre-compute shared data ---
        sys_net_info = data_sheets["Sys_NetInfo"]
        gama_matrix = data_sheets["Gama"]
        sys_line = data_sheets["Sys_Line"]

        bus_loads_raw = {}
        for _, row in sys_net_info.iterrows():
            if row["是否为负载节点(1是，0否)"]:
                bus_loads_raw[int(row["节点编号"])] = float(row["负载分配系数"])
        total_coeff = sum(bus_loads_raw.values())
        bus_loads = {
            b: (c / total_coeff) * system_load
            for b, c in bus_loads_raw.items()
        } if total_coeff > 0 else {}

        # --- Enumerate ---
        best_result = None
        best_total = float("inf")
        feasible_count = 0

        for mask in range(n_combinations):
            combo_rows = base.copy()
            startup_amort = 0.0

            for i in range(len(optional)):
                if mask & (1 << i):
                    opt = optional.iloc[i]
                    combo_rows = pd.concat([combo_rows, opt.to_frame().T], ignore_index=True)
                    hot_start = float(opt.get("热启动费用($)", 0.0))
                    min_on = max(int(opt.get("最小开机时间(h)", 1)), 1)
                    startup_amort += hot_start / min_on

            combo_rows = combo_rows.reset_index(drop=True)

            result = _solve_ed_single(
                combo_rows, system_load, system_reserve,
                bus_loads, gama_matrix, sys_line,
                solver_name=solver_name,
                time_limit=max(30, time_limit // max(n_combinations, 1)),
            )

            if result.success:
                feasible_count += 1
                total_with_startup = result.objective_value + startup_amort
                if total_with_startup < best_total:
                    best_total = total_with_startup
                    result.startup_cost = startup_amort
                    result.total_cost = result.objective_value + startup_amort
                    best_result = result

        logger.info(f"Feasible: {feasible_count}/{n_combinations}")

        if best_result is not None:
            logger.info(
                f"Best: {len(best_result.committed_units)} units, "
                f"cost=${best_result.total_cost:,.2f} "
                f"(gen=${best_result.objective_value:,.2f} + "
                f"startup=${best_result.startup_cost:,.2f})"
            )
            return best_result

        logger.error(f"No feasible combination found ({feasible_count}/{n_combinations})")
        return OptimizationResult(
            success=False, objective_value=0.0, unit_outputs={},
            total_cost=0.0, line_flows={}, congested_lines=[],
            solver_status="infeasible",
            solver_message="No feasible commitment combination",
            generation_sum=0.0, system_load=system_load,
            system_reserve=system_reserve, reserve_provided=0.0,
            cost_breakdown={}, top_costly_units=[],
            committed_units=[], startup_cost=0.0,
        )

    except Exception as e:
        logger.error(f"UC optimization failed: {str(e)}", exc_info=True)
        return OptimizationResult(
            success=False, objective_value=0.0, unit_outputs={},
            total_cost=0.0, line_flows={}, congested_lines=[],
            solver_status="error", solver_message=str(e),
            generation_sum=0.0, system_load=0.0,
            system_reserve=0.0, reserve_provided=0.0,
            cost_breakdown={}, top_costly_units=[],
            committed_units=[], startup_cost=0.0,
        )


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent.parent))

    try:
        data_sheets = load_all_sheets()
        feasible_units = get_feasible_units_at_t12(data_sheets)
        from src.constraints import build_power_balance_constraint, build_line_flow_constraints
        pb = build_power_balance_constraint(data_sheets, feasible_units)
        lf = build_line_flow_constraints(data_sheets, feasible_units)

        result = solve_economic_dispatch(data_sheets, feasible_units, pb, lf)

        print(f"Optimization complete. Success: {result.success}")
        if result.success:
            print(f"Objective value: ${result.objective_value:,.2f}")
            print(f"Total cost (incl. startup): ${result.total_cost:,.2f}")
            print(f"Startup cost: ${result.startup_cost:,.2f}")
            print(f"Committed units: {result.committed_units}")
            print(f"Generation: {result.generation_sum:.2f} MW  |  Load: {result.system_load:.2f} MW")
            print(f"Reserve: {result.reserve_provided:.2f} MW provided / {result.system_reserve:.2f} MW required")
            print(f"Congested lines: {result.congested_lines}")
    except Exception as e:
        print(f"Self-test failed: {e}")
        raise
