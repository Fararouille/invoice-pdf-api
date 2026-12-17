@echo off
echo ========================================
echo  Invoice PDF API - Starting Server
echo ========================================
cd /d "%~dp0"
if not exist "venv" (
    echo Creating virtual environment...
    python -m venv venv
)
call venv\Scripts\activate.bat
pip install -r requirements.txt -q
echo.
echo API Docs:  http://localhost:8000/docs
echo Health:    http://localhost:8000/health
echo Invoices:  http://localhost:8000/invoices
echo.
echo Seeding demo data...
python seed_demo.py
echo.
python main.py
