@echo off
echo Activando virtualenv...
call venv\Scripts\activate

echo.
echo Instalando dependencias...
pip install -r requirements.txt

echo.
echo Construyendo executable...
pyinstaller -F -w --additional-hooks-dir=. --name "Desgrabador" desgrabador.py

echo.
echo Listo! El executable esta en: dist\Desgrabador.exe
pause
