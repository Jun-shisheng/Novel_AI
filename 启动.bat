@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "backend\venv\Scripts\pythonw.exe" (
    echo 未找到 Python 虚拟环境，请先双击运行「安装.bat」。
    pause
    exit /b 1
)
if not exist "word_ai.py" (
    echo 未找到 word_ai.py，请确认文件完整。
    pause
    exit /b 1
)

echo WordAI 启动中...
start "" "%~dp0backend\venv\Scripts\pythonw.exe" "%~dp0word_ai.py"

echo.
echo 正在打开悬浮写作台，打开 Word 稿件后即可使用。
echo   在写作台选择走向、编辑候选稿，确认采纳后再写入 Word。
echo   Ctrl+Alt+空格    收起或恢复写作台
echo   Ctrl+Alt+Q       退出 WordAI
echo.
echo 启动失败时会弹出提示，详细日志见 logs\word_ai.log
timeout /t 3 >nul
