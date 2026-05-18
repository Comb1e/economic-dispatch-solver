### Sheet: `Sys_Info` (CONFIG)

**Summary:** Global system configuration parameters — defines dimensional scales (e.g., number of time periods, units, nodes) and fixed simulation settings.

| Column         | Type   | Meaning                                                                 | Role   | Caveats                                                                 |
|----------------|--------|-------------------------------------------------------------------------|--------|-------------------------------------------------------------------------|
| `时段个数`     | string | Header label for the *next row*; not data — indicates the category of the value below | IRRELEVANT | This is a descriptive header, not a data column. Values like `"火电机组个数"` are labels, not content. |
| `24`           | number | Actual value: total number of dispatch time periods (e.g., 24 hours)    | INPUT  | Value `24` appears in context of `时段个数`, confirming it's the count of time slots — critical for indexing `Case_Info`. |

### Sheet: `Sys_NetInfo` (DIMENSION)

**Summary:** Static description of the power network’s topology and node attributes — identifies buses, their roles (generation vs. load), and load distribution weights.

| Column                      | Type    | Meaning                                                                 | Role   | Caveats                                                                 |
|-----------------------------|---------|-------------------------------------------------------------------------|--------|-------------------------------------------------------------------------|
| `节点编号`                  | number  | Unique integer identifier for each bus (node) in the network           | KEY    | Examples `1,2,3,...` confirm numeric identity; used to join with `Sys_ThUnitInfo`.`节点编号` and `Sys_Line`. |
| `节点名称`                  | string  | Human-readable bus identifier (e.g., `"Bus001"`)                        | LABEL  | Consistent naming convention; used for display/reporting, not computation. |
| `是否为负载节点(1是，0否)`    | boolean | Flag indicating whether the node consumes load (`1`) or is purely generation/interconnection (`0`) | FILTER | Values `0`, `1` → type refined from `string` to `boolean`; essential for load allocation logic. |
| `负载分配系数`              | number  | Proportion of total system load assigned to this node (per `Sys_NetInfo`) | INPUT  | Values like `0.024` and `0` imply normalized coefficients summing to 1 across load nodes — verify in code. |

### Sheet: `Sys_ThUnitInfo` (DIMENSION)

**Summary:** Thermal generator unit master data — physical, economic, and operational characteristics required for unit commitment and economic dispatch.

