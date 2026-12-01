# El Corresponsal — versión web

Este repositorio publica el periódico como una página web estática mediante GitHub Pages.
El generador Python se ejecuta en GitHub Actions; el visitante solo necesita abrir el enlace web.

## Cómo instalarlo en GitHub

1. Crea un repositorio nuevo en GitHub.
2. Sube al repositorio todos los archivos y carpetas de este ZIP, manteniendo la carpeta `.github`.
3. Abre **Settings → Pages**.
4. En **Build and deployment → Source**, selecciona **GitHub Actions**.
5. Ve a **Actions**, abre el flujo **Actualizar y publicar el periódico** y pulsa **Run workflow**.
6. Cuando termine correctamente, abre **Settings → Pages** para ver el enlace de tu periódico.

El periódico se vuelve a generar automáticamente cada 30 minutos y también puedes actualizarlo manualmente desde Actions.

## Importante

- GitHub Pages aloja la página; GitHub Actions ejecuta Python para generar el HTML.
- Si alguna fuente RSS no responde, el periódico seguirá publicándose con las fuentes disponibles.
- El programa necesita conexión a Internet durante la generación.
