'''
data_loader.py
Loads and validates all sheets from P6.xls into typed, indexed DataFrames.
Handles cross-sheet relationships and type conversions per schema specifications.
'''
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Dict, Any, Optional

# Import constants to get INPUT_PATH and sheet names
try:
    from src.constants import INPUT_PATH, SHEET_NAMES
except ImportError:
    # Fallback for when constants aren't available yet
    INPUT_PATH = "input_data/P6.xls"
    SHEET_NAMES = {
        "Sys_Info": "Sys_Info",
        "Sys_NetInfo": "Sys_NetInfo",
        "Sys_ThUnitInfo": "Sys_ThUnitInfo",
        "Sys_Line": "Sys_Line",
        "Case_Info": "Case_Info",
        "Gama": "Gama"
    }


def load_all_sheets() -> Dict[str, pd.DataFrame]:
    '''
    Load and validate all required sheets from the input Excel file.

    Returns:
        Dict mapping sheet names to validated DataFrames with correct dtypes.
    '''
    # Load all sheets
    try:
        xls = pd.ExcelFile(INPUT_PATH, engine='xlrd')
    except FileNotFoundError:
        raise FileNotFoundError(f"Input file not found: {INPUT_PATH}")

    dataframes = {}

    # Load Sys_Info sheet
    if "Sys_Info" in xls.sheet_names:
        df_sys_info = xls.parse(SHEET_NAMES["Sys_Info"])
        # Clean up Sys_Info: it has header labels in first column and values in second
        # Convert to dictionary-like structure
        sys_info_dict = {}
        for _, row in df_sys_info.iterrows():
            if len(row) >= 2 and pd.notna(row.iloc[0]) and pd.notna(row.iloc[1]):
                key = str(row.iloc[0]).strip()
                value = row.iloc[1]
                # Try to convert numeric values
                if isinstance(value, (int, float)) and not np.isnan(value):
                    sys_info_dict[key] = value
                else:
                    sys_info_dict[key] = value
        # Create a simple DataFrame with system info
        dataframes["Sys_Info"] = pd.DataFrame([sys_info_dict])

    # Load Sys_NetInfo sheet
    if "Sys_NetInfo" in xls.sheet_names:
        df_netinfo = xls.parse(SHEET_NAMES["Sys_NetInfo"])
        # Handle column name normalization
        df_netinfo.columns = [col.strip() for col in df_netinfo.columns]

        # Convert boolean column: "是否为负载节点(1是，0否)"
        bool_col_name = "是否为负载节点(1是，0否)"
        if bool_col_name in df_netinfo.columns:
            # Convert to boolean: 1->True, 0->False, others->NaN then drop
            df_netinfo[bool_col_name] = pd.to_numeric(df_netinfo[bool_col_name], errors='coerce')
            df_netinfo[bool_col_name] = df_netinfo[bool_col_name].map({1: True, 0: False})

        # Ensure numeric columns are properly typed
        numeric_cols = ["节点编号", "负载分配系数"]
        for col in numeric_cols:
            if col in df_netinfo.columns:
                df_netinfo[col] = pd.to_numeric(df_netinfo[col], errors='coerce')

        dataframes["Sys_NetInfo"] = df_netinfo

    # Load Sys_ThUnitInfo sheet
    if "Sys_ThUnitInfo" in xls.sheet_names:
        df_unitinfo = xls.parse(SHEET_NAMES["Sys_ThUnitInfo"])
        df_unitinfo.columns = [col.strip() for col in df_unitinfo.columns]

        # Convert numeric columns
        numeric_cols = [
            "机组编号", "节点编号", "最小出力(MW)", "最大出力(MW)",
            "最小开机时间(h)", "最小关机时间(h)", "冷启动时间(h)",
            "热启动费用($)", "冷启动费用($)", "爬升速率(MW/h)",
            "燃料费用曲线二次项系数", "燃料费用曲线一次项系数",
            "燃料费用曲线常数项", "燃料费用分段数",
            "机组初始状态", "机组初始发电量"
        ]

        for col in numeric_cols:
            if col in df_unitinfo.columns:
                df_unitinfo[col] = pd.to_numeric(df_unitinfo[col], errors='coerce')

        dataframes["Sys_ThUnitInfo"] = df_unitinfo

    # Load Sys_Line sheet
    if "Sys_Line" in xls.sheet_names:
        df_line = xls.parse(SHEET_NAMES["Sys_Line"])
        df_line.columns = [col.strip() for col in df_line.columns]

        # Convert numeric columns
        numeric_cols = [
            "传输线编号", "起始节点编号", "终止节点编号", "传输线容量(MW)", "传输线导纳(s)"
        ]

        for col in numeric_cols:
            if col in df_line.columns:
                df_line[col] = pd.to_numeric(df_line[col], errors='coerce')

        dataframes["Sys_Line"] = df_line

    # Load Case_Info sheet
    if "Case_Info" in xls.sheet_names:
        df_case = xls.parse(SHEET_NAMES["Case_Info"])
        df_case.columns = [col.strip() for col in df_case.columns]

        # Convert numeric columns
        numeric_cols = ["调度时段", "系统负荷", "系统备用"]
        for col in numeric_cols:
            if col in df_case.columns:
                df_case[col] = pd.to_numeric(df_case[col], errors='coerce')

        dataframes["Case_Info"] = df_case

    # Load Gama sheet
    if "Gama" in xls.sheet_names:
        df_gama = xls.parse(SHEET_NAMES["Gama"])

        # Handle unnamed first column (line identifiers)
        if "Unnamed: 0" in df_gama.columns:
            # Rename first column to "LineID" or similar
            df_gama = df_gama.rename(columns={"Unnamed: 0": "LineID"})

        # Convert numeric columns (all except LineID)
        numeric_cols = [col for col in df_gama.columns if col != "LineID"]
        for col in numeric_cols:
            df_gama[col] = pd.to_numeric(df_gama[col], errors='coerce')

        dataframes["Gama"] = df_gama

    return dataframes


