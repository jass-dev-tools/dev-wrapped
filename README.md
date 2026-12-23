# Dev Wrapped

Cuenta en **dos minutos** cómo construiste tus productos. El vídeo sigue las funciones que usan las personas, las integraciones cloud que las hacen posibles y las cifras que puedes demostrar. Termina con un agradecimiento al equipo.

## Empieza con el prompt

1. Copia [PROMPT.md](PROMPT.md) en un asistente con acceso de lectura a tus repositorios o adjunta el archivo y escribe «Empieza por el paso 1».
2. Elige el año, tus cuentas y los repositorios. Agrupa los que forman parte de un mismo producto y escoge alias que puedas publicar.
3. Revisa el guion de 120 segundos, las métricas, los proveedores y los créditos. Pide cambios o aprueba la propuesta antes de generar el vídeo. La exportación a MP4 depende de las herramientas del asistente.

**Una escena ficticia.** Una persona sube una factura y sigue trabajando. La cámara acompaña el archivo hasta Amazon S3. Una función de AWS Lambda extrae los datos y actualiza HubSpot. En pantalla se ve la mejora de 40 a 8 segundos por factura. En tu vídeo, cada paso y cada cifra necesitan evidencia.

## Opción local para ahorrar tokens

Si tienes los repositorios clonados, [wrapped.py](scripts/wrapped.py) calcula los totales y selecciona ejemplos antes de que el modelo lea nada. Solo necesitas Python 3.9 o posterior y una versión reciente de Git. No requiere paquetes, claves ni una cuenta de IA para calcular el resumen.

Desde la raíz de Dev Wrapped, sustituye los ejemplos por tus rutas, tu año y tus correos de autor. Usa clones locales de confianza y comprueba que la rama que quieres analizar esté actualizada.

```sh
python3 scripts/wrapped.py --year 2026 \
  --author 'dev@example.org' --author 'alias@example.org' \
  --repo 'Facturas=../facturas-api' \
  --repo 'Facturas=../facturas-web' \
  --repo 'Buscador=../buscador'
```

El script no cambia los clones. El ejemplo agrupa tres repositorios en dos productos. Lee primero el resumen y comparte solo la información revisada que necesite el asistente.

| Archivo privado en `.wrapped/2026/` | Cuándo usarlo |
| --- | --- |
| `resumen.json` | Para elegir los temas. Incluye días, commits por mes y producto, tipos de cambio y pistas sobre terceros. |
| `evidencias.json` | Para contrastar historias. Contiene fechas, asuntos abreviados e identificadores de commits. Revisa los títulos antes de compartirlos. |
| `equipo.json` | Para preparar los créditos. Contiene nombres de autores y coautores sin asociarlos con repositorios. Confirma qué nombres pueden publicarse. |

Usa `--ref origin/main` para elegir otra referencia común en lugar de `HEAD`. Con `--top 3` se seleccionan tres ejemplos por producto y se añaden los necesarios para cubrir servicios aún sin ejemplo. Para repetir el análisis usa un directorio nuevo como `--out .wrapped/segunda-pasada`. La carpeta `.wrapped/` está excluida de Git en este proyecto. Mantén los informes fuera de cualquier carpeta pública.

## Qué significan los datos

- Cuenta commits sin merge por fecha de autor en UTC. Compara los correos exactos de autor principal tras aplicar las reglas de Git de `.mailmap`. Excluye cuentas automáticas conocidas. Cada SHA cuenta una vez y se asigna al primer producto indicado que lo contiene. Los días activos de distintos productos pueden coincidir.
- El análisis cubre el historial alcanzable desde la referencia elegida. No distingue subproductos de un monorepo ni detecta todos los cambios reescritos. Los clones incompletos pueden sesgar los resultados. Para PRs, revisiones y despliegues hace falta contrastar datos de la plataforma.
- `feat` y `fix` clasifican asuntos de commits. Varios commits pueden corresponder a una sola funcionalidad.
- Las pistas de AWS, Azure, Google Cloud y herramientas como Stripe, HubSpot o Slack proceden de patrones en líneas añadidas de código y configuración. Los números indican commits con coincidencias. Una misma modificación puede mencionar varios servicios. Verifica la integración y su estado antes de incluirla en el vídeo.

## Contribuye

Abre una *issue* con un ejemplo ficticio o envía una *pull request*. Puedes mejorar una escena en el prompt o añadir un patrón de integración y su prueba. Ejecuta `python3 -m unittest discover -s tests -v` para probar el script con repositorios temporales. No adjuntes informes reales, credenciales ni datos de compañeros.

[Licencia MIT](LICENSE)
