import pandas as pd

G0 = 9.80665  # standard gravity, m/s^2 (NIST/CODATA); Isp = F / (mdot * g0)

# Telemetry is read by column position (header row required):
#   D = thrust F (N), E = chamber pressure Pc (kPa), F = propellant mass flow mdot (kg/s)
_REQUIRED_COLS = {3: "Thrust, N (column D)", 4: "Chamber pressure, kPa (column E)",
                  5: "Mass flow, kg/s (column F)"}
_MIN_COLUMNS = 6


def process_excel(file, start_row=0):
    """Average thrust, Pc and mdot from `start_row` (the steady-state point) onward
    and derive specific impulse (Isp = F / (mdot * g0)) and jet power (F^2 / (2 mdot))
    from the averages."""
    df = pd.read_excel(file, engine="openpyxl")

    if df.shape[1] < _MIN_COLUMNS:
        raise ValueError(
            f"Excel file has only {df.shape[1]} column(s); expected at least {_MIN_COLUMNS}. "
            "Ensure thrust (N) is in column D, chamber pressure (kPa) in column E, "
            "and mass flow (kg/s) in column F."
        )

    for col_idx, col_name in _REQUIRED_COLS.items():
        if not pd.api.types.is_numeric_dtype(df.iloc[:, col_idx]):
            raise ValueError(
                f"{col_name} contains non-numeric data. "
                "Check that the correct file was uploaded and the columns are in the right positions."
            )

    if start_row >= len(df):
        start_row = 0

    steady = df.iloc[start_row:]

    if steady.empty:
        raise ValueError("No data rows found after the selected steady-state point.")

    thrust = float(steady.iloc[:, 3].mean())
    pc = float(steady.iloc[:, 4].mean())
    mdot = float(steady.iloc[:, 5].mean())
    if mdot <= 0:
        raise ValueError("Average mass flow must be greater than zero to compute specific impulse.")

    return {
        "avg_thrust": round(thrust, 2),
        "avg_pc":     round(pc, 2),
        "avg_mdot":   round(mdot, 4),
        "avg_isp":    round(thrust / (mdot * G0), 1),
        # Jet power = F^2 / (2 mdot) = 0.5 * mdot * ve^2, in kW
        "avg_jet_kw": round(thrust ** 2 / (2 * mdot) / 1000, 1),
    }
