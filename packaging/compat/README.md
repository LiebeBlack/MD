# DLLs de compatibilidad

Aquí puedes dejar cualquier `*.dll` que falte en el equipo donde corre el
launcher (Windows LTSC recortado, imágenes sin componentes opcionales...).

El build las copia a `dist/AZeroCraft/_internal/compat/` y el launcher las
**precarga al arrancar**, antes de crear la ventana. Hace falta precargarlas
porque Qt carga sus plugins con `LOAD_WITH_ALTERED_SEARCH_PATH`, y en esa
cadena Windows no mira los directorios añadidos con `os.add_dll_directory`:
si una dependencia no está ya cargada, el plugin de plataforma falla con
*"no Qt platform plugin could be initialized"*.

## Cómo añadir una

1. Copia la DLL (x64) en esta carpeta.
2. `.\build.ps1`
3. El verificador del paquete (`tools\verify_bundle.py`) comprueba que la
   DLL carga de verdad; si le falta una dependencia, el build se detiene
   diciendo cuál.

## Caso conocido: `ColorAdapterClient.dll`

`build\icm\ColorAdapterClient.dll` lo genera `tools\build_icm_shim.py`
(clang) y es un shim del componente de color de Windows: sin él,
`mscms.dll` no carga y `qwindows.dll` aborta. Solo se usa si el sistema no
trae el suyo en `%SystemRoot%\System32\ColorAdapterClient.dll`.

Si prefieres usar la DLL original de Microsoft, cópiala aquí con el nombre
`ColorAdapterClient.dll` y el build la incluirá igualmente.
