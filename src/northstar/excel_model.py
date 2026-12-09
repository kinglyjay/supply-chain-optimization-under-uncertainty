"""Build the live Excel version of the Layer 1 LP.

Every constraint, cost and check is a live Excel formula. Decision cells hold the
HiGHS solution as values. The workbook recalculates and re-checks itself if an
input or decision changes, but it won't re-optimize by itself: see the Guide sheet.
"""
import json
import re
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference, ScatterChart, Series
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as L

from northstar.assumptions import all_rows
from northstar.data.schema import TABLES

FONT = "Arial"
HEAD_FILL = PatternFill("solid", fgColor="1F3864")
SUB_FILL = PatternFill("solid", fgColor="D9E2F3")
DECISION_FILL = PatternFill("solid", fgColor="FFF2CC")
GREY_FILL = PatternFill("solid", fgColor="E7E6E6")
BLUE, GREEN, BLACK = "0000FF", "008000", "000000"
NUM = "#,##0.00;(#,##0.00);-"
NUM4 = "#,##0.0000;(#,##0.0000);-"
RESIDUAL = "0.000000;-0.000000;-"
FIRST_DAY_COL = 5  # column E
DAYS = list(range(1, 22))


def day_col(day):
    return L(FIRST_DAY_COL + day - 1)


def text(cell, value, bold=False, color=BLACK, size=10, wrap=False, fill=None, fmt=None, italic=False):
    cell.value = value
    cell.font = Font(name=FONT, bold=bold, color=color, size=size, italic=italic)
    if wrap:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    if fill:
        cell.fill = fill
    if fmt:
        cell.number_format = fmt
    return cell


def header_row(ws, row, values, start=1):
    for i, value in enumerate(values):
        text(ws.cell(row, start + i), value, bold=True, color="FFFFFF", fill=HEAD_FILL, wrap=True)


def title(ws, value, subtitle=None):
    text(ws["A1"], value, bold=True, size=14)
    if subtitle:
        text(ws["A2"], subtitle, italic=True, color="595959")


def widths(ws, values):
    for col, width in values.items():
        ws.column_dimensions[col].width = width


class Refs:
    """Remembers where each data column and input sits, so formulas stay correct."""

    def __init__(self, tables):
        self.tables = tables

    def col(self, table, name):
        return L(list(self.tables[table].columns).index(name) + 1)

    def rng(self, table, name):
        letter = self.col(table, name)
        return f"Data_{table}!${letter}$2:${letter}${len(self.tables[table]) + 1}"


def add_data_sheets(wb, tables):
    for table in TABLES:
        ws = wb.create_sheet(f"Data_{table.name}")
        frame = tables[table.name]
        for i, name in enumerate(frame.columns, 1):
            text(ws.cell(1, i), name, bold=True, color="FFFFFF", fill=HEAD_FILL)
            ws.column_dimensions[L(i)].width = max(12, len(name) + 2)
        for row in frame.astype(object).where(frame.notna(), None).itertuples(index=False):
            ws.append(list(row))
        ws.freeze_panes = "A2"


