@echo off
rem Opens the dashboard in the browser (Windows):
rem     dashboard --output <the folder given to run>
rem Needs Streamlit:  pip install -r requirements.txt  (in the Python you run this with)
setlocal
set "OUT=output"
if /i "%~1"=="--output" set "OUT=%~2"
rem Make the output path absolute, then start in the project folder so
rem Streamlit finds the theme in .streamlit\config.toml.
for %%I in ("%OUT%") do set "OUT=%%~fI"
cd /d "%~dp0"
rem Prefer "python" (the active virtual environment, if any), else the "py" launcher.
where python >nul 2>nul
if %errorlevel%==0 (
    python -m streamlit run dashboard\app.py -- --output "%OUT%"
) else (
    py -3 -m streamlit run dashboard\app.py -- --output "%OUT%"
)
