'''
src/constraints.py
Builds mathematical constraints for the Economic Dispatch problem.
Exports:
- build_power_balance_constraint()
- build_line_flow_constraints()
- get_feasible_units_at_t12()
'''
import pandas as pd
import numpy as np
from typing import List, Tuple, Dict, Any, Optional
from pathlib import Path

# Import constants and data loader
try:
    from src.constants import TIME_SLOT_TARGET, SHEET_SYS_NETINFO, SHEET_SYS_THUNITINFO, SHEET_SYS_LINE, SHEET_CASE_INFO, SHEET_GAMA
except ImportError:
    # Fallback constants
    TIME_SLOT_TARGET = 12
    SHEET_SYS_NETINFO = "Sys_NetInfo"
    SHEET_SYS_THUNITINFO = "Sys_ThUnitInfo"
    SHEET_SYS_LINE = "Sys_Line"
    SHEET_CASE_INFO = "Case_Info"
    SHEET_GAMA = "Gama"


def get_feasible_units_at_t12(
    dataframes: Dict[str, pd.DataFrame]
) -> pd.DataFrame:
    '''
    Filter thermal units that are feasible to operate at time slot 12,
    based on initial status and ramping constraints.

    Uses:
    - Sys_ThUnitInfo.机组初始状态 (hours online/off)
    - Sys_ThUnitInfo.机组初始发电量 (MW at t=0)
    - Sys_ThUnitInfo.最小出力(MW), 最大出力(MW)
    - Sys_ThUnitInfo.爬升速率(MW/h)

    Returns:
        DataFrame of units feasible at t=12, with computed min/max output bounds.
    '''
    if SHEET_SYS_THUNITINFO not in dataframes:
        raise ValueError(f"{SHEET_SYS_THUNITINFO} sheet is required")

    unit_df = dataframes[SHEET_SYS_THUNITINFO].copy()

    # Ensure required columns exist
    required_cols = [
        "机组编号", "节点编号", "最小出力(MW)", "最大出力(MW)",
        "机组初始状态", "机组初始发电量", "爬升速率(MW/h)"
    ]
    for col in required_cols:
        if col not in unit_df.columns:
            raise ValueError(f"{SHEET_SYS_THUNITINFO} missing required column: {col}")

    # Compute time elapsed from t=0 to t=12 (12 hours)
    hours_elapsed = TIME_SLOT_TARGET  # assuming 1-hour intervals

    # Initialize feasibility mask
    feasible_mask = pd.Series([True] * len(unit_df))

    # Apply constraints

    # 1. Initial status constraint: min-up/min-down
    # If initial_status > 0: must have been online for at least |initial_status| hours
    # So at t=12, it's feasible only if 12 >= |initial_status|
    # If initial_status < 0: must have been offline for at least |initial_status| hours
    # So at t=12, it's feasible only if 12 >= |initial_status|
    # Since we're at t=12, all units with |initial_status| <= 12 are potentially feasible
    # But we need to check ramping from initial_output to feasible range at t=12

    # 2. Ramping constraint: can we reach some output in [min_out, max_out] from initial_output in 12 hours?
    # Max possible output at t=12 = initial_output + ramp_rate
    # Min possible output at t=12 = initial_output - ramp_rate

    # Calculate achievable range at t=12
    unit_df["max_achievable_at_t12"] = (
        unit_df["机组初始发电量"] + unit_df["爬升速率(MW/h)"]
    )
    unit_df["min_achievable_at_t12"] = (
        unit_df["机组初始发电量"] - unit_df["爬升速率(MW/h)"]
    )

    # Feasibility: achievable range must overlap with [min_out, max_out]
    # i.e., max_achievable >= min_out AND min_achievable <= max_out
    overlap_mask = (
        (unit_df["max_achievable_at_t12"] >= unit_df["最小出力(MW)"]) &
        (unit_df["min_achievable_at_t12"] <= unit_df["最大出力(MW)"])
    )

    # For online units (init_status > 0), verify initial_output is within [min, max]
    # For offline units (init_status < 0), initial_output=0 is valid (unit is off)
    online_mask = unit_df["机组初始状态"] > 0
    initial_in_bounds = (
        (unit_df["机组初始发电量"] >= unit_df["最小出力(MW)"]) &
        (unit_df["机组初始发电量"] <= unit_df["最大出力(MW)"])
    )
    # Offline units pass, online units must satisfy bounds
    valid_initial = ~online_mask | initial_in_bounds

    # 3. Min-up / min-down constraint validation at t=12
    # Online units: must have met min_up_time by t=12 (total ON >= min_up)
    # Offline units: must have met min_down_time by t=12 (total OFF >= min_down)
    min_up_ok = pd.Series([True] * len(unit_df))
    min_down_ok = pd.Series([True] * len(unit_df))

    if online_mask.any():
        total_on = unit_df.loc[online_mask, "机组初始状态"] + hours_elapsed
        min_up_ok.loc[online_mask] = (
            total_on >= unit_df.loc[online_mask, "最小开机时间(h)"]
        )

    offline_mask = ~online_mask
    if offline_mask.any():
        total_off = unit_df.loc[offline_mask, "机组初始状态"].abs() + hours_elapsed
        min_down_ok.loc[offline_mask] = (
            total_off >= unit_df.loc[offline_mask, "最小关机时间(h)"]
        )

    # Combine masks
    feasible_mask = overlap_mask & valid_initial & min_up_ok & min_down_ok

    # Filter units
    feasible_units = unit_df[feasible_mask].copy()

    # Compute actual min/max output bounds at t=12 considering ramping
    # The feasible output range is the intersection of:
    # [min_out, max_out] ∩ [min_achievable, max_achievable]
    feasible_units["t12_min_output_mw"] = np.maximum(
        feasible_units["最小出力(MW)"],
        feasible_units["min_achievable_at_t12"]
    )
    feasible_units["t12_max_output_mw"] = np.minimum(
        feasible_units["最大出力(MW)"],
        feasible_units["max_achievable_at_t12"]
    )

    # Ensure min <= max
    valid_range = feasible_units["t12_min_output_mw"] <= feasible_units["t12_max_output_mw"]
    feasible_units = feasible_units[valid_range].copy()

    return feasible_units


