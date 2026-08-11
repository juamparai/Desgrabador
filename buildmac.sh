#!/bin/bash
echo "Activando virtualenv..."
source venv/bin/activate

echo ""
echo "Instalando dependencias..."
pip install -r requirements.txt

echo ""
echo "Construyendo .app para macOS..."
pyinstaller -F --windowed --additional-hooks-dir=. --name "Desgrabador" desgrabador.py

echo ""
echo "Listo! La aplicacion esta en: dist/Desgrabador.app"
