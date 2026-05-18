import pandas as pd
from typing import Dict, Any, Optional

# Defensive import block for Dash and Plotly
def _import_dash_and_plotly():
    try:
        import dash
        from dash import html, dcc
        import plotly.express as px
        return dash, html, dcc, px
    except ImportError as e:
        raise ImportError(
            "Dash and Plotly are required for visualization. "
            "Install them with: pip install dash plotly pandas numpy"
        ) from e


def create_dispatch_dashboard(
    optimization_result: Dict[str, Any],
    unit_data: pd.DataFrame,
    line_data: pd.DataFrame,
    gama_matrix: pd.DataFrame,
    net_info: pd.DataFrame,
    case_info_t12: pd.Series,
) -> 'dash.Dash':
    """
    Generates a Dash dashboard with interactive visualizations for economic dispatch results.

    Args:
        optimization_result: Dictionary containing 'unit_outputs' (pd.Series), 'total_cost', 'line_flows', 'solver_status'
        unit_data: DataFrame from Sys_ThUnitInfo (with '机组编号', '机组名称', '燃料费用曲线二次项系数', etc.)
        line_data: DataFrame from Sys_Line (with '传输线编号', '传输线名称', '传输线容量(MW)')
        gama_matrix: PTDF matrix (index=lines, columns=buses)
        net_info: DataFrame from Sys_NetInfo (with '节点编号', '节点名称', '是否为负载节点(1是，0否)', '负载分配系数')
        case_info_t12: Series from Case_Info for t=12 (with '系统负荷', '系统备用')

    Returns:
        Dash app instance ready for run_server().
    """
    # Import Dash components only when needed — avoids hard dependency at module level
    dash, html, dcc, px = _import_dash_and_plotly()

    # --- Extract key outputs ---
    unit_outputs = optimization_result.get("unit_outputs", pd.Series(dtype=float))
    total_cost = optimization_result.get("total_cost", 0.0)
    line_flows = optimization_result.get("line_flows", pd.Series(dtype=float))
    solver_status = optimization_result.get("solver_status", "unknown")

    # --- Unit Output Bar Chart ---
    unit_df = pd.DataFrame()
    if not unit_outputs.empty:
        unit_df = unit_data[unit_data["机组编号"].isin(unit_outputs.index)].copy()
        unit_df["Optimal_Output_MW"] = unit_df["机组编号"].map(unit_outputs)
        
        # Cost per unit estimate (quadratic approximation at output point)
        # C(P) = a*P² + b*P + c
        unit_df["Estimated_Cost_$"] = (
            unit_df["燃料费用曲线二次项系数"] * unit_df["Optimal_Output_MW"] ** 2
            + unit_df["燃料费用曲线一次项系数"] * unit_df["Optimal_Output_MW"]
            + unit_df["燃料费用曲线常数项"]
        )
        
        fig_unit_output = px.bar(
            unit_df,
            x="机组名称",
            y="Optimal_Output_MW",
            title="Optimal Generation Output per Thermal Unit (MW)",
            labels={"机组名称": "Unit", "Optimal_Output_MW": "Output (MW)"},
            color="Estimated_Cost_$",
            color_continuous_scale="Viridis",
        )
        fig_unit_output.update_layout(xaxis_tickangle=-45)
    else:
        fig_unit_output = px.bar(title="No unit output data available")

    # --- Line Flow Heatmap / Scatter ---
    if not line_flows.empty and not line_data.empty:
        line_df = line_data[line_data["传输线编号"].isin(line_flows.index)].copy()
        line_df["Optimal_Flow_MW"] = line_df["传输线编号"].map(line_flows)
        
        # Compute line stats
        line_df["Abs_Flow_MW"] = line_df["Optimal_Flow_MW"].abs().fillna(0).clip(lower=0)
        line_df["Utilization_%"] = (
            (line_df["Optimal_Flow_MW"].abs() / line_df["传输线容量(MW)"]) * 100
        ).clip(upper=100)

        fig_line_flow = px.scatter(
            line_df,
            x="传输线名称",
            y="Utilization_%",
            size="Abs_Flow_MW",
            color="Utilization_%",
            color_continuous_scale="RdYlGn_r",
            title="Line Flow Utilization (%)",
            labels={"传输线名称": "Line", "Utilization_%": "Utilization (%)"},
        )
        fig_line_flow.update_layout(xaxis_tickangle=-45)
        
        # Highlight overloaded lines
        overloaded = line_df[line_df["Utilization_%"] > 100]
        if not overloaded.empty:
            fig_line_flow.add_annotation(
                xref="x domain",
                yref="y domain",
                x=0.02,
                y=0.98,
                xanchor="left",
                yanchor="top",
                text=f"⚠ {len(overloaded)} line(s) overloaded",
                showarrow=False,
                bgcolor="rgba(255, 200, 200, 0.8)",
                font=dict(size=12),
            )
    else:
        fig_line_flow = px.scatter(title="No line flow data available")

    # --- Cost Composition Pie Chart ---
    if not unit_outputs.empty and not unit_data.empty:
        cost_by_unit = unit_df.set_index("机组名称")["Estimated_Cost_$"]
        top3_units = cost_by_unit.nlargest(3)
        others = cost_by_unit.sum() - top3_units.sum()
        # Use pd.concat instead of deprecated .append()
        pie_data = pd.concat([
            top3_units.to_frame("Cost").reset_index(),
            pd.DataFrame({"机组名称": ["Others"], "Cost": [others]})
        ], ignore_index=True)
        
        fig_cost_pie = px.pie(
            pie_data,
            names="机组名称",
            values="Cost",
            title="Fuel Cost Contribution (Top-3 + Others)",
        )
    else:
        fig_cost_pie = px.pie(title="No cost data available")

    # --- Summary Metrics Card ---
    load = case_info_t12.get("系统负荷", 0.0)
    reserve_req = case_info_t12.get("系统备用", 0.0)
    total_gen = unit_outputs.sum() if not unit_outputs.empty else 0.0
    reserve_provided = optimization_result.get("reserve_provided", 0.0)
    committed_units = optimization_result.get("committed_units", [])
    n_committed = len(committed_units) if committed_units else 0

    startup_cost = optimization_result.get("startup_cost", 0.0)
    summary_metrics = [
        {"Metric": "Total Generation (MW)", "Value": f"{total_gen:.2f}"},
        {"Metric": "System Load (MW)", "Value": f"{load:.2f}"},
        {"Metric": "Reserve Required (MW)", "Value": f"{reserve_req:.2f}"},
        {"Metric": "Reserve Provided (MW)", "Value": f"{reserve_provided:.2f}"},
        {"Metric": "Generation Cost ($)", "Value": f"{total_cost - startup_cost:,.2f}"},
        {"Metric": "Startup Cost ($/h)", "Value": f"{startup_cost:,.2f}"},
        {"Metric": "Total Fuel Cost ($)", "Value": f"{total_cost:,.2f}"},
        {"Metric": "Committed / Total Units", "Value": f"{n_committed} / 16"},
        {"Metric": "Solver Status", "Value": solver_status},
    ]
    summary_df = pd.DataFrame(summary_metrics)

    # --- App ---
    app = dash.Dash(__name__)
    app.layout = html.Div([
        html.H1("Power System Economic Dispatch Dashboard — t=12", style={"textAlign": "center", "marginBottom": "30px"}),

        # Summary Cards
        html.Div([
            html.H2("Summary Metrics"),
            dash.dash_table.DataTable(
                data=summary_df.to_dict('records'),
                columns=[{"name": i, "id": i} for i in summary_df.columns],
                style_table={"overflowX": "auto"},
                style_cell={"textAlign": "left", "padding": "10px"},
                style_header={"backgroundColor": "#f4f4f4", "fontWeight": "bold"},
            ),
        ], style={"marginBottom": "30px"}),

        # Charts
        html.Div([
            html.Div([
                dcc.Graph(figure=fig_unit_output, style={"height": "50vh"}),
            ], className="six columns"),
            html.Div([
                dcc.Graph(figure=fig_cost_pie, style={"height": "50vh"}),
            ], className="six columns"),
        ], className="row", style={"marginBottom": "30px"}),

        html.Div([
            dcc.Graph(figure=fig_line_flow, style={"height": "60vh"}),
        ], style={"marginBottom": "30px"}),

        # Footer
        html.Footer([
            html.P(
                "Dashboard generated by Power System Economic Dispatch Engine. All plots are interactive.",
                style={"textAlign": "center", "fontSize": "0.9em", "color": "#666"}
            )
        ]),
    ])
    return app