def classify_commitment_units(
    feasible_units: pd.DataFrame
) -> Dict[str, Any]:
    '''
    Classify feasible units for unit commitment enumeration.

    Base units (forced ON at t=12): those with init_status > 0.
      These were running at t=0; startup cost is already sunk.

    Optional units (may be started at t=12): those with init_status <= 0.
      These were OFF at t=0 and can be optionally committed.
      Startup cost is amortized over min_on time.

    Returns:
        Dict with keys: base, optional, base_ids, optional_ids,
        n_base, n_optional, n_combinations.
    '''
    base_mask = feasible_units["机组初始状态"] > 0
    optional_mask = ~base_mask

    base = feasible_units[base_mask].sort_values("机组编号").copy()
    optional = feasible_units[optional_mask].sort_values("机组编号").copy()

    return {
        "base": base,
        "optional": optional,
        "base_ids": base["机组编号"].astype(int).tolist(),
        "optional_ids": optional["机组编号"].astype(int).tolist(),
        "n_base": len(base),
        "n_optional": len(optional),
        "n_combinations": 2 ** len(optional),
    }


def build_power_balance_constraint(
    dataframes: Dict[str, pd.DataFrame],
    feasible_units: pd.DataFrame
) -> Dict[str, Any]:
    '''
    Extract power balance and reserve data for dispatch period t=12.

    Uses:
    - Case_Info.系统负荷 and .系统备用 at t=12
    - Sys_NetInfo.负载分配系数 to allocate load across buses

    Returns:
        Dict containing:
        - 'total_load_mw': total system load at t=12
        - 'total_reserve_mw': system reserve requirement at t=12
        - 'nodal_load_mw': Series mapping node_id → allocated load (MW)
        - 'generation_by_node': Series mapping node_id → total generation (MW)
    '''
    if SHEET_CASE_INFO not in dataframes:
        raise ValueError(f"{SHEET_CASE_INFO} sheet is required")

    case_df = dataframes[SHEET_CASE_INFO]

    # Get t=12 system load and reserve requirement
    t12_row = case_df[case_df["调度时段"] == TIME_SLOT_TARGET]
    if len(t12_row) == 0:
        raise ValueError(f"No data found for dispatch period {TIME_SLOT_TARGET} in {SHEET_CASE_INFO}")

    t12_row = t12_row.iloc[0]
    total_load_mw = float(t12_row["系统负荷"])
    total_reserve_mw = float(t12_row["系统备用"])

    # Allocate load to nodes using Sys_NetInfo.负载分配系数
    if SHEET_SYS_NETINFO not in dataframes:
        raise ValueError(f"{SHEET_SYS_NETINFO} sheet is required for load allocation")

    net_df = dataframes[SHEET_SYS_NETINFO]

    # Filter to load nodes only
    load_nodes = net_df[net_df["是否为负载节点(1是，0否)"] == True].copy()

    # Normalize load coefficients to sum to 1.0 (if they don't already)
    coeff_sum = load_nodes["负载分配系数"].sum()
    if abs(coeff_sum - 1.0) > 1e-6:
        # Warn but normalize
        load_nodes["负载分配系数"] = load_nodes["负载分配系数"] / coeff_sum

    # Allocate total load to each load node
    nodal_load_mw = load_nodes.set_index("节点编号")["负载分配系数"] * total_load_mw

    # Generation by node: sum of unit outputs connected to each node
    if SHEET_SYS_THUNITINFO not in dataframes:
        raise ValueError(f"{SHEET_SYS_THUNITINFO} sheet is required for generation mapping")

    # Map units to nodes and aggregate
    unit_to_node = feasible_units.set_index("机组编号")["节点编号"]

    # For now, just return structure — actual constraint building happens in optimizer
    return {
        "total_load_mw": total_load_mw,
        "total_reserve_mw": total_reserve_mw,
        "nodal_load_mw": nodal_load_mw,
        "generation_by_node": None,  # Will be computed during optimization
    }


