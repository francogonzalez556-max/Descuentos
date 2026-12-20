@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Trayendo lo ultimo de GitHub...
git pull --rebase --quiet
python actualizar\actualizar.py %*
echo.
echo Precios de supermercados...
python actualizar\super\actualizar_super.py
echo.
echo Publicando...
git add -A docs/data.json docs/logos docs/super actualizar/datos actualizar/geo_cache.json
git diff --cached --quiet && (echo Sin cambios.) || (git commit -q -m "Descuentos actualizados desde el PC" && git -c credential.helper=manager push --quiet && echo Listo: el celular tendra los datos nuevos en 1-2 minutos.)
echo.
pause
