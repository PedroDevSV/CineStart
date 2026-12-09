@echo off
rem CineStart - doble clic para arrancar en Windows (necesita Docker Desktop abierto).
rem Llama a arrancar.ps1, que hace todo el trabajo. Acepta sus mismas opciones, por ejemplo:
rem   CineStart.bat local -Demo     (con admin y datos de demostracion)
rem   CineStart.bat parar           (parar los contenedores)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0arrancar.ps1" %*
if errorlevel 1 (
  echo.
  echo No se ha podido arrancar CineStart. Revisa el mensaje de arriba.
  pause
  exit /b 1
)
rem Si ha arrancado, se abre la web en el navegador
if /i not "%~1"=="parar" if /i not "%~1"=="reset" start "" http://localhost:8080
echo.
pause
