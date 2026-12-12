@echo off
setlocal
cd /d "%~dp0"
docker compose down
echo 已停止 ChargeUP（数据卷保留；如需连数据一起删除：docker compose down -v）
pause