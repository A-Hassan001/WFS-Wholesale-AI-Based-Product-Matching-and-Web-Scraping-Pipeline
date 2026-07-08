@echo off

echo ==========================
echo RUNNING PIPELINE
echo ==========================

python run_pipeline.py

if %errorlevel% neq 0 (
    echo.
    echo ❌ ERROR: Pipeline failed!
) else (
    echo.
    echo ✅ SUCCESS: Pipeline completed!
)

pause