| Column                      | Type    | Meaning                                                                 | Role   | Caveats                                                                 |
|-----------------------------|---------|-------------------------------------------------------------------------|--------|-------------------------------------------------------------------------|
| `机组编号`                  | number  | Unique integer ID for each thermal unit                                | KEY    | Values `1,2,3,...` — primary key for joining with `Case_Info` (via time-indexed output) and `Sys_NetInfo`. |
| `节点编号`                  | number  | Bus (node) where this unit is physically connected                     | KEY    | Foreign key into `Sys_NetInfo`.`节点编号`; enables power flow modeling. |
| `机组名称`                  | string  | Human-readable unit identifier (e.g., `"Unit001"`)                       | LABEL  | For reporting; no computational role.                                    |
| `机组类型`                  | string  | Technology classification (e.g., `"燃煤机组"` = coal-fired)            | FILTER | Monomorphic in sample (`"燃煤机组"`), but may vary — treat as categorical filter for sensitivity analysis. |
| `最小出力(MW)`              | number  | Minimum stable active power output (MW)                                 | INPUT  | Critical lower bound constraint in ED optimization.                    |
| `最大出力(MW)`              | number  | Maximum active power output (MW)                                        | INPUT  | Critical upper bound constraint in ED optimization.                    |
| `最小开机时间(h)`           | number  | Minimum consecutive hours unit must remain ON once started             | INPUT  | Used in UC (unit commitment), not pure ED — but informs feasible status at t=12. |
| `最小关机时间(h)`           | number  | Minimum consecutive hours unit must remain OFF once shut down          | INPUT  | Same as above — relevant for status feasibility at target time.        |
| `冷启动时间(h)`             | number  | Hours required to bring unit online from cold state                    | INPUT  | Informs startup eligibility — affects whether unit can be online at t=12. |
| `热启动费用($)`             | number  | Fixed cost to restart unit from warm state                              | INPUT  | Startup cost component — relevant if unit status changes near t=12.    |
| `冷启动费用($)`             | number  | Fixed cost to restart unit from cold state                              | INPUT  | Higher than hot start; impacts UC decision tree.                        |
| `爬升速率(MW/h)`            | number  | Maximum rate of change of output (ramp-up/down)                        | INPUT  | Constraint on how fast output can adjust between adjacent time steps.  |
| `是否有首末开机约束`        | boolean | Whether unit has mandatory ON/OFF constraints at first/last period      | FILTER | All examples `0` → likely inactive; still a valid config flag.        |
| `燃料费用曲线二次项系数`    | number  | Quadratic coefficient `a` in fuel cost function `C(P) = a·P² + b·P + c` | INPUT  | Core economic parameter for ED objective (minimize total fuel cost).   |
| `燃料费用曲线一次项系数`    | number  | Linear coefficient `b` in fuel cost function                           | INPUT  | Same as above.                                                         |
| `燃料费用曲线常数项`        | number  | Constant term `c` in fuel cost function                                | INPUT  | Same as above.                                                         |
| `燃料费用分段数`            | number  | Number of linear/polynomial segments in cost model (here: `3`)          | INPUT  | Suggests piecewise quadratic cost — implies need for SOS2 or binary modeling in solver. |
| `机组初始状态`              | number  | Net number of hours unit has been ON (>0) or OFF (<0) at t=0           | INPUT  | `5`, `3`, `-1` → positive = currently ON and must stay ON ≥5h; negative = OFF and must stay OFF ≥|h|. Critical for t=12 feasibility. |
| `机组初始发电量`            | number  | Active power output (MW) at t=0                                         | INPUT  | Must satisfy `[最小出力, 最大出力]`; anchors ramping constraints into t=12. |

### Sheet: `Sys_Line` (DIMENSION)

**Summary:** Transmission line parameters — physical limits and electrical properties governing power flow feasibility.

| Column                | Type    | Meaning                                                                 | Role   | Caveats                                                                 |
|-----------------------|---------|-------------------------------------------------------------------------|--------|-------------------------------------------------------------------------|
| `传输线编号`          | number  | Unique integer ID for each transmission line                             | KEY    | Values `1,2,3,...` — used to index `Gama` matrix rows.                 |
| `起始节点编号`        | number  | Source bus ID (from `Sys_NetInfo`.`节点编号`)                          | KEY    | Part of line topology definition; joins to `Sys_NetInfo`.              |
| `终止节点编号`        | number  | Destination bus ID (from `Sys_NetInfo`.`节点编号`)                     | KEY    | Same as above.                                                          |
| `传输线名称`          | string  | Human-readable line identifier (e.g., `"Line001"`)                      | LABEL  | For reporting only.                                                    |
| `传输线容量(MW)`      | number  | Thermal rating — maximum absolute power flow allowed (MW)               | INPUT  | Hard constraint in DC/AC power flow models.                             |
| `传输线导纳(s)`       | number  | Magnitude of admittance (siemens); used in DC power flow approximations | INPUT  | Values like `40.00`, `125.00` suggest per-unit or scaled values — verify base MVA. |

### Sheet: `Case_Info` (FACT)

**Summary:** Time-series system-level demand and reserve requirements — one row per dispatch period (e.g., hourly), defining the primary external drivers for economic dispatch.

| Column         | Type    | Meaning                                                                 | Role   | Caveats                                                                 |
|----------------|---------|-------------------------------------------------------------------------|--------|-------------------------------------------------------------------------|
| `调度时段`     | number  | Time index (1-based hour: 1 = hour 1, ..., 12 = noon)                   | KEY    | Matches `时段个数`=24 → supports indexing up to `24`; t=12 is target. |
| `系统负荷`     | number  | Total active power demand (MW) for the system at that time              | INPUT  | Primary equality constraint: sum of generator outputs = this + losses.  |
| `系统备用`     | number  | Required spinning/non-spinning reserve (MW), typically ~10% of load     | INPUT  | Must be covered by online units’ headroom (`最大出力 − 当前出力`).     |

