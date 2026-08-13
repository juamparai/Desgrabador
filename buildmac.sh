#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -x venv/bin/python ]; then
    python3 -m venv venv
fi

venv/bin/pip install -r requirements.txt
venv/bin/pyinstaller --noconfirm --clean --windowed --onedir \
    --name Desgrabador \
    --distpath "$(pwd)/dist" \
    --workpath "$(pwd)/build" \
    --specpath "$(pwd)" \
    app.py

echo ""
echo "App en: dist/Desgrabador.app"
echo "El modelo medium (~1.5 GB) se descarga la 1era vez en dist/modelos/"