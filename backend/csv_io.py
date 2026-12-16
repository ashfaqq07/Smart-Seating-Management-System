"""
CSV import and export utilities for SmartSeat students and seating rosters.
"""
import csv
import io
from typing import List, Dict, Any, Tuple
from .seed_data import normalize_department


def parse_students_csv(csv_content: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    students = []
    errors = []
    reader = csv.reader(io.StringIO(csv_content.strip()))

    header = None
    for row_idx, row in enumerate(reader, 1):
        if not row or not any(cell.strip() for cell in row):
            continue

        if header is None:
            first_col = row[0].strip().lower()
            if any(k in first_col for k in ("reg", "roll", "id", "student")):
                header = [c.strip().lower().replace(" ", "_") for c in row]
                continue
            else:
                header = ["reg_no", "name", "department", "section", "semester", "email"]

        try:
            col_map = {header[i]: row[i].strip() for i in range(min(len(header), len(row)))}

            reg_no = (
                col_map.get("reg_no")
                or col_map.get("reg")
                or col_map.get("registration_number")
                or (row[0].strip() if len(row) > 0 else "")
            ).upper()
            name = col_map.get("name") or col_map.get("student_name") or (row[1].strip() if len(row) > 1 else "")
            dept_raw = col_map.get("department") or col_map.get("dept") or (row[2].strip() if len(row) > 2 else "")
            dept = normalize_department(dept_raw) if dept_raw else normalize_department("")
            sec = (col_map.get("section") or (row[3].strip() if len(row) > 3 else "") or "A").upper()
            sem_raw = col_map.get("semester") or col_map.get("sem") or (row[4].strip() if len(row) > 4 else "")
            sem = int(sem_raw) if sem_raw and sem_raw.isdigit() else 4
            email = col_map.get("email") or (row[5].strip() if len(row) > 5 else None) or None

            if not reg_no or not name:
                errors.append(f"Row {row_idx}: Missing required registration number or name.")
                continue

            students.append({
                "reg_no": reg_no,
                "name": name,
                "department": dept,
                "section": sec,
                "semester": sem,
                "email": email,
            })
        except Exception as e:
            errors.append(f"Row {row_idx}: {str(e)}")

    return students, errors
