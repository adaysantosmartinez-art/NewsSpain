# NewsSpain como aplicación instalable (PWA)

## Publicar los cambios
1. En tu repositorio `NewsSpain`, reemplaza `generar.py` por el de esta carpeta.
2. Reemplaza `.github/workflows/publicar.yml` por el de esta carpeta.
3. Sube `manifest.webmanifest`, `service-worker.js` y la carpeta `icons` al nivel principal del repositorio.
4. Comprueba que `manifest.webmanifest`, `service-worker.js`, `generar.py` y `periodico.html` están en el nivel principal, y que `publicar.yml` está en `.github/workflows/`.
5. En GitHub → Actions, ejecuta **Actualizar y publicar NewsSpain**.
6. Espera a que termine en verde y abre https://adaysantosmartinez-art.github.io/NewsSpain/

## Instalar en el móvil
- Android: abre la web en Chrome y usa «Instalar aplicación» o «Añadir a pantalla de inicio».
- iPhone: abre la web en Safari → Compartir → «Añadir a pantalla de inicio».

La portada intenta cargar la versión más reciente desde Internet y conserva una copia básica para cuando no haya conexión. Las noticias no se actualizan mágicamente sin conexión.
