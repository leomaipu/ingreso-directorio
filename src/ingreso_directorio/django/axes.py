"""
Nombre de usuario con que django-axes cuenta los intentos fallidos (AXES_USERNAME_CALLABLE).

Sin esto, axes usa el texto tal cual: "Fernanda", "fernanda" y "MAIPU\\fernanda" serían tres
usuarios distintos y cada variante tendría su propio cupo de intentos. Se normaliza igual que
para el directorio (UsuarioIngresado). Aplica también a las cuentas locales: solo cambia cómo se
CUENTAN los intentos, no cómo se valida la contraseña.

En settings.py: AXES_USERNAME_CALLABLE = "ingreso_directorio.django.axes.usuario_para_axes"
"""

from ingreso_directorio.dominio import UsuarioIngresado


def usuario_para_axes(request, credentials):
    texto = (credentials or {}).get("username")
    if texto is None and request is not None:
        texto = request.POST.get("username")
    usuario = UsuarioIngresado.desde_texto(texto)
    if usuario is not None:
        return usuario.valor
    return texto if isinstance(texto, str) else ""
