/* Shim de compatibilidad para Windows sin el componente ICM-Base.
 *
 * mscms.dll (Administracion de color de Windows) importa estas cinco
 * funciones de ColorAdapterClient.dll. Windows 10 IoT Enterprise LTSC
 * recortado no trae el paquete Microsoft-Windows-ICM-Base, asi que
 * mscms.dll no puede cargarse, y como qwindows.dll (el plugin de
 * plataforma de Qt) importa mscms.dll, Qt aborta con:
 *
 *   "no Qt platform plugin could be initialized"
 *
 * El shim implementa las funciones como no-op que devuelven FALSE: mscms
 * lo interpreta como "el adaptador moderno no puede aplicar el LUT" y usa
 * su ruta clasica por GDI, que es justo lo que necesita el launcher para
 * dibujar la ventana. No redistribuye codigo de Microsoft ni implementa
 * logica de color.
 *
 * En un Windows sano el launcher ni siquiera carga este archivo
 * (azero/runtime_env.py solo registra la carpeta compat/ cuando
 * %SystemRoot%\System32\ColorAdapterClient.dll no existe).
 *
 * Compilado por tools/build_icm_shim.py con /NOENTRY y sin CRT: el DLL no
 * tiene dependencias, así que carga igual en cualquier Windows x64.
 */

#define SHIM_EXPORT __declspec(dllexport)

/* Todas devuelven FALSE (0): "no aplicado, usa la ruta clasica".
 * En x64 el convenio de llamada es unico, asi que los parametros no
 * influyen; se declaran como punteros genericos para no adivinar tipos
 * internos de Microsoft. */

SHIM_EXPORT int ModernColorGetGDILutFromHDC(void *hdc, void *lut)
{
    (void)hdc;
    (void)lut;
    return 0;
}

SHIM_EXPORT int ModernColorSetGDILut(void *a, void *b)
{
    (void)a;
    (void)b;
    return 0;
}

SHIM_EXPORT int ModernColorSetGDILutFromHDC(void *a, void *b)
{
    (void)a;
    (void)b;
    return 0;
}

SHIM_EXPORT int ModernColorSetLut(void *a, void *b)
{
    (void)a;
    (void)b;
    return 0;
}

SHIM_EXPORT int ModernColorSetMatrix(void *a, void *b)
{
    (void)a;
    (void)b;
    return 0;
}
