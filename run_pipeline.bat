@echo off
echo ================================================
echo  Iniciando pipeline de descarga y renombrado PDF
echo ================================================
echo.

REM Activa el entorno virtual (si existe)
if exist ".venv\Scripts\activate" (
    call .venv\Scripts\activate
)

REM Ejecuta el script principal
python main.py

echo.
echo ================================================
echo     PROCESO FINALIZADO
echo ================================================
pause