def validate_data_integrity(dataframes: Dict[str, pd.DataFrame]) -> None:
    '''
    Validate cross-sheet relationships and data integrity.

    Checks:
    - All required sheets are present
    - Key columns exist and have appropriate data types
    - Cross-sheet joins are possible (e.g., Sys_ThUnitInfo.节点编号 exists in Sys_NetInfo.节点编号)
    '''
    required_sheets = ["Sys_Info", "Sys_NetInfo", "Sys_ThUnitInfo", "Sys_Line", "Case_Info", "Gama"]
    missing_sheets = [sheet for sheet in required_sheets if sheet not in dataframes]
    if missing_sheets:
        raise ValueError(f"Missing required sheets: {missing_sheets}")

    # Validate Sys_NetInfo keys
    if "Sys_NetInfo" in dataframes:
        netinfo = dataframes["Sys_NetInfo"]
        if "节点编号" not in netinfo.columns:
            raise ValueError("Sys_NetInfo must contain '节点编号' column")

        # Check for duplicate node IDs
        if netinfo["节点编号"].duplicated().any():
            raise ValueError("Sys_NetInfo contains duplicate '节点编号'")

    # Validate Sys_ThUnitInfo keys
    if "Sys_ThUnitInfo" in dataframes:
        unitinfo = dataframes["Sys_ThUnitInfo"]
        if "机组编号" not in unitinfo.columns:
            raise ValueError("Sys_ThUnitInfo must contain '机组编号' column")
        if "节点编号" not in unitinfo.columns:
            raise ValueError("Sys_ThUnitInfo must contain '节点编号' column")

        # Check join compatibility with Sys_NetInfo
        if "Sys_NetInfo" in dataframes:
            netinfo = dataframes["Sys_NetInfo"]
            unit_nodes = set(unitinfo["节点编号"].dropna())
            net_nodes = set(netinfo["节点编号"].dropna())
            if not unit_nodes.issubset(net_nodes):
                missing_nodes = unit_nodes - net_nodes
                raise ValueError(f"Sys_ThUnitInfo references nodes not in Sys_NetInfo: {missing_nodes}")

    # Validate Sys_Line keys
    if "Sys_Line" in dataframes:
        lineinfo = dataframes["Sys_Line"]
        if "传输线编号" not in lineinfo.columns:
            raise ValueError("Sys_Line must contain '传输线编号' column")
        if "起始节点编号" not in lineinfo.columns:
            raise ValueError("Sys_Line must contain '起始节点编号' column")
        if "终止节点编号" not in lineinfo.columns:
            raise ValueError("Sys_Line must contain '终止节点编号' column")

    # Validate Gama matrix alignment
    if "Gama" in dataframes and "Sys_NetInfo" in dataframes:
        gama = dataframes["Gama"]
        netinfo = dataframes["Sys_NetInfo"]

        # Check that Gama has Bus columns matching Sys_NetInfo.节点编号
        bus_columns = [f"Bus{int(node)}" for node in netinfo["节点编号"].dropna()]
        # Also check for Bus1, Bus2, etc. format
        gama_bus_cols = [col for col in gama.columns if col.startswith("Bus") and col[3:].isdigit()]

        if not gama_bus_cols:
            # Try alternative naming: Bus1, Bus2, ... Bus31
            expected_buses = [f"Bus{int(node)}" for node in netinfo["节点编号"].dropna()]
            available_buses = [col for col in gama.columns if col in expected_buses]
            if len(available_buses) < len(expected_buses) * 0.8:  # Allow some missing
                raise ValueError(f"Gama matrix missing expected bus columns. Expected: {expected_buses[:5]}..., Available: {gama.columns.tolist()[:10]}")


