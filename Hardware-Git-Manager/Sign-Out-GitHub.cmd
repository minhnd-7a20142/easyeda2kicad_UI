@echo off
setlocal
chcp 65001 >nul
title Hardware Git Manager - Sign out GitHub

where gh >nul 2>&1
if errorlevel 1 (
    echo GitHub CLI ^(gh^) chưa được cài hoặc không có trong PATH.
    pause
    exit /b 1
)

if "%~1"=="" (
    gh auth logout --hostname github.com
) else (
    gh auth logout --hostname github.com --user "%~1"
)

echo.
echo Đã hoàn tất thao tác đăng xuất.
timeout /t 2 >nul
