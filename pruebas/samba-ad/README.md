# Active Directory de pruebas (Samba AD DC)

Controlador de dominio **de pruebas** para el ingreso de funcionarios por LDAPS
(librería `ingreso_directorio`). Es Samba 4 (GPL-3.0) en Docker. Se comporta como un AD real:
LDAPS, grupos anidados, cuentas deshabilitadas, UPN y bloqueo de cuentas.

> Solo desarrollo y CI. Dominio `MAIPU.TEST`, claves conocidas y sin persistencia.

## Qué trae

| Cuenta | Caso que representa |
|---|---|
| `svc-reservas` | Cuenta de servicio con la que la app busca al funcionario |
| `fernanda.delvalle` | Miembro directo de `Reservas-Panel` |
| `anidado` | Miembro de `Reservas-Equipo`, que está dentro de `Reservas-Panel` |
| `fuera` | Cuenta válida sin acceso al panel |
| `deshabilitado` | Miembro, pero con la cuenta deshabilitada |
| `cambiar.clave` | Miembro que debe cambiar su clave en el próximo inicio |
| `jperez` | UPN distinto del nombre de cuenta (`juan.perez@maipu.test`) |
| `bloqueable` | Para comprobar que la app no bloquea la cuenta de Windows |
| `concurrente` | Ídem, con ingresos simultáneos |
| `admin.local` | Mismo nombre que una cuenta local de Django |

- Clave de los usuarios: `Clave-Prueba-2026!`.
- Clave de `svc-reservas`: `Servicio-Prueba-2026!`.
- Ambas se cambian con `SAMBA_USUARIOS_CLAVE` y `SAMBA_SERVICIO_CLAVE`.
- El dominio bloquea una cuenta tras **5** claves erróneas, como un AD típico.

Los certificados se generan con `certificados.sh`: una CA propia y el certificado de
`dc1.maipu.test`. Llevan las mismas extensiones que uno emitido por una CA de Windows. El que
Samba autogenera no sirve: le falta *Authority Key Identifier* y Python 3.13 lo rechaza.

## Levantarlo y correr las pruebas

```bash
docker build -t samba-ad-pruebas pruebas/samba-ad
docker network create directorio-pruebas
docker run -d --name samba-ad --hostname dc1 --privileged \
  --network directorio-pruebas --network-alias dc1.maipu.test samba-ad-pruebas
# Esperar a que quede "healthy" (~1 min la primera vez):
docker inspect -f '{{.State.Health.Status}}' samba-ad
docker cp samba-ad:/var/lib/samba/ca-pruebas.pem /tmp/ca-pruebas.pem
```

Las pruebas `tests/test_integracion_samba.py` se saltan solas si no
encuentran estas variables:

```bash
DIRECTORIO_PRUEBAS_SERVIDOR=ldaps://dc1.maipu.test
DIRECTORIO_PRUEBAS_CA=/tmp/ca-pruebas.pem
pytest
```

El nombre `dc1.maipu.test` tiene que resolver al contenedor, porque el certificado se valida por
nombre:
- **Contenedor en la red `directorio-pruebas`:** resuelve solo.
- **Desde el host:** publicar el puerto con `-p 127.0.0.1:636:636` y agregar
  `127.0.0.1 dc1.maipu.test` a `/etc/hosts`. Así lo hace la CI (`.github/workflows/ci.yml`, job
  `directorio`).

**En Windows con Docker dentro de WSL:** WSL apaga la distribución tras un rato sin actividad y se
lleva consigo a Docker y a los contenedores. Si las pruebas empiezan a fallar con
`invalid server address`, revisar con `docker ps -a` si el contenedor sigue arriba. Para evitarlo,
dejar una terminal de WSL abierta mientras se prueba.
