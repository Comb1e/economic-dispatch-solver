'''
src/constants.py
Project-wide immutable constants for the Economic Dispatch system.
'''

# Target dispatch time slot (1-based index, e.g., 12 = noon)
TIME_SLOT_TARGET = 12

# Input data path — relative to project root
INPUT_PATH = "input_data/P6.xls"

# Sheet names from P6.xls — exact strings as in Excel workbook
SHEET_SYS_INFO = "Sys_Info"
SHEET_SYS_NETINFO = "Sys_NetInfo"
SHEET_SYS_THUNITINFO = "Sys_ThUnitInfo"
SHEET_SYS_LINE = "Sys_Line"
SHEET_CASE_INFO = "Case_Info"
SHEET_GAMA = "Gama"

# Column name mappings — normalized for internal use
col = {
    "node_id": "节点编号",
    "node_name": "节点名称",
    "is_load_node": "是否为负载节点(1是，0否)",
    "load_coefficient": "负载分配系数",
    "unit_id": "机组编号",
    "unit_name": "机组名称",
    "unit_type": "机组类型",
    "min_output_mw": "最小出力(MW)",
    "max_output_mw": "最大出力(MW)",
    "min_up_time_h": "最小开机时间(h)",
    "min_down_time_h": "最小关机时间(h)",
    "cold_start_time_h": "冷启动时间(h)",
    "hot_start_cost_usd": "热启动费用($)",
    "cold_start_cost_usd": "冷启动费用($)",
    "ramp_rate_mw_per_h": "爬升速率(MW/h)",
    "has_first_last_constraint": "是否有首末开机约束",
    "fuel_cost_a": "燃料费用曲线二次项系数",
    "fuel_cost_b": "燃料费用曲线一次项系数",
    "fuel_cost_c": "燃料费用曲线常数项",
    "fuel_piece_count": "燃料费用分段数",
    "initial_status_hours": "机组初始状态",
    "initial_output_mw": "机组初始发电量",
    "line_id": "传输线编号",
    "from_node_id": "起始节点编号",
    "to_node_id": "终止节点编号",
    "line_name": "传输线名称",
    "line_capacity_mw": "传输线容量(MW)",
    "line_admittance_s": "传输线导纳(s)",
    "time_slot": "调度时段",
    "system_load_mw": "系统负荷",
    "system_reserve_mw": "系统备用",
}
