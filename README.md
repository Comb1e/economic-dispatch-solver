# 电力系统经济调度求解器 / Power System Economic Dispatch Solver

运筹学课程大作业 —— 确定性单时段（t=12，中午 12 点）电力系统经济调度优化。（某学校自动化 2401 第七组）

## 问题描述

电力系统经济调度的目标：在满足系统物理约束与各机组运行约束的前提下，使总运行成本最低。

约束包括：

- **系统约束**：系统负荷需求、备用需求、传输线容量（PTDF 直流潮流）
- **机组约束**：最小开关机时间、爬坡速率、出力上下限

本求解器在给定各机组初始启停状态的前提下，通过**机组组合（Unit Commitment）**确定中午 12 点最优启停方案，并通过**经济分配（Economic Dispatch）**得到各机组最优出力。

## 项目结构

```
v4/
├── main.py                 # 主入口，编排完整流水线
├── src/
│   ├── constants.py        # 全局常量（时段、路径、汉字列名映射）
│   ├── data_loader.py      # 解析 P6.xls 数据文件
│   ├── constraints.py      # 约束构建（可行机组过滤、功率平衡、线路潮流）
│   ├── optimizer.py        # 优化求解（Pyomo + IPOPT，UC枚举 + 二次规划）
│   └── visualizer.py       # Dash 交互式可视化仪表板
├── input_data/
│   └── P6.xls              # 输入数据（6个工作表）
├── output/                 # 输出结果（自动生成）
│   ├── dispatch_t12.csv
│   ├── dispatch_t12.xlsx
│   └── optimization_log.txt
├── user_prompt.md          # 原始作业要求
├── CLAUDE.md               # 项目开发文档（面向 AI 辅助开发）
└── README.md
```

## 环境配置

```bash
# 安装 Pyomo（优化建模）
pip install pyomo

# 安装 IPOPT 求解器（必需——目标函数为二次型，GLPK/CBC 无法处理）
conda install -c conda-forge ipopt

# 其他依赖
pip install pandas numpy plotly dash openpyxl xlrd
```

> **注意**：输入文件为 `.xls` 格式，必须使用 `xlrd` 引擎读取，`openpyxl` 不兼容。

## 运行

```bash
python main.py
```

流水线依次执行：

1. 加载 `P6.xls` 数据
2. 筛选 t=12 时刻可行机组（爬坡可达 + 启停时间约束）
3. 构建约束（功率平衡、备用、PTDF 线路潮流）
4. UC 枚举 + ED 二次规划求解
5. 导出 CSV / Excel
6. 启动 Dash 仪表板 `http://127.0.0.1:8050`

也可单独测试各模块：

```bash
python src/data_loader.py
python src/constraints.py
python src/optimizer.py
python src/visualizer.py
```

## 算法说明

### 机组组合（UC）

- 将可行机组分为**基础机组**（t=0 已开机，启停成本已沉没）和**候选机组**（t=0 离线，可启动）
- 枚举 `2^n` 种候选机组组合
- 每种组合叠加摊分启动成本（`热启动费用 / max(最小开机时间, 1)`）
- 选择总成本最低的组合

### 经济分配（ED）

对每种机组组合，求解二次规划（QP）：

**目标函数**：$$\min \sum_i (a_i P_i^2 + b_i P_i + c_i)$$

**约束**：

- 出力上下界（含爬坡约束）：$$P_i^{\min} \leq P_i \leq P_i^{\max}$$
- 功率平衡（等式）：$$\sum_i P_i = P_{\text{load}}$$
- 备用容量：$$\sum_i (P_i^{\max} - P_i) \geq R$$
- PTDF 线路潮流：$$-F_l^{\max} \leq \sum_b H_{l,b} \cdot (G_b - D_b) \leq F_l^{\max}$$

### 求解器

使用 **IPOPT**（内点法），适合中等规模非线性规划。问题规模约 16 变量、56 约束。

## 输入数据说明

`P6.xls` 包含 6 个工作表：

| 工作表           | 内容                                          |
| ---------------- | --------------------------------------------- |
| `Sys_Info`       | 系统基本信息                                  |
| `Sys_NetInfo`    | 31 节点网络拓扑及负载分配系数                 |
| `Sys_ThUnitInfo` | 15 台机组参数（成本曲线、爬坡率、启停时间等） |
| `Sys_Line`       | 39 条传输线容量及导纳                         |
| `Case_Info`      | 24 时段负荷/备用需求（本题取 t=12）           |
| `Gama`           | 39×31 PTDF 矩阵（注入转移分布因子）           |

## 输出结果

| 文件                   | 内容                                                  |
| ---------------------- | ----------------------------------------------------- |
| `dispatch_t12.csv`     | 各机组最优出力（MW）、燃料成本、边际成本、系统 Lambda |
| `dispatch_t12.xlsx`    | 同上，Excel 格式                                      |
| `optimization_log.txt` | 优化过程日志                                          |
| Dash 仪表板            | 机组出力柱状图、线路利用率散点图、成本饼图、汇总指标  |