def build_inputs(wb, inst, refs):
    ws = wb.create_sheet("Inputs")
    title(ws, "Model inputs", "Linked to the Data_ sheets. Change C in B4, or edit a Data_ sheet, and every constraint updates. Green = link to another sheet, blue = typed input.")
    a = {}
    text(ws["A4"], "Capacity factor C", bold=True)
    text(ws["B4"], 1.75, color=BLUE, fmt="0.00", fill=DECISION_FILL)
    text(ws["C4"], "Choose 1.5, 1.75 or 2.0. The plan was solved at 1.75, so other values will show check failures until re-solved.", italic=True)
    text(ws["A5"], "Truck capacity (cases)", bold=True)
    text(ws["B5"], f"=Data_fleet!{refs.col('fleet', 'truck_capacity_cases')}2", color=GREEN, fmt="#,##0")
    text(ws["A6"], "Horizon (days)", bold=True)
    text(ws["B6"], len(inst.periods), color=BLUE)
    a["C"], a["kappa"], a["T"] = "Inputs!$B$4", "Inputs!$B$5", "Inputs!$B$6"

    row = 8
    text(ws.cell(row, 1), "Plants", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Plant", "Line hours/day H", "Overtime cap (h/day)", "Overtime cost (CU/line hour)"])
    a["H"], a["otcap"], a["otcost"] = {}, {}, {}
    row += 2
    for p in inst.plants:
        text(ws.cell(row, 1), p)
        text(ws.cell(row, 2), f'=AVERAGEIFS({refs.rng("production_params", "line_hours_per_day")},{refs.rng("production_params", "node_id")},$A{row},{refs.rng("production_params", "tightness_c")},$B$4)', color=GREEN, fmt=NUM)
        text(ws.cell(row, 3), f'=SUMIFS({refs.rng("labor", "overtime_cap_hours_per_day")},{refs.rng("labor", "node_id")},$A{row},{refs.rng("labor", "shift_id")},1)', color=GREEN, fmt=NUM)
        text(ws.cell(row, 4), f'=SUMIFS({refs.rng("labor", "overtime_rate")},{refs.rng("labor", "node_id")},$A{row},{refs.rng("labor", "shift_id")},1)*SUMIFS({refs.rng("labor", "crew_size")},{refs.rng("labor", "node_id")},$A{row},{refs.rng("labor", "shift_id")},1)', color=GREEN, fmt=NUM)
        a["H"][p], a["otcap"][p], a["otcost"][p] = f"Inputs!$B${row}", f"Inputs!$C${row}", f"Inputs!$D${row}"
        row += 1

    row += 1
    text(ws.cell(row, 1), "Production", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Plant", "Family", "Hours per case a", "Unit cost c (CU/case)"])
    a["a"], a["c"] = {}, {}
    row += 2
    for p in inst.plants:
        for f in inst.families:
            text(ws.cell(row, 1), p)
            text(ws.cell(row, 2), f)
            for col, name in ((3, "hours_per_case"), (4, "unit_production_cost")):
                text(ws.cell(row, col), f'=AVERAGEIFS({refs.rng("production_params", name)},{refs.rng("production_params", "node_id")},$A{row},{refs.rng("production_params", "product_id")},$B{row},{refs.rng("production_params", "tightness_c")},$B$4)', color=GREEN, fmt="0.000000" if col == 3 else NUM4)
            a["a"][p, f], a["c"][p, f] = f"Inputs!$C${row}", f"Inputs!$D${row}"
            row += 1

    row += 1
    text(ws.cell(row, 1), "Lanes", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Lane", "Origin", "Destination", "Lead time L (days)", "Cost per case", "Cost per trip", "Unit cost used (per case + trip / truck capacity)"])
    a["L"], a["tau"] = {}, {}
    row += 2
    for lane_id, lane in inst.lanes.items():
        text(ws.cell(row, 1), lane_id)
        text(ws.cell(row, 2), lane.origin)
        text(ws.cell(row, 3), lane.dest)
        match = f'MATCH($A{row},{refs.rng("lanes", "lane_id")},0)'
        text(ws.cell(row, 4), f'=INDEX({refs.rng("lanes", "lead_time_days")},{match})', color=GREEN)
        text(ws.cell(row, 5), f'=INDEX({refs.rng("lanes", "cost_per_case")},{match})', color=GREEN, fmt=NUM)
        text(ws.cell(row, 6), f'=INDEX({refs.rng("lanes", "cost_per_trip")},{match})', color=GREEN, fmt=NUM)
        text(ws.cell(row, 7), f"=E{row}+F{row}/$B$5", fmt=NUM4)
        a["L"][lane_id], a["tau"][lane_id] = f"Inputs!$D${row}", f"Inputs!$G${row}"
        row += 1

    row += 1
    text(ws.cell(row, 1), "Stock by node and family", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Node", "Family", "Holding cost (CU/case-day)", "Opening stock", "Ending-stock target"])
    a["h"], a["I0"], a["end"] = {}, {}, {}
    row += 2
    for n in inst.stock_nodes:
        for f in inst.families:
            text(ws.cell(row, 1), n)
            text(ws.cell(row, 2), f)
            for col, name in ((3, "holding_cost_per_case_day"), (4, "initial_inventory_cases"), (5, "safety_stock_cases")):
                text(ws.cell(row, col), f'=SUMIFS({refs.rng("inventory_params", name)},{refs.rng("inventory_params", "node_id")},$A{row},{refs.rng("inventory_params", "product_id")},$B{row})', color=GREEN, fmt=NUM4)
            a["h"][n, f], a["I0"][n, f], a["end"][n, f] = f"Inputs!$C${row}", f"Inputs!$D${row}", f"Inputs!$E${row}"
            row += 1

    row += 1
    text(ws.cell(row, 1), "Node limits", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Node", "Storage limit", "Dock limit (cases/day)"])
    a["S"], a["B"] = {}, {}
    row += 2
    for n in inst.stock_nodes:
        text(ws.cell(row, 1), n)
        for col, name in ((2, "storage_capacity_cases"), (3, "dock_capacity_cases_per_day")):
            text(ws.cell(row, col), f'=SUMIFS({refs.rng("nodes", name)},{refs.rng("nodes", "node_id")},$A{row})', color=GREEN, fmt="#,##0")
        a["S"][n], a["B"][n] = f"Inputs!$B${row}", f"Inputs!$C${row}"
        row += 1

    row += 1
    text(ws.cell(row, 1), "Markets", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Market", "Family", "Shortage penalty (CU/case)", "Fill-rate target"])
    a["pi"], a["beta"] = {}, {}
    row += 2
    for k in inst.markets:
        for f in inst.families:
            text(ws.cell(row, 1), k)
            text(ws.cell(row, 2), f)
            text(ws.cell(row, 3), f'=SUMIFS({refs.rng("market_params", "shortage_penalty_per_case")},{refs.rng("market_params", "node_id")},$A{row},{refs.rng("market_params", "product_id")},$B{row})', color=GREEN, fmt=NUM)
            text(ws.cell(row, 4), f'=SUMIFS({refs.rng("market_params", "fill_rate_target")},{refs.rng("market_params", "node_id")},$A{row},{refs.rng("market_params", "product_id")},$B{row})', color=GREEN, fmt="0.00")
            a["pi"][k, f] = f"Inputs!$C${row}"
            a["beta"][k] = f"Inputs!$D${row}"
            row += 1

    row += 1
    text(ws.cell(row, 1), "Demand: point forecast (cases/day)", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Market", "Family", "", ""] + DAYS)
    a["D"] = {}
    row += 2
    a["D_rows"] = {}
    for k in inst.markets:
        for f in inst.families:
            text(ws.cell(row, 1), k)
            text(ws.cell(row, 2), f)
            for t in DAYS:
                text(ws[f"{day_col(t)}{row}"], f'=SUMIFS({refs.rng("demand_scenarios", "forecast_cases")},{refs.rng("demand_scenarios", "scenario_id")},1,{refs.rng("demand_scenarios", "node_id")},$A{row},{refs.rng("demand_scenarios", "product_id")},$B{row},{refs.rng("demand_scenarios", "day")},{day_col(t)}${row - inst.markets.index(k) * len(inst.families) - inst.families.index(f) - 1})', color=GREEN, fmt=NUM)
                a["D"][k, f, t] = f"Inputs!{day_col(t)}${row}"
            a["D_rows"][k, f] = row
            row += 1
    widths(ws, {"A": 26, "B": 16, "C": 18, "D": 18, "E": 12, "F": 12, "G": 22})
    ws.freeze_panes = "A4"
    return a


def build_variables(wb, inst, sol):
    ws = wb.create_sheet("Variables")
    title(ws, "Decision variables", "Shaded cells are the HiGHS optimal solution, in cases (overtime in hours). Change them and the Constraints, Cost and Checks sheets respond.")
    v = {}
    make = {(r.node_id, r.product_id, r.day): r.cases for r in sol.production.itertuples()}
    ship = {(r.lane_id, r.product_id, r.ship_day): r.cases for r in sol.shipments.itertuples()}
    stock = {(r.node_id, r.product_id, r.day): r.cases for r in sol.inventory.itertuples()}
    short = {(r.node_id, r.product_id, r.day): r.shortage for r in sol.shortages.itertuples()}
    over = {(r.node_id, r.day): r.hours for r in sol.overtime.itertuples()}
    row = 4

    def block(name, key_headers, rows, getter, store):
        nonlocal row
        text(ws.cell(row, 1), name, bold=True, fill=SUB_FILL)
        header_row(ws, row + 1, key_headers + DAYS + ["Total"])
        row += 2
        first = row
        for keys, key in rows:
            for i, value in enumerate(keys):
                text(ws.cell(row, 1 + i), value)
            for t in DAYS:
                value = getter(key, t)
                cell = ws[f"{day_col(t)}{row}"]
                allowed = value is not None
                text(cell, value if allowed else 0, color=BLUE if allowed else "808080", fmt=NUM, fill=DECISION_FILL if allowed else GREY_FILL)
            text(ws.cell(row, FIRST_DAY_COL + len(DAYS)), f"=SUM({day_col(1)}{row}:{day_col(21)}{row})", bold=True, fmt=NUM)
            store[key] = row
            row += 1
        last = row - 1
        row += 1
        return first, last

    v["make"], v["ship"], v["stock"], v["short"], v["over"] = {}, {}, {}, {}, {}
    v["make_rows"] = block("Production x (cases)", ["Variable", "Plant", "", "Family"], [(("x", p, "", f), (p, f)) for p in inst.plants for f in inst.families], lambda k, t: make[k[0], k[1], t], v["make"])
    ship_rows = [((a, inst.lanes[a].origin, inst.lanes[a].dest, f), (a, f)) for a in inst.lanes for f in inst.families]
    v["ship_rows"] = block("Shipments y by dispatch day (cases). Grey = not allowed: would arrive after day 21", ["Lane", "Origin", "Destination", "Family"], ship_rows, lambda k, t: ship.get((k[0], k[1], t)), v["ship"])
    v["stock_rows"] = block("End-of-day stock I (cases)", ["Variable", "Node", "", "Family"], [(("I", n, "", f), (n, f)) for n in inst.stock_nodes for f in inst.families], lambda k, t: stock[k[0], k[1], t], v["stock"])
    v["short_rows"] = block("Lost sales u (cases)", ["Variable", "Market", "", "Family"], [(("u", k, "", f), (k, f)) for k in inst.markets for f in inst.families], lambda k, t: short[k[0], k[1], t], v["short"])
    v["over_rows"] = block("Overtime o (line hours)", ["Variable", "Plant", "", ""], [(("o", p, "", ""), p) for p in inst.plants], lambda k, t: over[k, t], v["over"])
    widths(ws, {"A": 11, "B": 9, "C": 12, "D": 8})
    for t in DAYS:
        ws.column_dimensions[day_col(t)].width = 10
    ws.column_dimensions[L(FIRST_DAY_COL + 21)].width = 12
    ws.freeze_panes = "E4"
    return v


def build_arrivals(wb, inst, v, a):
    ws = wb.create_sheet("Arrivals")
    title(ws, "Arrivals by lane", "Lead-time logic: cases arriving on day t were dispatched on day t - L. Each cell looks back by the lane's lead time on the Inputs sheet.")
    header_row(ws, 4, ["Lane", "Origin", "Destination", "Family"] + DAYS)
    r = 5
    rows = {}
    for lane_id, lane in inst.lanes.items():
        for f in inst.families:
            text(ws.cell(r, 1), lane_id)
            text(ws.cell(r, 2), lane.origin)
            text(ws.cell(r, 3), lane.dest)
            text(ws.cell(r, 4), f)
            source = v["ship"][lane_id, f]
            for t in DAYS:
                pick = f"{t}-{a['L'][lane_id]}"
                text(ws[f"{day_col(t)}{r}"], f"=IF({pick}>=1,INDEX(Variables!${day_col(1)}${source}:${day_col(21)}${source},{pick}),0)", color=GREEN, fmt=NUM)
            rows[lane_id, f] = r
            r += 1
    widths(ws, {"A": 9, "B": 8, "C": 12, "D": 8})
    ws.freeze_panes = "E5"
    return {"first": 5, "last": r - 1}


def build_constraints(wb, inst, v, a, arr):
    ws = wb.create_sheet("Constraints")
    title(ws, "Constraints", "Balances show left side minus right side, which should be 0. Limits show slack: spare room, which should not be negative.")
    F = inst.families
    ranges = {}
    row = 4
    ship_first, ship_last = v["ship_rows"]

    def departures(node, family, col):
        return f'SUMIFS(Variables!{col}${ship_first}:{col}${ship_last},Variables!$B${ship_first}:$B${ship_last},"{node}",Variables!$D${ship_first}:$D${ship_last},"{family}")'

    def arrivals(node, family, col):
        return f'SUMIFS(Arrivals!{col}${arr["first"]}:{col}${arr["last"]},Arrivals!$C${arr["first"]}:$C${arr["last"]},"{node}",Arrivals!$D${arr["first"]}:$D${arr["last"]},"{family}")'

    def block(name, key, rows, formula):
        nonlocal row
        text(ws.cell(row, 1), name, bold=True, fill=SUB_FILL)
        header_row(ws, row + 1, ["Node", "Family", "", ""] + DAYS)
        row += 2
        first = row
        for n, f in rows:
            text(ws.cell(row, 1), n)
            text(ws.cell(row, 2), f)
            for t in DAYS:
                text(ws[f"{day_col(t)}{row}"], "=" + formula(n, f, t), fmt=RESIDUAL if "balance" in name.lower() else NUM)
            row += 1
        ranges[key] = f"Constraints!${day_col(1)}${first}:${day_col(21)}${row - 1}"
        row += 1

    def var(kind, key, t):
        return f"Variables!{day_col(t)}${v[kind][key]}"

    def previous(n, f, t):
        return a["I0"][n, f] if t == 1 else var("stock", (n, f), t - 1)

    block("Plant balance: I(t) - [I(t-1) + x(t) - departures(t)]", "plant_balance", [(p, f) for p in inst.plants for f in F],
          lambda n, f, t: f"{var('stock', (n, f), t)}-({previous(n, f, t)}+{var('make', (n, f), t)}-{departures(n, f, day_col(t))})")
    block("DC balance: I(t) - [I(t-1) + arrivals(t) - departures(t)]", "dc_balance", [(d, f) for d in inst.dcs for f in F],
          lambda n, f, t: f"{var('stock', (n, f), t)}-({previous(n, f, t)}+{arrivals(n, f, day_col(t))}-{departures(n, f, day_col(t))})")
    block("Market balance: I(t) - [I(t-1) + arrivals(t) + u(t) - D(t)]", "market_balance", [(k, f) for k in inst.markets for f in F],
          lambda n, f, t: f"{var('stock', (n, f), t)}-({previous(n, f, t)}+{arrivals(n, f, day_col(t))}+{var('short', (n, f), t)}-{a['D'][n, f, t]})")
    block("Lost-sales limit: D(t) - u(t)", "short_limit", [(k, f) for k in inst.markets for f in F],
          lambda n, f, t: f"{a['D'][n, f, t]}-{var('short', (n, f), t)}")
    block("Capacity slack: H + o(t) - line hours used", "capacity", [(p, "") for p in inst.plants],
          lambda n, f, t: f"{a['H'][n]}+{var('over', n, t)}-(" + "+".join(f"{a['a'][n, g]}*{var('make', (n, g), t)}" for g in F) + ")")
    block("Overtime slack: cap - o(t)", "overtime", [(p, "") for p in inst.plants],
          lambda n, f, t: f"{a['otcap'][n]}-{var('over', n, t)}")
    block("Storage slack: limit - total stock", "storage", [(n, "") for n in inst.stock_nodes],
          lambda n, f, t: f"{a['S'][n]}-(" + "+".join(var("stock", (n, g), t) for g in F) + ")")

    def dock(n, f, t):
        col = day_col(t)
        return f'{a["B"][n]}-SUMIFS(Arrivals!{col}${arr["first"]}:{col}${arr["last"]},Arrivals!$C${arr["first"]}:$C${arr["last"]},"{n}")'

    block("Dock slack: limit - cases arriving", "dock", [(n, "") for n in [*inst.dcs, *inst.markets]], dock)

    block("Late shipments: cases sent that would arrive after the horizon (should be 0)", "late", [(l, f) for l in inst.lanes for f in F],
          lambda n, f, t: f"IF({t}+{a['L'][n]}>{a['T']},{var('ship', (n, f), t)},0)")

    text(ws.cell(row, 1), "Ending stock slack: I(21) - target", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Node", "Family", "", "", "Slack"])
    row += 2
    first = row
    for n in inst.stock_nodes:
        for f in F:
            text(ws.cell(row, 1), n)
            text(ws.cell(row, 2), f)
            text(ws.cell(row, FIRST_DAY_COL), f"={var('stock', (n, f), 21)}-{a['end'][n, f]}", fmt=NUM)
            row += 1
    ranges["ending"] = f"Constraints!$E${first}:$E${row - 1}"
    row += 1

    text(ws.cell(row, 1), "Fill rate over the horizon", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Market", "", "", "", "Demand", "Lost", "Fill rate", "Target", "Slack"])
    row += 2
    first = row
    a["fill_rows"] = {}
    for k in inst.markets:
        text(ws.cell(row, 1), k)
        rows = [a["D_rows"][k, f] for f in F]
        demand = "+".join(f"SUM(Inputs!${day_col(1)}${r}:${day_col(21)}${r})" for r in rows)
        lost = "+".join(f"Variables!${L(FIRST_DAY_COL + 21)}${v['short'][k, f]}" for f in F)
        text(ws.cell(row, 5), f"={demand}", fmt=NUM)
        text(ws.cell(row, 6), f"={lost}", fmt=NUM)
        text(ws.cell(row, 7), f"=1-F{row}/E{row}", fmt="0.00%")
        text(ws.cell(row, 8), f"={a['beta'][k]}", color=GREEN, fmt="0.00%")
        text(ws.cell(row, 9), f"=G{row}-H{row}", fmt="0.0000")
        a["fill_rows"][k] = row
        row += 1
    ranges["fill"] = f"Constraints!$I${first}:$I${row - 1}"
    widths(ws, {"A": 11, "B": 8, "C": 3, "D": 3})
    for t in DAYS:
        ws.column_dimensions[day_col(t)].width = 11
    ws.freeze_panes = "E4"
    return ranges


def build_cost(wb, inst, v, a, objective):
    ws = wb.create_sheet("Cost")
    title(ws, "Objective", "Each term multiplies a unit cost from Inputs by a row total from Variables. Lower is better.")
    total_col = L(FIRST_DAY_COL + 21)
    header_row(ws, 4, ["Cost term", "CU", "Share"])

    def total(kind, key):
        return f"Variables!${total_col}${v[kind][key]}"

    terms = {
        "Production": "+".join(f"{a['c'][k]}*{total('make', k)}" for k in v["make"]),
        "Holding": "+".join(f"{a['h'][k]}*{total('stock', k)}" for k in v["stock"]),
        "Transport": "+".join(f"{a['tau'][k[0]]}*{total('ship', k)}" for k in v["ship"]),
        "Shortage": "+".join(f"{a['pi'][k]}*{total('short', k)}" for k in v["short"]),
        "Overtime": "+".join(f"{a['otcost'][k]}*{total('over', k)}" for k in v["over"]),
    }
    r = 5
    for name, formula in terms.items():
        text(ws.cell(r, 1), name)
        text(ws.cell(r, 2), "=" + formula, fmt=NUM)
        text(ws.cell(r, 3), f"=B{r}/$B$10", fmt="0.0%")
        r += 1
    text(ws["A10"], "Total cost", bold=True)
    text(ws["B10"], "=SUM(B5:B9)", bold=True, fmt=NUM)
    text(ws["C10"], "=SUM(C5:C9)", fmt="0.0%")
    text(ws["A12"], "HiGHS objective (Python run, C = 1.75)", bold=True)
    text(ws["B12"], objective, color=BLUE, fmt=NUM)
    text(ws["C12"], "Typed value, from run_lp.py. Comparing it with the formula above is a cross-check between Python and Excel.", italic=True)
    text(ws["A13"], "Difference", bold=True)
    text(ws["B13"], "=B10-B12", fmt="0.000000")
    widths(ws, {"A": 38, "B": 16, "C": 10})
    return {"total": "Cost!$B$10", "difference": "Cost!$B$13"}


def build_checks(wb, inst, v, ranges, cost):
    ws = wb.create_sheet("Checks")
    title(ws, "Checks", "All are live formulas. If you change an input or decision, these update. Tolerance is in cell B3.")
    text(ws["A3"], "Tolerance", bold=True)
    text(ws["B3"], 0.0001, color=BLUE, fmt="0.0000")
    header_row(ws, 5, ["Check", "Worst value", "Result", "Meaning"])
    first_make, last_make = v["make_rows"]
    var_block = [(v[f"{k}_rows"]) for k in ("make", "ship", "stock", "short", "over")]
    lowest = ",".join(f"Variables!${day_col(1)}${a}:${day_col(21)}${b}" for a, b in var_block)
    items = [
        ("Plant inventory conservation", "abs", ranges["plant_balance"], "Stock adds up at each plant, every day"),
        ("DC inventory conservation", "abs", ranges["dc_balance"], "Stock adds up at each DC, every day"),
        ("Market demand balance", "abs", ranges["market_balance"], "Stock, arrivals, lost sales and demand add up"),
        ("Lost sales within demand", "min", ranges["short_limit"], "Lost sales never exceed demand"),
        ("Plant capacity", "min", ranges["capacity"], "Line hours fit, including overtime"),
        ("Overtime cap", "min", ranges["overtime"], "Overtime stays within its daily cap"),
        ("Storage", "min", ranges["storage"], "Stock fits at every node"),
        ("Dock limits", "min", ranges["dock"], "Arrivals fit at every DC and market"),
        ("Late shipments", "abs", ranges["late"], "Nothing is sent that arrives after day 21"),
        ("Ending stock", "min", ranges["ending"], "Every node ends day 21 at or above target"),
        ("Fill rate", "min", ranges["fill"], "Every market meets its fill target"),
        ("Non-negativity", "minvars", lowest, "No decision is negative"),
        ("Objective matches Python", "absone", cost["difference"], "Excel's formula equals the HiGHS objective"),
    ]
    r = 6
    for name, kind, ref, meaning in items:
        text(ws.cell(r, 1), name)
        if kind == "abs":
            text(ws.cell(r, 2), f"=MAX(MAX({ref}),-MIN({ref}))", fmt="0.000000")
            text(ws.cell(r, 3), f'=IF(B{r}<=$B$3,"PASS","FAIL")', bold=True)
        elif kind == "absone":
            text(ws.cell(r, 2), f"=ABS({ref})", fmt="0.000000")
            text(ws.cell(r, 3), f'=IF(B{r}<=0.01,"PASS","FAIL")', bold=True)
        else:
            text(ws.cell(r, 2), f"=MIN({ref})", fmt="0.000000")
            text(ws.cell(r, 3), f'=IF(B{r}>=-$B$3,"PASS","FAIL")', bold=True)
        text(ws.cell(r, 4), meaning)
        r += 1
    last = r - 1
    text(ws.cell(r + 1, 1), "Overall", bold=True, size=12)
    text(ws.cell(r + 1, 3), f'=IF(COUNTIF(C6:C{last},"PASS")={last - 5},"ALL PASS","CHECK FAILED")', bold=True, size=12)
    green, red = PatternFill("solid", bgColor="C6EFCE"), PatternFill("solid", bgColor="FFC7CE")
    area = f"C6:C{r + 1}"
    ws.conditional_formatting.add(area, CellIsRule(operator="equal", formula=['"PASS"'], fill=green))
    ws.conditional_formatting.add(area, CellIsRule(operator="equal", formula=['"ALL PASS"'], fill=green))
    ws.conditional_formatting.add(area, CellIsRule(operator="equal", formula=['"FAIL"'], fill=red))
    ws.conditional_formatting.add(area, CellIsRule(operator="equal", formula=['"CHECK FAILED"'], fill=red))
    widths(ws, {"A": 32, "B": 14, "C": 16, "D": 50})
    return f"Checks!$C${r + 1}"


def build_results(wb, inst, v, a, overall, comparison):
    ws = wb.create_sheet("Results")
    title(ws, "Results", "Linked to the model sheets. The case comparison at the bottom holds typed values from run_lp.py.")
    text(ws["A3"], "Total cost (CU)", bold=True)
    text(ws["B3"], "=Cost!B10", color=GREEN, bold=True, fmt=NUM)
    text(ws["A4"], "Checks", bold=True)
    text(ws["B4"], f"={overall}", color=GREEN, bold=True)

    row = 6
    text(ws.cell(row, 1), "Daily production (cases)", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Plant", "", "", "Family"] + DAYS)
    row += 2
    for (p, f), source in v["make"].items():
        text(ws.cell(row, 1), p)
        text(ws.cell(row, 4), f)
        for t in DAYS:
            text(ws[f"{day_col(t)}{row}"], f"=Variables!{day_col(t)}{source}", color=GREEN, fmt="#,##0;(#,##0);-")
        row += 1

    row += 1
    plant_head = row + 1
    text(ws.cell(row, 1), "Daily production by plant (cases)", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Plant", "", "", ""] + DAYS)
    row += 2
    plant_first = row
    for p in inst.plants:
        text(ws.cell(row, 1), p)
        for t in DAYS:
            text(ws[f"{day_col(t)}{row}"], "=" + "+".join(f"Variables!{day_col(t)}{v['make'][p, f]}" for f in inst.families), color=GREEN, fmt="#,##0;(#,##0);-")
        row += 1
    plant_last = row - 1

    row += 1
    text(ws.cell(row, 1), "End-of-day stock (cases)", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Node", "", "", "Family"] + DAYS)
    row += 2
    for (n, f), source in v["stock"].items():
        text(ws.cell(row, 1), n)
        text(ws.cell(row, 4), f)
        for t in DAYS:
            text(ws[f"{day_col(t)}{row}"], f"=Variables!{day_col(t)}{source}", color=GREEN, fmt="#,##0;(#,##0);-")
        row += 1

    row += 1
    text(ws.cell(row, 1), "Market fill rate", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Market", "Fill rate"])
    row += 2
    for k, source in a["fill_rows"].items():
        text(ws.cell(row, 1), k)
        text(ws.cell(row, 2), f"=Constraints!G{source}", color=GREEN, fmt="0.00%")
        row += 1

    row += 1
    text(ws.cell(row, 1), "Case comparison from run_lp.py (typed values, CU)", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, list(comparison.columns))
    row += 2
    for values in comparison.itertuples(index=False):
        for i, value in enumerate(values):
            text(ws.cell(row, 1 + i), value, color=BLUE if isinstance(value, (int, float)) else BLACK, fmt=NUM if isinstance(value, (int, float)) else None)
        row += 1

    chart = LineChart()
    chart.title = "Daily production by plant (cases)"
    chart.height, chart.width = 8, 22
    chart.y_axis.title, chart.x_axis.title = "Cases", "Day"
    chart.y_axis.delete, chart.x_axis.delete = False, False
    chart.y_axis.scaling.min = 0
    chart.y_axis.number_format = "#,##0"
    chart.legend.position = "r"
    chart.title.overlay = False
    chart.y_axis.title.overlay = False
    chart.x_axis.title.overlay = False
    for i, p_row in enumerate(range(plant_first, plant_last + 1)):
        series_ref = Reference(ws, min_col=FIRST_DAY_COL, max_col=FIRST_DAY_COL + 20, min_row=p_row, max_row=p_row)
        chart.add_data(series_ref, from_rows=True, titles_from_data=False)
        chart.series[i].tx = None
    from openpyxl.chart.series import SeriesLabel

    for i, p in enumerate(inst.plants):
        chart.series[i].tx = SeriesLabel(v=p)
        chart.series[i].graphicalProperties.line.solidFill = ["2A78D6", "EB6834"][i]
        chart.series[i].graphicalProperties.line.width = 22000
        chart.series[i].smooth = False  # smoothing would draw production below zero
    chart.set_categories(Reference(ws, min_col=FIRST_DAY_COL, max_col=FIRST_DAY_COL + 20, min_row=plant_head))
    wb["Cost"].add_chart(chart, "E4")
    widths(ws, {"A": 38, "B": 16, "C": 14, "D": 14})
    for t in DAYS:
        ws.column_dimensions[day_col(t)].width = 10 if t > 4 else 14
    ws.freeze_panes = "A6"


def _typed_table(ws, row, frame, fmt=NUM):
    header_row(ws, row, list(frame.columns))
    row += 1
    for values in frame.itertuples(index=False):
        for i, value in enumerate(values):
            if pd.isna(value):
                value = None
            is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
            text(ws.cell(row, 1 + i), value, color=BLUE if is_number else BLACK, fmt=fmt if is_number else None)
        row += 1
    return row


def build_duality_sheets(wb, root, inst):
    """Layer 2 results. Values are typed from run_duality.py, except where marked as formulas."""
    folder = Path(root) / "results" / "duality"
    ws = wb.create_sheet("Duality")
    title(ws, "Dual verification and shadow prices (Layer 2)", "Blue values come from run_duality.py, using HiGHS. Black values are live formulas. See docs/duality.md.")
    terms = pd.read_csv(folder / "terms.csv")
    text(ws["A4"], "Strong duality", bold=True, fill=SUB_FILL)
    last = _typed_table(ws, 5, terms) - 1
    text(ws.cell(last + 1, 1), "Dual objective (sum of terms)", bold=True)
    text(ws.cell(last + 1, 2), f"=SUM(B6:B{last})", bold=True, fmt=NUM)
    text(ws.cell(last + 2, 1), "Primal cost (live, from the Cost sheet)", bold=True)
    text(ws.cell(last + 2, 2), "=Cost!B10", color=GREEN, bold=True, fmt=NUM)
    text(ws.cell(last + 3, 1), "Difference", bold=True)
    text(ws.cell(last + 3, 2), f"=B{last + 1}-B{last + 2}", fmt="0.000000")
    text(ws.cell(last + 4, 1), "Strong duality holds?", bold=True)
    text(ws.cell(last + 4, 2), f'=IF(ABS(B{last + 3})<0.01,"YES","NO")', bold=True)
    status_cell = f"Duality!$B${last + 4}"

    row = last + 6
    text(ws.cell(row, 1), "Shadow price summary", bold=True, fill=SUB_FILL)
    row = _typed_table(ws, row + 1, pd.read_csv(folder / "shadow_summary.csv"))

    row += 1
    text(ws.cell(row, 1), "Plant capacity shadow prices (CU per line hour)", bold=True, fill=SUB_FILL)
    prices = pd.read_csv(folder / "shadow_prices_all.csv")
    capacity = prices[prices["symbol"] == "mu"].copy()
    capacity[["Plant", "Day"]] = capacity["key"].str.split("-", expand=True)
    wide = capacity.assign(Day=capacity["Day"].astype(int)).pivot(index="Day", columns="Plant", values="shadow_price").reset_index()
    wide["Day"] = wide["Day"].astype(float)
    capacity_first = row + 2
    row = _typed_table(ws, row + 1, wide)
    capacity_last = row - 1
    for r in range(capacity_first, capacity_last + 1):
        ws.cell(r, 1).number_format = "0"

    row += 1
    text(ws.cell(row, 1), "All non-zero prices on limits", bold=True, fill=SUB_FILL)
    nonzero = prices[prices["shadow_price"].abs() > 1e-6].sort_values(["type", "shadow_price"], ascending=[True, False])[["type", "key", "shadow_price", "unit"]]
    nonzero.columns = ["Constraint", "Where", "Shadow price", "Unit"]
    row = _typed_table(ws, row + 1, nonzero)

    row += 1
    text(ws.cell(row, 1), "What creates the capacity bottleneck?", bold=True, fill=SUB_FILL)
    row = _typed_table(ws, row + 1, pd.read_csv(folder / "causes.csv"))

    row += 1
    text(ws.cell(row, 1), "Case values that aren't unique: both are valid, at a kink", bold=True, fill=SUB_FILL)
    row = _typed_table(ws, row + 1, pd.read_csv(folder / "kinks.csv"))

    chart = BarChart()
    chart.title = "Plant capacity shadow prices (CU per line hour)"
    chart.height, chart.width = 8, 20
    chart.y_axis.title, chart.x_axis.title = "CU per line hour", "Day"
    chart.y_axis.delete, chart.x_axis.delete = False, False
    chart.y_axis.number_format = "#,##0"
    chart.legend.position = "r"
    chart.title.overlay = False
    chart.y_axis.title.overlay = False
    chart.x_axis.title.overlay = False
    chart.add_data(Reference(ws, min_col=2, max_col=3, min_row=capacity_first - 1, max_row=capacity_last), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=capacity_first, max_row=capacity_last))
    chart.series[0].graphicalProperties.solidFill = "2A78D6"
    chart.series[1].graphicalProperties.solidFill = "EB6834"
    ws.add_chart(chart, "J4")
    widths(ws, {"A": 42, "B": 16, "C": 14, "D": 16, "E": 16, "F": 18, "G": 18, "H": 16})

    ws = wb.create_sheet("Sensitivity")
    title(ws, "Sensitivity experiments (Layer 2)", "Each row is a full re-solve in run_duality.py (typed values). Prediction is the first-order estimate from base duals; the gap shows where local results stop applying.")
    experiments = pd.read_csv(folder / "sensitivity_experiments.csv")
    columns = {"label": "Parameter", "factor": "Multiplier", "status": "Status", "total_cost": "Total cost", "change_pct": "Change %", "predicted_first_order": "Prediction from base duals", "first_order_error_pct": "Prediction error %",
               "lost_cases": "Lost cases", "lost_cases_day_1": "Lost on day 1", "lowest_fill": "Lowest fill", "overtime_hours": "Overtime hours", "p1_share": "P1 share", "production_plan_changed": "Production moved", "shipment_plan_changed": "Shipments moved",
               "sum_capacity_price": "Sum of capacity prices", "sum_fill_price": "Sum of fill prices"}
    _typed_table(ws, 4, experiments[list(columns)].rename(columns=columns))
    swing_row = 6 + len(experiments)
    text(ws.cell(swing_row, 1), "Change in optimal cost from a 10% change (%)", bold=True, fill=SUB_FILL)
    swing = pd.read_csv(folder / "sensitivity_plus_minus_10.csv").rename(columns={"minus_10": "10% lower", "plus_10": "10% higher"})
    _typed_table(ws, swing_row + 1, swing)
    widths(ws, {"A": 32, "B": 11, "C": 11, "D": 13, "E": 11, "F": 14, "G": 12})
    ws.freeze_panes = "C5"

    ws = wb.create_sheet("Envelope")
    title(ws, "Envelope theorem (Layer 2)", "Optimal cost as one plant's daily line hours change. Slope from duals should match the measured slope. Typed values from run_duality.py, except the live check columns.")
    text(ws["A4"], "At the base case", bold=True, fill=SUB_FILL)
    row = _typed_table(ws, 5, pd.read_csv(folder / "envelope_check.csv"), fmt="#,##0.000")
    row += 1
    text(ws.cell(row, 1), "Curves", bold=True, fill=SUB_FILL)
    curves = pd.read_csv(folder / "envelope_curves.csv")[["plant", "hours_per_day", "total_cost", "sum_mu", "slope_from_duals", "numeric_slope"]]
    curves.columns = ["Plant", "Hours per day", "Total cost", "Sum of shadow prices", "Slope from duals", "Measured slope"]
    head = row + 1
    row = _typed_table(ws, head, curves)
    chart = ScatterChart()
    chart.title = "Optimal cost vs. a plant's line hours per day"
    chart.style = 13
    chart.height, chart.width = 9, 20
    chart.x_axis.title, chart.y_axis.title = "Line hours per day", "Total cost (CU)"
    chart.x_axis.delete, chart.y_axis.delete = False, False
    chart.y_axis.number_format = "#,##0"
    chart.x_axis.scaling.min, chart.x_axis.scaling.max = 4, 24
    chart.x_axis.number_format = "0"
    chart.y_axis.scaling.min = 520000
    chart.legend.position = "r"
    chart.title.overlay = False
    chart.x_axis.title.overlay = False
    chart.y_axis.title.overlay = False
    for i, plant in enumerate(inst.plants):
        rows = curves.index[curves["Plant"] == plant]
        first, last_row = head + 1 + rows[0], head + 1 + rows[-1]
        series = Series(Reference(ws, min_col=3, min_row=first, max_row=last_row), Reference(ws, min_col=2, min_row=first, max_row=last_row), title=plant)
        series.marker.symbol = "none"
        series.smooth = False
        series.graphicalProperties.line.solidFill = ["2A78D6", "EB6834"][i]
        series.graphicalProperties.line.width = 22000
        chart.series.append(series)
    ws.add_chart(chart, "H4")
    widths(ws, {"A": 12, "B": 18, "C": 16, "D": 20, "E": 20, "F": 18})
    return status_cell


def build_simplex_sheet(wb, root):
    """Layer 3 results, as typed values from run_simplex.py."""
    folder = Path(root) / "results" / "simplex"
    ws = wb.create_sheet("Simplex")
    title(ws, "Revised simplex benchmark (Layer 3)", "Typed values from run_simplex.py. Theory and limits are in docs/revised_simplex.md.")
    text(ws["A4"], "Benchmark", bold=True, fill=SUB_FILL)
    benchmark = pd.read_csv(folder / "benchmark.csv").drop(columns=["Description"])
    row = _typed_table(ws, 5, benchmark, fmt="#,##0.0000")
    row += 1
    text(ws.cell(row, 1), "Decision variables compared with the Python implementation", bold=True, fill=SUB_FILL)
    row = _typed_table(ws, row + 1, pd.read_csv(folder / "comparison.csv"), fmt="0.0000E+00")
    row += 1
    text(ws.cell(row, 1), "Hand-calculated examples", bold=True, fill=SUB_FILL)
    row = _typed_table(ws, row + 1, pd.read_csv(folder / "known_answers.csv"), fmt="#,##0.00")
    row += 1
    text(ws.cell(row, 1), "Iteration log, small instance", bold=True, fill=SUB_FILL)
    _typed_table(ws, row + 1, pd.read_csv(folder / "iteration_log_small.csv"), fmt="#,##0.0000")
    widths(ws, {"A": 22, "B": 26, "C": 30, "D": 26, "E": 14, "F": 14, "G": 14, "H": 12, "I": 12, "J": 12, "K": 14})
    ws.freeze_panes = "A4"


def build_milp_sheet(wb, root):
    """Layer 4 results, as typed values from run_milp.py. Excel's Solver can't handle the MILP."""
    folder = Path(root) / "results" / "milp"
    ws = wb.create_sheet("MILP")
    title(ws, "Lot-sizing MILP (Layer 4)", "Typed values from run_milp.py. Formulation and reading are in docs/milp_formulation.md.")
    keep = {"Case": "Case", "Model": "Model", "objective": "Total cost", "cost_production": "Production", "cost_setup_or_changeover": "Setups or changeovers", "cost_transport": "Transport", "cost_holding": "Holding", "cost_overtime": "Overtime",
            "paid_setups": "Setups paid", "changeovers": "Changeovers", "production_family_days": "Family-days made", "line_utilization": "Line use", "overtime_hours": "Overtime hours", "average_stock_cases": "Average stock", "gap": "Gap", "seconds": "Seconds"}
    row = 4
    sections = [
        ("Model comparison", pd.read_csv(folder / "comparison_all_cases.csv")[list(keep)].rename(columns=keep), "#,##0.00"),
        ("Size and runtime, base case", pd.read_csv(folder / "model_size_and_runtime.csv"), "#,##0.00"),
        ("Changeover cost sweep", pd.read_csv(folder / "changeover_cost_sweep.csv"), "#,##0.00"),
        ("Choice of M", pd.read_csv(folder / "bigm_comparison.csv"), "#,##0.0000"),
        ("Starting setups and final state", pd.read_csv(folder / "starting_setup_sensitivity.csv"), "#,##0.00"),
        ("LP plan when setups are charged", pd.read_csv(folder / "lp_plan_charged.csv"), "#,##0.00"),
        ("Hand-calculated examples", pd.read_csv(folder / "hand_examples.csv").drop(columns=["Working"]), "#,##0.00"),
        ("4b line schedule, realistic-cost preset", pd.read_csv(folder / "realistic_costs" / "changeovers" / "line_schedule.csv"), "#,##0.00"),
    ]
    for heading, frame, fmt in sections:
        text(ws.cell(row, 1), heading, bold=True, fill=SUB_FILL)
        row = _typed_table(ws, row + 1, frame, fmt=fmt) + 1
    widths(ws, {"A": 34, "B": 26, **{L(i): 13 for i in range(3, 22)}})
    ws.freeze_panes = "A4"


def build_baseline_sheet(wb, root):
    """Week 5 siloed baseline, as typed values from run_baseline.py."""
    folder = Path(root) / "results" / "baseline"
    ws = wb.create_sheet("Baseline")
    title(ws, "Siloed baseline (Week 5, provisional)", "Typed values from run_baseline.py. Rules and reading are in docs/baseline.md. No savings claims before Week 9.")
    row = 4
    for heading, frame in (("Comparison", pd.read_csv(folder / "comparison.csv")), ("Closing-stock value (reporting only)", pd.read_csv(folder / "closing_value.csv")), ("Cost by part", pd.read_csv(folder / "cost_parts.csv")),
                           ("Order size sensitivity", pd.read_csv(folder / "order_size_sensitivity.csv")), ("Hand-checked trace", pd.read_csv(folder / "hand_trace.csv")),
                           ("Truck schedule, base data", pd.read_csv(folder / "base" / "truck_schedule.csv"))):
        text(ws.cell(row, 1), heading, bold=True, fill=SUB_FILL)
        row = _typed_table(ws, row + 1, frame, fmt="#,##0.00") + 1
    widths(ws, {"A": 30, "B": 18, **{L(i): 14 for i in range(3, 36)}})
    ws.freeze_panes = "A4"


def build_integrated_sheet(wb, root):
    """Task 6 results, as typed values from run_integrated.py. Excel's Solver can't handle this model."""
    folder = Path(root) / "results" / "integrated"
    ws = wb.create_sheet("Integrated")
    title(ws, "Integrated workforce and transport MILP (Layer 5)", "Typed values from run_integrated.py. Formulation and reading in docs/integrated_formulation.md.")
    row = 4
    for heading, frame in (("Plans compared", pd.read_csv(folder / "comparison.csv")), ("Solver performance", pd.read_csv(folder / "solver_performance.csv")),
                           ("Hand-calculated examples", pd.read_csv(folder / "hand_examples.csv").drop(columns=["Working"]))):
        text(ws.cell(row, 1), heading, bold=True, fill=SUB_FILL)
        row = _typed_table(ws, row + 1, frame, fmt="#,##0.00") + 1
    widths(ws, {"A": 40, "B": 26, **{L(i): 14 for i in range(3, 60)}})
    ws.freeze_panes = "A4"


def build_late_delivery_sheet(wb, root):
    """Additional Task 1 results, as typed values from run_late_delivery.py."""
    folder = Path(root) / "results" / "late_delivery"
    ws = wb.create_sheet("Late_Delivery")
    title(ws, "Late delivery and customer churn (Additional Task 1)", "Typed values from run_late_delivery.py. Penalties, churn probabilities and CLV are illustrative assumptions. See docs/late_delivery.md.")
    row = 4
    for heading, frame in (("Base case", pd.read_csv(folder / "base_case.csv")), ("Sensitivity on 4b", pd.read_csv(folder / "sensitivity_4b.csv")),
                           ("Regression", pd.read_csv(folder / "regression.csv")), ("Cost reconciliation", pd.read_csv(folder / "cost_reconciliation.csv"))):
        text(ws.cell(row, 1), heading, bold=True, fill=SUB_FILL)
        row = _typed_table(ws, row + 1, frame, fmt="#,##0.00") + 1
    widths(ws, {"A": 36, "B": 18, **{L(i): 14 for i in range(3, 50)}})
    ws.freeze_panes = "A4"


def build_stochastic_sheet(wb, root):
    """Task 7 results, as typed values from run_stochastic.py. The full solves come from the CPLEX machine."""
    folder = Path(root) / "results" / "stochastic"
    ws = wb.create_sheet("Stochastic")
    title(ws, "Two-stage stochastic model (Layer 6, Task 7)", "Typed values from run_stochastic.py. See docs/stochastic_formulation.md. VSS = EEV - SP; EVPI = SP - WS.")
    parts = [("VSS and EVPI", folder / "values.csv"), ("Hand-calculated examples", folder / "hand_examples.csv"),
             ("Scenarios", folder / "scenario_summary.csv"), ("Feasibility of every scenario (whole numbers relaxed)", folder / "feasibility.csv")]
    row = 4
    for heading, path in parts:
        text(ws.cell(row, 1), heading, bold=True, fill=SUB_FILL)
        if path.exists():
            frame = pd.read_csv(path)
            row = _typed_table(ws, row + 1, frame.drop(columns=["Working"], errors="ignore"), fmt="#,##0.00") + 1
        else:
            text(ws.cell(row + 1, 1), "Not solved yet: the full solve runs with CPLEX on another machine.")
            row += 3
    widths(ws, {"A": 36, "B": 18, **{L(i): 14 for i in range(3, 50)}})
    ws.freeze_panes = "A4"


def build_test_log_sheet(wb, root):
    """Copies the most recent completed test log. The workbook's own tests run after this, so they appear in the next log."""
    latest = Path(root) / "results" / "test_logs" / "latest"
    if not (latest / "test_log.csv").exists():
        return
    ws = wb.create_sheet("Test_Log")
    environment = json.loads((latest / "environment.json").read_text(encoding="utf-8"))
    title(ws, "Test log", f"From the last completed run: {environment['Run ID']}, at commit {environment['Git commit tested']}. Filter by stage or result. The full log is in results/test_logs/.")
    row = _typed_table(ws, 4, pd.read_csv(latest / "summary.csv"), fmt="#,##0")
    head = row + 1
    log = pd.read_csv(latest / "test_log.csv", dtype=str).fillna("")
    header_row(ws, head, list(log.columns))
    for values in log.itertuples(index=False):
        ws.append(list(values))
    ws.auto_filter.ref = f"A{head}:{L(len(log.columns))}{head + len(log)}"
    widths(ws, {"A": 24, "B": 28, "C": 11, "D": 40, "E": 44, "F": 34, "G": 46, "H": 10, "I": 44, "J": 34})
    ws.freeze_panes = f"A{head + 1}"


def build_hand_example(wb):
    """Example E1, small enough for Excel's built-in Solver. Its answer is 1,120."""
    ws = wb.create_sheet("Hand_Example")
    title(ws, "Solver-ready hand example (E1)", "22 variables, so Excel's built-in Solver can solve it. Worked answer: 1,120 CU. See the Guide sheet for how to run it.")
    text(ws["A4"], "Inputs", bold=True, fill=SUB_FILL)
    inputs = [("Capacity (cases/day)", 10), ("Production cost", 3), ("Plant-DC cost", 1), ("DC-market cost", 2), ("Plant holding", 1), ("DC holding", 2), ("Shortage penalty", 100), ("Fill target", 0.5)]
    for i, (name, value) in enumerate(inputs):
        text(ws.cell(5 + i, 1), name)
        text(ws.cell(5 + i, 2), value, color=BLUE)
    text(ws["D4"], "Day", bold=True, fill=SUB_FILL)
    for t in range(1, 5):
        text(ws.cell(4, 4 + t), t, bold=True, fill=SUB_FILL)
    text(ws["D5"], "Demand")
    for t, value in zip(range(1, 5), [0, 0, 10, 20]):
        text(ws.cell(5, 4 + t), value, color=BLUE)
    labels = ["Make x", "Ship plant-DC", "Ship DC-market", "Plant stock", "DC stock", "Lost sales u"]
    for i, label in enumerate(labels):
        text(ws.cell(7 + i, 4), label, bold=True)
        for t in range(1, 5):
            text(ws.cell(7 + i, 4 + t), 0, color=BLUE, fill=DECISION_FILL, fmt="0.00")
    # Shipments on day 4 would arrive after the horizon.
    for r in (8, 9):
        text(ws.cell(r, 8), 0, color="808080", fill=GREY_FILL, fmt="0.00")
    text(ws["D14"], "Constraints: left - right, must equal 0", bold=True, fill=SUB_FILL)
    for t, col in zip(range(1, 5), "EFGH"):
        previous = "FEDC"[0]
        prior_col = chr(ord(col) - 1)
        plant_prev = "0" if t == 1 else f"{prior_col}10"
        dc_prev = "0" if t == 1 else f"{prior_col}11"
        dc_in = "0" if t == 1 else f"{prior_col}8"
        market_in = "0" if t == 1 else f"{prior_col}9"
        text(ws[f"{col}15"], f"={col}10-({plant_prev}+{col}7-{col}8)", fmt="0.00")
        text(ws[f"{col}16"], f"={col}11-({dc_prev}+{dc_in}-{col}9)", fmt="0.00")
        text(ws[f"{col}17"], f"={market_in}+{col}12-{col}5", fmt="0.00")
        text(ws[f"{col}18"], f"=$B$5-{col}7", fmt="0.00")
    for r, name in zip(range(15, 19), ["Plant balance", "DC balance", "Market balance", "Capacity slack (>= 0)"]):
        text(ws.cell(r, 4), name)
    text(ws["D19"], "Fill slack (>= 0)")
    text(ws["E19"], "=(1-B12)*SUM(E5:H5)-SUM(E12:H12)", fmt="0.00")
    text(ws["D21"], "Total cost (minimize this)", bold=True)
    text(ws["E21"], "=B6*SUM(E7:H7)+B7*SUM(E8:H8)+B8*SUM(E9:H9)+B9*SUM(E10:H10)+B10*SUM(E11:H11)+B11*SUM(E12:H12)", bold=True, fmt="#,##0.00")
    text(ws["D22"], "Worked answer")
    text(ws["E22"], 1120, color=BLUE, fmt="#,##0.00")
    text(ws["D23"], "Matches?")
    text(ws["E23"], '=IF(ABS(E21-E22)<0.001,"YES","Not yet: run Solver")', bold=True)
    widths(ws, {"A": 22, "B": 8, "C": 3, "D": 34})


def build_assumptions(wb, register):
    ws = wb.create_sheet("Assumptions")
    title(ws, "Assumption register", "Why each assumption was chosen and how it was validated. Same source as docs/assumptions.md. Level A-E is explained at the bottom.")
    header_row(ws, 4, ["ID", "Group", "Assumption", "Source", "Status", "Why", "Validation", "Level", "Effect"])
    row = 5
    for group, r in all_rows(register):
        values = [r["id"], group, r["assumption"], r["class"], r["status"], r["why"], r["validation"], r["level"], r["impact"]]
        for i, value in enumerate(values, 1):
            text(ws.cell(row, i), value, wrap=True)
        row += 1
    last = row - 1
    row += 1
    text(ws.cell(row, 1), "Evidence levels", bold=True, fill=SUB_FILL)
    header_row(ws, row + 1, ["Level", "", "Meaning", "Count"])
    row += 2
    for level, meaning in register["levels"].items():
        text(ws.cell(row, 1), level, bold=True)
        text(ws.cell(row, 3), meaning, wrap=True)
        text(ws.cell(row, 4), f'=COUNTIF($H$5:$H${last},A{row})')
        row += 1
    row += 1
    text(ws.cell(row, 1), "Sources", bold=True, fill=SUB_FILL)
    row += 1
    for source in register["sources"]:
        text(ws.cell(row, 3), source["name"])
        text(ws.cell(row, 6), source["url"])
        row += 1
    widths(ws, {"A": 6, "B": 16, "C": 38, "D": 14, "E": 13, "F": 38, "G": 58, "H": 6, "I": 28})
    ws.freeze_panes = "D5"
    ws.auto_filter.ref = f"A4:I{last}"


def _markdown_tables(path):
    """Read the pipe tables from a markdown file, with their section headings."""
    rows, section = [], ""
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            section = line.lstrip("# ")
        elif line.startswith("|") and not re.match(r"^\|[-:| ]+\|$", line):
            rows.append((section, [c.strip().replace("**", "").replace("`", "") for c in line.strip("|").split("|")]))
    return rows


def build_decisions(wb, root):
    ws = wb.create_sheet("Decisions")
    title(ws, "Decision log", "Copied from docs/decisions.md each time the workbook is built.")
    row = 4
    last_section = None
    for section, cells in _markdown_tables(Path(root) / "docs" / "decisions.md"):
        if section != last_section:
            row += 1
            text(ws.cell(row, 1), section, bold=True, fill=SUB_FILL)
            row += 1
            header_row(ws, row, cells)
            last_section = section
        else:
            for i, value in enumerate(cells, 1):
                text(ws.cell(row, i), value, wrap=True)
        row += 1
    widths(ws, {"A": 22, "B": 60, "C": 60, "D": 18})


def build_guide(wb, inst, variable_count, overall):
    ws = wb["Guide"]
    title(ws, "NorthStar Layer 1 LP: Excel model", "A separate, live version of the Python model. HS3102, Team 15.")
    text(ws["A3"], "Model status", bold=True)
    text(ws["B3"], f"={overall}", color=GREEN, bold=True)
    text(ws["A4"], "Total cost (CU)", bold=True)
    text(ws["B4"], "=Cost!B10", color=GREEN, bold=True, fmt=NUM)
    rows = [
        ("What this is", ""),
        ("", "Every constraint, cost and check here is a live Excel formula, written separately from the Python equations. So this workbook independently re-checks the plan that Python found."),
        ("", "The decision cells hold the HiGHS optimal solution as values."),
        ("Important limit: re-optimizing", ""),
        ("", f"The full LP has {variable_count:,} active variables. Excel's built-in Solver handles only 200, so it can't re-optimize this model."),
        ("", "To re-optimize after changing inputs, either run run_lp.py and rebuild this workbook with run_excel.py, or try the free OpenSolver add-in. OpenSolver hasn't been tested with this workbook."),
        ("", "If you change an input without re-solving, the Checks sheet still works: it shows whether the current plan is still valid. It can't tell you whether the plan is still the cheapest."),
        ("Try Solver on the small example", ""),
        ("", "Hand_Example holds example E1, with 22 variables, already set up for Solver. Enable it under File > Options > Add-ins > Solver Add-in. Then open Data > Solver on that sheet and click Solve."),
        ("", "If the settings don't appear: Objective E21, minimize. Changing cells E7:H12. Constraints E15:H17 = 0, E18:H18 >= 0, E19 >= 0, H8:H9 = 0. Tick non-negative, and choose Simplex LP. The answer should be 1,120."),
        ("Sheets", ""),
        ("Assumptions", "Every assumption, why it was chosen, how it was validated, and its evidence level"),
        ("Decisions", "Your rulings and method decisions"),
        ("Inputs", "Model parameters, linked to the data sheets. C is the input to change"),
        ("Variables", "Production, shipments, stock, lost sales and overtime"),
        ("Arrivals", "Applies lead times: what reaches each destination each day"),
        ("Constraints", "All constraints, day by day"),
        ("Cost", "The objective, by term, and a production chart"),
        ("Checks", "Pass or fail for each rule, and the overall status"),
        ("Results", "Schedules, fill rates and case comparison"),
        ("Duality", "Layer 2: strong duality check, shadow prices and what causes the bottleneck"),
        ("Sensitivity", "Layer 2: re-solved experiments against local predictions"),
        ("Envelope", "Layer 2: optimal cost as line hours change, and its slope"),
        ("Simplex", "Layer 3: revised simplex benchmark against HiGHS and MATLAB, and an iteration log"),
        ("MILP", "Layer 4: LP, setups and changeovers compared, with schedules. Results only: Excel's Solver can't handle this model"),
        ("Baseline", "Week 5: siloed-rules baseline against the LP and 4b. Provisional until Week 9"),
        ("Integrated", "Task 6: the integrated workforce and transport MILP against the LP and 4b. Results only"),
        ("Late_Delivery", "Additional Task 1: late delivery and expected churn, base case and sensitivity"),
        ("Test_Log", "Every test from the last completed run_all_tests.py: conditions, values and interpretation"),
        ("Hand_Example", "Small version you can solve with Excel's Solver"),
        ("Data_...", "The 13 project CSV tables, unchanged"),
        ("Colours", ""),
        ("Blue text", "Typed values, including decision cells"),
        ("Black text", "Formulas on the same sheet"),
        ("Green text", "Links to another sheet"),
        ("Yellow fill", "Decision cells and the C input"),
        ("Grey fill", "Shipments not allowed, because they would arrive after day 21"),
        ("Scope", ""),
        ("", "This workbook covers data, assumptions, the Layer 1 LP, the Layer 2 duality analysis and the Layer 3 simplex benchmark. No MILP, stochastic or simulation layers exist yet."),
        ("", "Layer 2 and 3 sheets hold typed results from Python, and they won't update if you change an input here. Only the strong-duality comparison uses a live cost."),
        ("", "Costs are in synthetic cost units (CU), so compare them relatively. The LP treats the forecast as certain and has no outages."),
    ]
    row = 6
    for key, value in rows:
        if key and not value:
            text(ws.cell(row, 1), key, bold=True, fill=SUB_FILL)
            ws.cell(row, 2).fill = SUB_FILL
        else:
            text(ws.cell(row, 1), key, bold=bool(key))
            text(ws.cell(row, 2), value, wrap=True)
        row += 1
    widths(ws, {"A": 32, "B": 110})


def build_workbook(root, inst, sol, register, comparison, path):
    from northstar.data import validate

    config_final = Path(root) / "data" / "final"
    tables = validate.load_tables(config_final)
    refs = Refs(tables)
    wb = Workbook()
    wb._named_styles["Normal"].font = Font(name=FONT, size=10)
    wb.active.title = "Guide"
    build_assumptions(wb, register)
    build_decisions(wb, root)
    a = build_inputs(wb, inst, refs)
    v = build_variables(wb, inst, sol)
    arr = build_arrivals(wb, inst, v, a)
    ranges = build_constraints(wb, inst, v, a, arr)
    cost = build_cost(wb, inst, v, a, sol.objective)
    overall = build_checks(wb, inst, v, ranges, cost)
    build_results(wb, inst, v, a, overall, comparison)
    duality_status = build_duality_sheets(wb, root, inst)
    build_simplex_sheet(wb, root)
    build_milp_sheet(wb, root)
    build_baseline_sheet(wb, root)
    build_integrated_sheet(wb, root)
    build_late_delivery_sheet(wb, root)
    build_stochastic_sheet(wb, root)
    build_test_log_sheet(wb, root)
    build_hand_example(wb)
    add_data_sheets(wb, tables)
    active = len(sol.production) + len(sol.shipments) + len(sol.inventory) + len(sol.shortages) + len(sol.overtime)
    build_guide(wb, inst, active, overall)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return {"variables": active, "overall_cell": overall, "make_cell": f"Variables!{day_col(4)}{v['make']['P1', 'F1']}", "duality_cell": duality_status}
