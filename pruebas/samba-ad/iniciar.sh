#!/bin/sh
# Aprovisiona el dominio de pruebas (la primera vez), carga la semilla de usuarios y deja Samba en
# primer plano. Todo se parametriza por variables de entorno (valores por defecto de PRUEBA).
set -eu

REALM="${SAMBA_REALM:-MAIPU.TEST}"
DOMINIO="${SAMBA_DOMINIO:-MAIPU}"
ADMIN_CLAVE="${SAMBA_ADMIN_CLAVE:-Admin-Prueba-2026!}"
TLS=/var/lib/samba/private/tls-pruebas

if [ ! -f /var/lib/samba/private/sam.ldb ]; then
    /usr/local/bin/certificados.sh
    rm -f /etc/samba/smb.conf
    samba-tool domain provision \
        --realm="$REALM" --domain="$DOMINIO" --server-role=dc \
        --dns-backend=SAMBA_INTERNAL --adminpass="$ADMIN_CLAVE" \
        --option="tls enabled = yes" \
        --option="tls keyfile = $TLS/servidor.key" \
        --option="tls certfile = $TLS/servidor.pem" \
        --option="tls cafile = $TLS/ca.pem" >/dev/null 2>&1
    /usr/local/bin/semilla.sh
    # La CA de pruebas: las pruebas la usan como DIRECTORIO_CA_ARCHIVO (equivalente a la CA
    # interna del AD municipal).
    cp "$TLS/ca.pem" /var/lib/samba/ca-pruebas.pem
    chmod 644 /var/lib/samba/ca-pruebas.pem
fi

touch /var/lib/samba/listo
# --debug-stdout: los logs de Samba van a `docker logs` en vez de a archivos dentro del contenedor.
exec samba --foreground --no-process-group --debug-stdout --debuglevel="${SAMBA_LOG_NIVEL:-1}"
