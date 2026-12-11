# syntax=docker/dockerfile:1
#
# Controlador de dominio Active Directory DE PRUEBAS (Samba 4, GPL-3.0) para probar el login de
# funcionarios por LDAPS sin depender del AD municipal. Solo para desarrollo y CI: dominio
# MAIPU.TEST, claves conocidas, sin persistencia. NUNCA usar en un servidor real.
#
# Construir y levantar: ver pruebas/samba-ad/README.md.
# Corre como root a propósito (Sonar S6471, riesgo aceptado): un controlador de dominio Samba
# necesita root para aprovisionar el dominio y administrar sysvol, y no tiene modo sin privilegios.
# Es aceptable solo porque esta imagen nunca sale de desarrollo y CI.
FROM debian:bookworm-slim

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        samba samba-ad-provision samba-dsdb-modules samba-vfs-modules winbind ldb-tools openssl \
    && rm -rf /var/lib/apt/lists/*

COPY iniciar.sh semilla.sh certificados.sh /usr/local/bin/
RUN chmod 755 /usr/local/bin/iniciar.sh /usr/local/bin/semilla.sh /usr/local/bin/certificados.sh

# 636: LDAPS. Es el único puerto que usan las pruebas (la app nunca habla LDAP sin TLS).
EXPOSE 636

# Listo cuando el puerto LDAPS acepta conexiones (no basta con que el proceso exista).
HEALTHCHECK --interval=3s --timeout=3s --start-period=60s --retries=40 \
  CMD test -f /var/lib/samba/listo && timeout 2 openssl s_client -connect 127.0.0.1:636 </dev/null >/dev/null 2>&1

ENTRYPOINT ["/usr/local/bin/iniciar.sh"]
