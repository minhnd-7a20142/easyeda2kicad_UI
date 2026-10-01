@echo off
setlocal
chcp 65001 >nul
title Hardware Git Manager - Switch GitHub Account

where gh >nul 2>&1
if errorlevel 1 (
    echo GitHub CLI ^(gh^) chưa được cài hoặc không có trong PATH.
    echo Hãy cài GitHub CLI rồi chạy lại.
    pause
    exit /b 1
)

echo Tài khoản GitHub hiện tại:
gh auth status
echo.
echo Đang mở trình chọn tài khoản đã đăng nhập...
gh auth switch --hostname github.com
if errorlevel 1 (
    echo.
    echo Không có tài khoản khác hợp lệ để chuyển.
    echo Đang mở quy trình đăng nhập thêm tài khoản GitHub...
    gh auth login --hostname github.com --git-protocol https --web --clipboard
)

echo.
echo Tài khoản đang hoạt động sau khi cập nhật:
gh auth status --active --hostname github.com
echo.
echo Hoàn tất. Bạn có thể đóng cửa sổ này.
pause
