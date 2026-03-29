@echo off
chcp 65001 > nul
title スポーツ店 顧客管理システム

echo.
echo =====================================================
echo   ⚾  スポーツ店 顧客管理システム
echo =====================================================
echo.

:: Pythonの確認
python --version > nul 2>&1
if errorlevel 1 (
    echo [エラー] Pythonが見つかりません。
    echo Python 3.x をインストールしてから再度実行してください。
    echo https://www.python.org/downloads/
    pause
    exit /b 1
)

:: 作業ディレクトリをこのファイルの場所に設定
cd /d "%~dp0"

:: Flaskのインストール確認
python -c "import flask" > nul 2>&1
if errorlevel 1 (
    echo [準備中] Flaskをインストールしています...
    pip install flask werkzeug
    echo.
)

:: ブラウザを少し遅れて開く（アプリ起動後に開くため）
start "" /b cmd /c "timeout /t 2 > nul && start http://localhost:5000"

echo アプリを起動しています...
echo.
echo  このPCでアクセス   : http://localhost:5000
echo  他のPCからアクセス : http://%COMPUTERNAME% （またはIPアドレス）
echo.
echo  ※ このウィンドウを閉じるとアプリが停止します
echo  ※ 終了するには Ctrl+C を押してください
echo.
echo =====================================================
echo.

python app.py

echo.
echo アプリが停止しました。
pause
