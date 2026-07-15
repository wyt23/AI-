@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

echo ========================================
echo   AI 自动化文献综述系统
echo ========================================
echo.

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 正在创建虚拟环境 .venv ...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo.
        echo 创建虚拟环境失败。请先安装 Python 3.10+，并勾选 Add Python to PATH。
        pause
        exit /b 1
    )
)

echo [2/3] 正在安装/检查依赖 ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo 依赖安装失败。请检查网络或 pip 源。
    pause
    exit /b 1
)

echo [3/3] 正在启动页面 ...
echo.
echo 浏览器地址: http://127.0.0.1:8501
echo 按 Ctrl+C 可以停止服务。
echo.
".venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501

pause
