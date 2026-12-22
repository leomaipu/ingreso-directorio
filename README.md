# ingreso-directorio

Los funcionarios entran a las aplicaciones municipales con su **cuenta de red** (la de Windows),
validada contra el Active Directory por **LDAPS**. Una sola implementación, probada contra un AD real,
para reservas, jpltag y las aplicaciones que vengan.

- **El directorio decide quién entra:** credenciales válidas y pertenencia al grupo de acceso de esa
  aplicación. **Cada aplicación decide qué ve** cada persona, con sus propios perfiles.
- **Nunca bloquea la cuenta de Windows.** Un tope de claves erróneas por cuenta corta antes del umbral
  del AD, aunque los intentos vengan de varias IP, de varios workers o lleguen simultáneos. El tope
  vive en Valkey/Redis, y la app no arranca sin una caché compartida. El diagnóstico revisa que el
  tope quede bajo el umbral, también sumando las otras apps que comparten personas.
- **La clave del funcionario no se guarda ni se registra.** Solo viaja del formulario al bind LDAP,
  con TLS que valida el certificado y el nombre del servidor.
- **Apagado por defecto.** Instalarlo no cambia nada hasta `DIRECTORIO_HABILITADO=true`.

## Arquitectura

```text
                 ┌────────────── núcleo (sin Django ni LDAP) ──────────────┐
 Django          │  ingreso.py ──usa──► puertos (dominio.py, limitador.py)  │
 LoginView ──►   │   caso de uso        Directorio · Cuentas · Contador     │
 backend.py ────►│                          ▲          ▲          ▲         │
 (composición)   └──────────────────────────┼──────────┼──────────┼─────────┘
                                            │          │          │
                         adaptadores/ldap.py  django/cuentas.py  caché de Django
                         (ldap3, AD/Samba)    (auth.User)        (Valkey)
```

- **La «flecha»:** cada aplicación apunta a su directorio con variables `DIRECTORIO_*` (servidores, CA,
  su cuenta de servicio y su grupo). El código no cambia entre aplicaciones ni entre ambientes.
- **Bajo acoplamiento:** solo `adaptadores/ldap.py` importa `ldap3` y solo `django/` importa Django.
  Otro tipo de directorio es otro adaptador; ver
  [ADR-0001](docs/adr/0001-libreria-con-puertos-y-adaptadores.md), donde también está la evolución
  hacia un servidor de identidad central.

| Módulo | Responsabilidad |
|---|---|
| `dominio.py` | Valores, errores y puertos |
| `config.py` | `DIRECTORIO_*` → `ConfigDirectorio` validada |
| `limitador.py` | Tope de claves erróneas por cuenta (reserva atómica, ventana deslizante) |
| `ingreso.py` | Caso de uso del ingreso |
| `diagnostico.py` | Calibración del tope frente a las políticas del AD (dominio y PSO), también entre aplicaciones |
| `adaptadores/ldap.py` | Active Directory por LDAPS |
| `django/` | Backends, modelo de vínculo, admin (alta de funcionarios como cuentas del directorio), chequeo `W001`, comandos `probar_directorio` y `vincular_cuenta_directorio` |

## Usarla en una aplicación

[docs/integrar-en-django.md](docs/integrar-en-django.md): seis pasos, sin tocar vistas. Soporte ("no puedo entrar") y limitaciones: [docs/operacion.md](docs/operacion.md).

## Desarrollo

```bash
python -m venv .venv && . .venv/bin/activate
pip install --require-hashes -r requirements-dev.txt && pip install --no-deps -e .
ruff check . && ruff format --check .
pytest                                   # las pruebas contra el AD real se saltan sin AD
```

Contra un **AD real de pruebas** (Samba en Docker): ver [pruebas/samba-ad/README.md](pruebas/samba-ad/README.md).
La CI las corre siempre y falla si alguna prueba falla o se salta.

## Licencia

Apache-2.0 (`LICENSE`, `NOTICE`). © 2026 Municipalidad de Maipú – DITEC.

Versiones: ver `CONTRIBUTING.md` y `CHANGELOG.md`.

Solo dependencias libres: `ldap3` (LGPL-3.0), Django (BSD-3-Clause) y, en pruebas, pytest (MIT),
django-axes (MIT), sentry-sdk (MIT) y Samba (GPL-3.0, solo en el contenedor de pruebas).
