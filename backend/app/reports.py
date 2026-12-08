from io import BytesIO
import pandas as pd
from .finance import summary, variance_table


def _safe_for_excel(df: pd.DataFrame) -> pd.DataFrame:
    safe = df.copy()
    for column in safe.select_dtypes(include=["object", "string"]).columns:
        def escape_formula(value):
            if not isinstance(value, str):
                return value
            # Excel may ignore leading whitespace/control characters before a formula.
            stripped = value.lstrip(" \t\r\n")
            if value.startswith(("\t", "\r", "\n")) or stripped.startswith(("=", "+", "-", "@")):
                return "'" + value
            return value

        safe[column] = safe[column].map(escape_formula)
    return safe


def build_report(df: pd.DataFrame) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame([summary(df)]).to_excel(writer, sheet_name="Executive Summary", index=False)
        _safe_for_excel(pd.DataFrame(variance_table(df))).to_excel(writer, sheet_name="Department Variance", index=False)
        _safe_for_excel(df).to_excel(writer, sheet_name="Source Data", index=False)
        for sheet in writer.book.worksheets:
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            for column_cells in sheet.columns:
                width = min(max(len(str(cell.value or "")) for cell in column_cells) + 2, 36)
                sheet.column_dimensions[column_cells[0].column_letter].width = max(width, 12)
    return output.getvalue()
