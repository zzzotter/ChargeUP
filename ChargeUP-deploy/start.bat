@echo off
setlocal
cd /d "%~dp0"

where docker >nul 2>nul
if errorlevel 1 (
    echo [错误] 没有找到 Docker。请先安装 Docker Desktop：
    echo        https://www.docker.com/products/docker-desktop/
    echo        安装后启动 Docker Desktop，再双击本脚本。
    pause
    exit /b 1
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo [首次运行] 已生成 .env。
    echo 请把其中的 POSTGRES_PASSWORD 改成你自己的强密码，保存后重新双击本脚本。
    notepad ".env"
    pause
    exit /b 0
)

echo 正在构建并启动 ChargeUP（首次约 3-8 分钟）...
docker compose up -d --build
if errorlevel 1 (
    echo [错误] 启动失败，请把上面的报错发给开发者。
    pause
    exit /b 1
)

echo 等待服务就绪...
timeout /t 10 /nobreak >nul
start "" "http://127.0.0.1:8080"
echo.
echo 已启动：http://127.0.0.1:8080
echo 停止服务：双击 stop.bat
pause