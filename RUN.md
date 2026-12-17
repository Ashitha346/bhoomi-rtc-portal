# Bhoomi RTC Digitization Portal — Execution & Operations Guide (Windows)

All commands below should be executed from the repository root (`C:\Users\ashit\Desktop\Bhoomi`) using Windows PowerShell.

---

## 1. Prerequisites Check
Ensure Python 3.12, Node.js v24, and PostgreSQL 19 are available:
```powershell
python --version
node --version
& "C:\Program Files\PostgreSQL\19\bin\psql.exe" --version
```

---

## 2. Environment Configuration
Copy `.env.example` to `.env` and fill in your database credentials:
```powershell
Copy-Item .env.example .env
```
Open `.env` in your text editor and set:
- `DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/bhoomi_db`
- `JWT_SECRET=<your-random-32-char-secret>`
- Ensure `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=False` is set.

---

## 3. Database Initialization & Alembic Migrations
Create the PostgreSQL database if it does not already exist:
```powershell
& "C:\Program Files\PostgreSQL\19\bin\createdb.exe" -U postgres bhoomi_db
```
Apply the database migrations to create all 10 tables, indexes, and constraints:
```powershell
$env:PYTHONPATH="C:\Users\ashit\Desktop\Bhoomi"
.venv\Scripts\alembic upgrade head
```

---

## 4. Provision Employee Accounts
You can batch import accounts or provision an account interactively with hidden password input:

### Option A: Batch import from CSV
```powershell
# Copy template and customize passwords
Copy-Item employees.example.csv employees.csv

# Run import
.venv\Scripts\python import_employees.py --csv employees.csv
```

### Option B: Interactive employee creation
```powershell
.venv\Scripts\python import_employees.py
```
*(Prompts for Employee ID, Full Name, Role [UPLOADER / VERIFIER], and Password with hidden console input).*

---

## 5. Starting the Backend API Server
Start FastAPI on port 8000:
```powershell
$env:PYTHONPATH="C:\Users\ashit\Desktop\Bhoomi"
$env:PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT="False"
.venv\Scripts\python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload
```
API Documentation will be live at: `http://localhost:8000/docs`

---

## 6. Starting the Background OCR & Extraction Worker
Open a separate PowerShell terminal to run the continuous background worker:
```powershell
$env:PYTHONPATH="C:\Users\ashit\Desktop\Bhoomi"
$env:PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT="False"
.venv\Scripts\python -m backend.app.worker --interval 2.0
```
*(To process currently pending jobs once and exit, run with `--once`).*

---

## 7. Starting the Frontend Web Portal
Open another PowerShell terminal for the Vite + React client:
```powershell
cd frontend
npm run dev
```
Open your browser at `http://localhost:5173`.

---

## 8. Running the Automated Test Suite
To run the full test suite (49 automated tests):
```powershell
$env:PYTHONPATH="C:\Users\ashit\Desktop\Bhoomi"
$env:PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT="False"
.venv\Scripts\pytest backend/tests/ -v
```

---

## 9. Multi-Laptop Shared LAN Deployment
To allow Uploader and Verifier laptops on the same network to connect to one central backend, PostgreSQL database, and file storage:
1. Run PostgreSQL and the FastAPI backend (`--host 0.0.0.0 --port 8000`) on the central host machine.
2. Run the frontend (`npm run dev`, already bound to `0.0.0.0:5173`) on the host machine and open `http://<HOST_LAN_IP>:5173` from client laptops (or set `VITE_API_BASE_URL=http://<HOST_LAN_IP>:8000/api/v1` in `frontend/.env`).
3. Ensure Windows Firewall allows inbound TCP traffic on ports `8000` and `5173`.
4. Add any custom non-LAN origins to `CORS_ORIGINS` in `.env` if needed; private LAN origins (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x`) are allowed automatically when `CORS_ALLOW_LAN=True`.