def get_t12_demand_and_reserve(dataframes: Dict[str, pd.DataFrame]) -> tuple[float, float]:
    '''
    Extract system demand and reserve requirements for time slot 12.

    Returns:
        tuple: (system_load_mw, system_reserve_mw)
    '''
    if "Case_Info" not in dataframes:
        raise ValueError("Case_Info sheet is required to get t=12 demand and reserve")

    case_info = dataframes["Case_Info"]

    # Find row where 调度时段 == 12
    t12_row = case_info[case_info["调度时段"] == 12]

    if len(t12_row) == 0:
        raise ValueError("No data found for dispatch period 12 in Case_Info")

    if len(t12_row) > 1:
        raise ValueError("Multiple rows found for dispatch period 12 in Case_Info")

    t12_row = t12_row.iloc[0]

    system_load = float(t12_row["系统负荷"])
    system_reserve = float(t12_row["系统备用"])

    return system_load, system_reserve


if __name__ == "__main__":
    '''
    Self-test block: load data and validate basic integrity.
    '''
    try:
        # Test loading
        dataframes = load_all_sheets()

        # Test validation
        validate_data_integrity(dataframes)

        # Test t=12 extraction
        load, reserve = get_t12_demand_and_reserve(dataframes)

        print(f"Successfully loaded {len(dataframes)} sheets")
        print(f"t=12 system load: {load} MW, reserve: {reserve} MW")

        # Basic validation checks
        assert "Sys_NetInfo" in dataframes, "Sys_NetInfo not loaded"
        assert "Sys_ThUnitInfo" in dataframes, "Sys_ThUnitInfo not loaded"
        assert "Case_Info" in dataframes, "Case_Info not loaded"

        # Check key columns exist
        assert "节点编号" in dataframes["Sys_NetInfo"].columns, "Sys_NetInfo missing 节点编号"
        assert "机组编号" in dataframes["Sys_ThUnitInfo"].columns, "Sys_ThUnitInfo missing 机组编号"

        print("All self-tests passed.")

    except Exception as e:
        print(f"Self-test failed: {e}")
        raise