# Inline self-test (requires real input data from ./input_data/)
if __name__ == "__main__":
    # Simulate minimal required inputs for test
    import pandas as pd
    import numpy as np
    
    # Mock unit_data
    unit_data = pd.DataFrame({
        "机组编号": [1, 2, 3],
        "机组名称": ["Unit001", "Unit002", "Unit003"],
        "燃料费用曲线二次项系数": [0.01, 0.02, 0.015],
        "燃料费用曲线一次项系数": [10.0, 8.0, 9.0],
        "燃料费用曲线常数项": [100.0, 120.0, 110.0],
    })
    
    # Mock line_data
    line_data = pd.DataFrame({
        "传输线编号": [1, 2],
        "传输线名称": ["Line001", "Line002"],
        "传输线容量(MW)": [200.0, 150.0],
    })
    
    # Mock net_info
    net_info = pd.DataFrame({
        "节点编号": [1, 2, 3],
        "节点名称": ["Bus001", "Bus002", "Bus003"],
        "是否为负载节点(1是，0否)": [1, 0, 1],
        "负载分配系数": [0.4, 0.0, 0.6],
    })
    
    # Mock case_info_t12
    case_info_t12 = pd.Series({"系统负荷": 500.0, "系统备用": 50.0})
    
    # Mock optimization result
    optimization_result = {
        "unit_outputs": pd.Series([200.0, 150.0, 150.0], index=[1, 2, 3]),
        "total_cost": 4250.0,
        "line_flows": pd.Series([180.0, 140.0], index=[1, 2]),
        "solver_status": "optimal",
    }
    
    # Build dashboard
    dashboard = create_dispatch_dashboard(
        optimization_result,
        unit_data,
        line_data,
        pd.DataFrame(),  # gama_matrix unused in this mock
        net_info,
        case_info_t12,
    )
    
    # Smoke test: ensure no crash and basic structure
    import dash
    assert isinstance(dashboard, dash.Dash), "Expected Dash app"
    assert dashboard.layout is not None, "Dashboard must have layout"
    print("Visualizer self-test passed.")
