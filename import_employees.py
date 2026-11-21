#!/usr/bin/env python3
"""import_employees.py

Utility script to seed or import government employees into the database.
Supports:
1. Batch import from employees.csv (employee_id, full_name, role, initial_password)
2. Interactive employee creation with hidden password input (getpass)

No passwords are ever hardcoded in source code.
"""

import sys
import os
import csv
import getpass
import argparse
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from backend.app.database import SessionLocal, Base, engine
from backend.app.models.employee import Employee, EmployeeRole, EmployeeStatus
from backend.app.services.auth_service import hash_password

def ensure_tables():
    Base.metadata.create_all(bind=engine)

def import_from_csv(csv_path: str):
    ensure_tables()
    path = Path(csv_path)
    if not path.exists():
        print(f"Error: CSV file not found at '{csv_path}'")
        print("Tip: You can copy 'employees.example.csv' to 'employees.csv' and edit it, or use --interactive.")
        sys.exit(1)

    db = SessionLocal()
    created_count = 0
    updated_count = 0

    try:
        with open(path, mode="r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            required_cols = {"employee_id", "full_name", "role", "initial_password"}
            if not required_cols.issubset(set(reader.fieldnames or [])):
                print(f"Error: CSV must contain headers: {', '.join(required_cols)}")
                sys.exit(1)

            for row in reader:
                emp_id = row["employee_id"].strip()
                full_name = row["full_name"].strip()
                role_str = row["role"].strip().upper()
                password = row["initial_password"]

                if not emp_id or not full_name or not password:
                    print(f"Skipping row with missing fields: {row}")
                    continue

                if role_str not in ("UPLOADER", "VERIFIER"):
                    print(f"Invalid role '{role_str}' for employee '{emp_id}'. Must be UPLOADER or VERIFIER.")
                    continue

                role_enum = EmployeeRole(role_str)
                hashed = hash_password(password)

                existing = db.query(Employee).filter(Employee.employee_id == emp_id).first()
                if existing:
                    existing.full_name = full_name
                    existing.role = role_enum
                    existing.password_hash = hashed
                    existing.status = EmployeeStatus.ACTIVE
                    updated_count += 1
                    print(f"Updated employee: {emp_id} ({full_name}) [{role_str}]")
                else:
                    new_emp = Employee(
                        employee_id=emp_id,
                        full_name=full_name,
                        role=role_enum,
                        password_hash=hashed,
                        status=EmployeeStatus.ACTIVE,
                    )
                    db.add(new_emp)
                    created_count += 1
                    print(f"Created employee: {emp_id} ({full_name}) [{role_str}]")

            db.commit()
            print(f"\nCSV Import Complete: {created_count} created, {updated_count} updated.")
    except Exception as e:
        db.rollback()
        print(f"Error during import: {e}")
        sys.exit(1)
    finally:
        db.close()

def create_interactive():
    ensure_tables()
    print("\n--- Create Government Employee Account (Interactive) ---")
    emp_id = input("Enter Employee ID (e.g. EMP_UP_001): ").strip()
    if not emp_id:
        print("Error: Employee ID cannot be blank.")
        sys.exit(1)

    full_name = input("Enter Full Name: ").strip()
    if not full_name:
        print("Error: Full Name cannot be blank.")
        sys.exit(1)

    print("\nSelect Role:")
    print("1. UPLOADER")
    print("2. VERIFIER")
    role_choice = input("Enter choice (1 or 2): ").strip()
    if role_choice == "1":
        role_enum = EmployeeRole.UPLOADER
    elif role_choice == "2":
        role_enum = EmployeeRole.VERIFIER
    else:
        print("Error: Invalid choice. Must be 1 or 2.")
        sys.exit(1)

    # Prompt with hidden password input (getpass)
    pwd1 = getpass.getpass("Enter Password: ")
    if not pwd1 or len(pwd1) < 4:
        print("Error: Password must be at least 4 characters.")
        sys.exit(1)

    pwd2 = getpass.getpass("Confirm Password: ")
    if pwd1 != pwd2:
        print("Error: Passwords do not match.")
        sys.exit(1)

    db = SessionLocal()
    try:
        existing = db.query(Employee).filter(Employee.employee_id == emp_id).first()
        hashed = hash_password(pwd1)
        if existing:
            existing.full_name = full_name
            existing.role = role_enum
            existing.password_hash = hashed
            existing.status = EmployeeStatus.ACTIVE
            db.commit()
            print(f"\nSuccessfully updated employee '{emp_id}' [{role_enum.value}].")
        else:
            new_emp = Employee(
                employee_id=emp_id,
                full_name=full_name,
                role=role_enum,
                password_hash=hashed,
                status=EmployeeStatus.ACTIVE,
            )
            db.add(new_emp)
            db.commit()
            print(f"\nSuccessfully created employee '{emp_id}' [{role_enum.value}].")
    except Exception as e:
        db.rollback()
        print(f"Error: {e}")
        sys.exit(1)
    finally:
        db.close()

def main():
    parser = argparse.ArgumentParser(description="Import or create Bhoomi portal employees.")
    parser.add_argument("--file", "-f", help="Path to employees CSV file", default=None)
    parser.add_argument("--interactive", "-i", action="store_true", help="Interactively create an employee")

    args = parser.parse_args()

    if args.interactive:
        create_interactive()
    elif args.file:
        import_from_csv(args.file)
    else:
        default_csv = Path("employees.csv")
        if default_csv.exists():
            import_from_csv(str(default_csv))
        else:
            print("No 'employees.csv' file found. Starting interactive mode...\n")
            create_interactive()

if __name__ == "__main__":
    main()
