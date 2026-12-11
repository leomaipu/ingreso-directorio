#!/bin/sh
# CA y certificado TLS del controlador de pruebas, con las extensiones que trae un certificado de
# una CA de Windows (AD CS): basicConstraints, keyUsage, Subject/Authority Key Identifier, EKU
# serverAuth y el nombre en subjectAltName. El certificado que Samba autogenera no trae Authority
# Key Identifier, y Python 3.13 (verificación X.509 estricta) lo rechaza, igual que rechazaría un
# certificado así en el AD real.
set -eu

DIR=/var/lib/samba/private/tls-pruebas
NOMBRE="${SAMBA_NOMBRE_TLS:-dc1.maipu.test}"
mkdir -p "$DIR"
cd "$DIR"

openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -keyout ca.key -out ca.pem \
    -subj "/CN=CA de pruebas MAIPU.TEST" \
    -addext "basicConstraints=critical,CA:TRUE" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -addext "subjectKeyIdentifier=hash" 2>/dev/null

openssl req -newkey rsa:2048 -nodes -keyout servidor.key -out servidor.csr -subj "/CN=$NOMBRE" 2>/dev/null
cat > extensiones.cnf <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
subjectAltName=DNS:$NOMBRE
EOF
openssl x509 -req -in servidor.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 825 \
    -extfile extensiones.cnf -out servidor.pem 2>/dev/null

chmod 600 ca.key servidor.key
rm -f servidor.csr extensiones.cnf