### Sheet: `Gama` (LOOKUP)

**Summary:** Power transfer distribution factor (PTDF) matrix — maps changes in nodal injection (MW) to resulting line flows (MW), enabling linearized DC power flow.

| Column         | Type    | Meaning                                                                 | Role   | Caveats                                                                 |
|----------------|---------|-------------------------------------------------------------------------|--------|-------------------------------------------------------------------------|
| `(unnamed_col_A)` | string  | Row label: transmission line identifier (e.g., `"Line1"`) — matches `Sys_Line`.`传输线编号` | KEY    | Not a data column — serves as index; corresponds to `Sys_Line`.`传输线编号` (1→Line1, etc.). |
| `Bus1`–`Bus31` | number  | PTDF coefficient: Δ line flow (MW) per Δ injection (MW) at given bus   | INPUT  | Values are floats (e.g., `0.3056`, `8.67362E-17`); sparse structure visible; critical for line flow constraints in ED. |

## Cross-Sheet Relationships

| From (sheet.column)           | To (sheet.column)              | Type      | Note                                                                 |
|------------------------------|--------------------------------|-----------|----------------------------------------------------------------------|
| `Sys_ThUnitInfo`.`节点编号`   | `Sys_NetInfo`.`节点编号`       | 1-to-1    | Units are connected to specific buses; enables nodal generation assignment. |
| `Sys_Line`.`起始节点编号`     | `Sys_NetInfo`.`节点编号`       | partial   | Not all nodes appear as start/end points — expected in radial/mesh networks. |
| `Sys_Line`.`终止节点编号`     | `Sys_NetInfo`.`节点编号`       | partial   | Same as above.                                                       |
| `Sys_Line`.`传输线编号`       | `Gama`.`(unnamed_col_A)`       | 1-to-1    | Line IDs align directly: `"Line1"` ↔ `Sys_Line`.`传输线编号`=1.     |
| `Sys_NetInfo`.`节点编号`      | `Gama` column headers (`Bus1`, `Bus2`, ...) | 1-to-1    | Column names `BusX` correspond to `Sys_NetInfo`.`节点编号`=X.        |
| `Case_Info`.`调度时段`        | Implicit time index for `Sys_ThUnitInfo` output | —         | No explicit time column in `Sys_ThUnitInfo`; its parameters are static — only `Case_Info` provides time-varying demand. |

| Path                         | Description                              |
|------------------------------|------------------------------------------|
| `./input_data/P6.xls`        | Power system dataset for economic dispatch: network, units, demand, and PTDF data. |

## Key Takeaways

- **t=12 is an index, not a timestamp**: `Case_Info`.`调度时段` = `12` refers to the 12th time step (likely hour 12), not a clock time — ensure your solver indexes correctly using `Sys_Info`.`时段个数` = 24.
- **PTDF matrix is dense and bus-aligned**: `Gama` columns `Bus1`–`Bus31` map 1:1 to `Sys_NetInfo`.`节点编号`; rows map 1:1 to `Sys_Line`.`传输线编号`. This matrix is essential for converting generator outputs → line flows → enforce `Sys_Line`.`传输线容量(MW)`.
- **Initial unit status constrains t=12 feasibility**: `Sys_ThUnitInfo`.`机组初始状态` (e.g., `5`, `-1`) and `机组初始发电量` define hard constraints on which units can be online and at what output at t=12 — ignore these and you’ll violate min-up/min-down or ramping.
- **Fuel cost is piecewise quadratic**: `燃料费用分段数` = `3` signals non-convex cost curves — standard quadratic ED solvers may fail unless reformulated (e.g., using piecewise linearization or MILP with SOS2).
- **Load is allocated via `负载分配系数`**: Total `系统负荷` from `Case_Info` must be distributed across load nodes using `Sys_NetInfo`.`负载分配系数`, then balanced against generation injections — do not assume uniform or flat load distribution.

## Input Files

Raw input files are available at these paths:

- `input_data\P6.xls`
