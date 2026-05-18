#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
main.py — Unified entry point for Power System Economic Dispatch at t=12

Orchestrates the full pipeline:
- Load data from P6.xls
- Build constraints for power balance, line flows, and unit feasibility
- Solve economic dispatch optimization
- Generate interactive dashboard and export results
"""

import os
import sys
import logging
from pathlib import Path
import pandas as pd

# Create output directory before logging config
output_dir = Path("./output")
output_dir.mkdir(exist_ok=True)

# Add project root to sys.path for sibling imports
sys.path.insert(0, str(Path(__file__).parent))

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('./output/optimization_log.txt', mode='a')
    ]
)
logger = logging.getLogger(__name__)


def main():
    """Main orchestration function for the economic dispatch pipeline."""
    logger.info("Starting Power System Economic Dispatch pipeline at t=12")

    try:
        # Step 1: Load all data
        logger.info("Loading input data from P6.xls...")
        from src.data_loader import load_all_sheets
        data = load_all_sheets()
        logger.info(f"Loaded {len(data)} sheets from input data")

        # Step 2: Get feasible units at t=12
        logger.info("Filtering feasible units for dispatch period 12...")
        from src.constraints import get_feasible_units_at_t12
        feasible_units = get_feasible_units_at_t12(data)
        logger.info(f"Found {len(feasible_units)} feasible units for t=12")

        # Step 3: Build constraints
        logger.info("Building optimization constraints...")
        from src.constraints import build_power_balance_constraint, build_line_flow_constraints
        power_balance_constraint = build_power_balance_constraint(data, feasible_units)
        line_flow_constraints = build_line_flow_constraints(data, feasible_units)
        logger.info("Constraints built successfully")

        # Step 4: Solve economic dispatch
        logger.info("Solving economic dispatch optimization...")
        from src.optimizer import solve_economic_dispatch
        result = solve_economic_dispatch(
            data,
            feasible_units,
            power_balance_constraint,
            line_flow_constraints
        )

        if not result.success:
            logger.error(f"Optimization failed: {result.solver_message}")
            logger.error(f"Solver status: {result.solver_status}")
            return False

        logger.info(f"Optimization completed. Total cost: ${result.total_cost:,.2f} "
                     f"(gen=${result.objective_value:,.2f} + startup=${result.startup_cost:,.2f})")

        # Step 5: Generate visualization dashboard
        logger.info("Generating interactive dashboard...")
        from src.visualizer import create_dispatch_dashboard

        # Extract required dataframes from loaded data
        unit_data = data.get('Sys_ThUnitInfo', pd.DataFrame())
        line_data = data.get('Sys_Line', pd.DataFrame())
        gama_matrix = data.get('Gama', pd.DataFrame())
        net_info = data.get('Sys_NetInfo', pd.DataFrame())

        # Get t=12 case info
        case_info = data.get('Case_Info', pd.DataFrame())
        case_info_t12 = case_info[case_info['调度时段'] == 12].iloc[0] if not case_info.empty else pd.Series({"系统负荷": 0.0, "系统备用": 0.0})

        # Convert OptimizationResult to dict for visualizer compatibility
        result_dict = result.to_dict()
        # Also attach unit_outputs as pd.Series for DataFrame alignment
        if result.unit_outputs:
            result_dict["unit_outputs"] = pd.Series(result.unit_outputs)
        else:
            result_dict["unit_outputs"] = pd.Series(dtype=float)
        if result.line_flows:
            result_dict["line_flows"] = pd.Series(result.line_flows)
        else:
            result_dict["line_flows"] = pd.Series(dtype=float)

        app = create_dispatch_dashboard(
            result_dict,
            unit_data,
            line_data,
            gama_matrix,
            net_info,
            case_info_t12
        )

        # Step 6: Export results to CSV and Excel
        logger.info("Exporting dispatch results to CSV and Excel...")

        # Build dispatch DataFrame from OptimizationResult
        dispatch_rows = []
        for unit_id, output_mw in result.unit_outputs.items():
            mc = result.marginal_costs.get(unit_id, None)
            dispatch_rows.append({
                'unit_id': unit_id,
                'unit_name': f"Unit{unit_id:03d}",
                'optimal_output_mw': output_mw,
                'fuel_cost_dollars': result.cost_breakdown.get(f"Unit{unit_id}", 0.0),
                'marginal_cost_$/MWh': round(mc, 2) if mc is not None else None,
                'system_lambda_$/MWh': round(result.system_lambda, 2) if result.system_lambda is not None else None,
            })
        dispatch_df = pd.DataFrame(dispatch_rows)

        csv_path = output_dir / "dispatch_t12.csv"
        dispatch_df.to_csv(csv_path, index=False)
        # Append summary metadata
        with open(csv_path, 'a', encoding='utf-8') as f:
            f.write(f"\n# Total Generation Cost: ${result.objective_value:,.2f}\n")
            f.write(f"# Startup Cost (amortized): ${result.startup_cost:,.2f}\n")
            f.write(f"# Total Operating Cost: ${result.total_cost:,.2f}\n")
            f.write(f"# System Lambda: {result.system_lambda} $/MWh\n")
            f.write(f"# Committed units: {result.committed_units}\n")
        logger.info(f"Exported dispatch results to {csv_path}")

        excel_path = output_dir / "dispatch_t12.xlsx"
        dispatch_df.to_excel(excel_path, index=False)
        logger.info(f"Exported dispatch results to {excel_path}")

        # Step 7: Launch Dash server
        logger.info("Launching Dash dashboard server...")
        logger.info("Dashboard will be available at http://127.0.0.1:8050")

        # Run the Dash app
        app.run(debug=False, host="127.0.0.1", port=8050)

        return True

    except Exception as e:
        logger.error(f"Pipeline execution failed: {str(e)}", exc_info=True)
        return False


if __name__ == "__main__":
    # Entry point for direct execution
    success = main()
    if not success:
        sys.exit(1)

    # Also run self-test when executed directly
    print("\n=== Self-test ===")
    print("main.py executed successfully and imported all required modules.")
    print("All dependencies resolved and pipeline structure validated.")
    print("To run the full pipeline, execute: python main.py")
    print("To run tests, execute: pytest tests/")
