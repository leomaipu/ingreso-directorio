#!/bin/sh
# Usuarios y grupos de prueba. Cada uno representa un caso que las pruebas de integración
# (tests/test_integracion_samba.py) verifican. Claves conocidas a propósito.
set -eu

CLAVE="${SAMBA_USUARIOS_CLAVE:-Clave-Prueba-2026!}"
SVC_CLAVE="${SAMBA_SERVICIO_CLAVE:-Servicio-Prueba-2026!}"
REALM="${SAMBA_REALM:-MAIPU.TEST}"
BASE="DC=$(echo "$REALM" | sed 's/\./,DC=/g')"
CORREO="$(echo "$REALM" | tr '[:upper:]' '[:lower:]')"
SAM=/var/lib/samba/private/sam.ldb

usuario() {  # usuario <sAMAccountName> <nombre> <apellido> [opciones extra de samba-tool]
    nombre_cuenta="$1"; nombre="$2"; apellido="$3"; shift 3
    samba-tool user create "$nombre_cuenta" "$CLAVE" --given-name="$nombre" --surname="$apellido" \
        --mail-address="$nombre_cuenta@$CORREO" "$@" >/dev/null
}

# Cuenta de servicio (solo lectura del directorio): la que usa la app para buscar al funcionario.
samba-tool user create svc-reservas "$SVC_CLAVE" >/dev/null
samba-tool user setexpiry svc-reservas --noexpiry >/dev/null

# Grupo de acceso y un grupo hijo (pertenencia anidada).
samba-tool group add Reservas-Panel >/dev/null
samba-tool group add Reservas-Equipo >/dev/null
samba-tool group addmembers Reservas-Panel Reservas-Equipo >/dev/null

usuario fernanda.delvalle Fernanda "Del Valle"     # miembro directo
usuario anidado Ana Nidada                          # miembro por grupo anidado
usuario fuera Fuera "Del Grupo"                     # válido en AD, sin acceso al panel
usuario deshabilitado Des Habilitado                # miembro, pero cuenta deshabilitada
usuario cambiar.clave Debe Cambiar --must-change-at-next-login   # miembro, clave por cambiar
usuario jperez Juan Perez                           # UPN distinto del sAMAccountName
usuario bloqueable Blo Queable                      # para probar que la app no bloquea la cuenta AD
usuario concurrente Con Currente                    # ídem, con ingresos simultáneos
usuario admin.local Admin Local                     # mismo nombre que una cuenta local de Django

samba-tool group addmembers Reservas-Panel fernanda.delvalle,deshabilitado,cambiar.clave,jperez,bloqueable,concurrente,admin.local >/dev/null
samba-tool group addmembers Reservas-Equipo anidado >/dev/null
samba-tool user disable deshabilitado >/dev/null

# UPN distinto: entra como juan.perez@$CORREO, pero su cuenta es jperez.
cat <<EOF | ldbmodify -H "$SAM" >/dev/null
dn: CN=Juan Perez,CN=Users,$BASE
changetype: modify
replace: userPrincipalName
userPrincipalName: juan.perez@$CORREO
EOF

# Bloqueo de cuentas como en un AD real (5 intentos): las pruebas verifican que la app corta antes.
samba-tool domain passwordsettings set --account-lockout-threshold=5 \
    --account-lockout-duration=30 --reset-account-lockout-after=30 >/dev/null