def build_line_flow_constraints(
    dataframes: Dict[str, pd.DataFrame],
    feasible_units: pd.DataFrame
) -> Dict[str, Any]:
    '''
    Build line flow constraints using PTDF matrix (Gama).

    Uses:
    - Gama matrix: maps nodal injection → line flows
    - Sys_NetInfo: to map node IDs to BusX columns
    - Sys_Line: to get line capacities

    Returns:
        Dict containing:
        - 'ptdf_matrix': numpy array of PTDF coefficients
        - 'line_capacities_mw': Series mapping line_id → capacity
        - 'line_ids': list of line IDs
        - 'bus_ids': list of bus IDs corresponding to PTDF columns
    '''
    if SHEET_GAMA not in dataframes:
        raise ValueError(f"{SHEET_GAMA} sheet is required for line flow constraints")

    gama_df = dataframes[SHEET_GAMA]

    # Extract PTDF matrix
    # First column is LineID, remaining columns are BusX
    ptdf_columns = [col for col in gama_df.columns if col.startswith("Bus") or col.isdigit()]
    if not ptdf_columns:
        # Try alternative: columns named by node ID (e.g., "1", "2", etc.)
        # Check Sys_NetInfo for node IDs
        if SHEET_SYS_NETINFO in dataframes:
            net_df = dataframes[SHEET_SYS_NETINFO]
            node_ids = net_df["节点编号"].dropna().astype(int).tolist()
            ptdf_columns = [str(node_id) for node_id in node_ids]
            # Verify these columns exist in Gama
            ptdf_columns = [col for col in ptdf_columns if col in gama_df.columns]

    if not ptdf_columns:
        raise ValueError(f"Could not identify PTDF bus columns in {SHEET_GAMA}")

    # Extract PTDF matrix (rows = lines, columns = buses)
    ptdf_matrix = gama_df[ptdf_columns].values

    # Get line IDs from first column
    line_id_col = gama_df.columns[0]
    line_ids = gama_df[line_id_col].tolist()

    # Get bus IDs (from column names)
    bus_ids = ptdf_columns

    # Get line capacities from Sys_Line
    if SHEET_SYS_LINE not in dataframes:
        raise ValueError(f"{SHEET_SYS_LINE} sheet is required for line capacities")

    line_df = dataframes[SHEET_SYS_LINE]

    # Map line IDs: Sys_Line.传输线编号 → Gama line identifiers
    # Assume Gama line IDs are strings like "Line1", "Line2", etc.
    # and Sys_Line.传输线编号 are integers 1,2,3...
    line_capacities_mw = {}
    for idx, row in line_df.iterrows():
        line_id = int(row["传输线编号"])
        # Match with Gama: "Line{line_id}" or just {line_id}
        gama_line_id = f"Line{line_id}"
        if gama_line_id in line_ids:
            line_capacities_mw[gama_line_id] = float(row["传输线容量(MW)"])
        else:
            # Try direct integer match
            if line_id in line_ids:
                line_capacities_mw[line_id] = float(row["传输线容量(MW)"])

    # Convert to Series
    line_capacities_series = pd.Series(line_capacities_mw)

    return {
        "ptdf_matrix": ptdf_matrix,
        "line_capacities_mw": line_capacities_series,
        "line_ids": line_ids,
        "bus_ids": bus_ids,
    }


if __name__ == "__main__":
    '''
    Self-test block: validate constraint building logic.
    '''
    try:
        # Import data_loader dynamically
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent.parent))

        from src.data_loader import load_all_sheets

        # Load data
        dataframes = load_all_sheets()

        # Test feasible units
        feasible_units = get_feasible_units_at_t12(dataframes)
        print(f"Found {len(feasible_units)} feasible units at t=12")

        # Test power balance
        pb_result = build_power_balance_constraint(dataframes, feasible_units)
        print(f"Power balance: load={pb_result['total_load_mw']:.2f} MW, reserve={pb_result['total_reserve_mw']:.2f} MW")

        # Test line flow constraints
        lf_result = build_line_flow_constraints(dataframes, feasible_units)
        print(f"Line flow constraints: {len(lf_result['line_ids'])} lines, {len(lf_result['bus_ids'])} buses")

        # Basic assertions
        assert len(feasible_units) > 0, "No feasible units found"
        assert pb_result["total_load_mw"] > 0, "Load must be positive"
        assert len(lf_result["line_ids"]) > 0, "No lines found for flow constraints"

        print("All self-tests passed.")

    except Exception as e:
        print(f"Self-test failed: {e}")
        import traceback
        traceback.print_exc()
        raise
