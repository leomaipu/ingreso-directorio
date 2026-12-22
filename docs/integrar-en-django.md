# Integrar el ingreso con cuenta de red en una aplicación Django

Para Django 6.1 y Python 3.13. Son seis pasos y ninguno toca las vistas: se usa el `LoginView` que la
app ya tiene.

## 0. Pedir a Operaciones (una vez por aplicación)

| Qué | Para qué |
|---|---|
| Cuenta de servicio de solo lectura **propia de la app** | `DIRECTORIO_USUARIO_SERVICIO`. Que entreguen la clave por un canal seguro, no por correo |
| Grupo de acceso **propio de la app**, e indicar si tiene grupos anidados | `DIRECTORIO_GRUPO_DN`, `DIRECTORIO_GRUPOS_ANIDADOS` |
| TCP 636 desde los servidores de la app hacia ambos controladores | Conexión LDAPS |
| Que los servidores resuelvan `maipudc.maipu.cl` y `maipudc2.maipu.cl` | El certificado se valida por nombre |
| Umbral y ventana de bloqueo, y las PSO que apliquen al grupo | Calibrar el tope (paso 4) |
| ¿Hay personas del grupo que usen otra app con este mismo ingreso? | `DIRECTORIO_FALLOS_OTRAS_APLICACIONES` |

**Requisito de la app:** una caché **Valkey o Redis** (`django.core.cache.backends.redis.RedisCache`),
compartida por todos los procesos y nodos. El tope de intentos vive ahí. Si el directorio está
habilitado y la caché es LocMem, Dummy, de archivos o de base de datos, la app **no arranca**. Con
esas cachés, varios workers de gunicorn dejarían pasar más claves erróneas que el umbral del AD.

## 1. Dependencia

En `requirements.in`, fijando la versión publicada (rueda + hash):

```text
ingreso-directorio @ https://github.com/leomaipu/ingreso-directorio/releases/download/v0.1.0/ingreso_directorio-0.1.0-py3-none-any.whl
```

Después: `pip-compile --generate-hashes --strip-extras` y `pip-audit -r requirements.txt`. Trae
`ldap3` (LGPL-3.0, Python puro): la imagen no necesita compilar nada.

## 2. settings.py

```python
from ingreso_directorio import CAMPOS_SENSIBLES
from ingreso_directorio.django.ajustes import ajustes_desde_entorno, backends_de_autenticacion

INSTALLED_APPS = [..., "axes", "ingreso_directorio.django", ...]

# Después de cargar el .env (environ.Env.read_env). Valores tipados de DIRECTORIO_*.
INGRESO_DIRECTORIO = ajustes_desde_entorno()

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",  # o AxesBackend: SIEMPRE primero
    *backends_de_autenticacion(INGRESO_DIRECTORIO),
]
# "Fernanda", "fernanda" y "MAIPU\fernanda" comparten el cupo de axes.
AXES_USERNAME_CALLABLE = "ingreso_directorio.django.axes.usuario_para_axes"

LOGGING["loggers"]["ingreso_directorio"] = {"handlers": ["console"], "level": "INFO", "propagate": False}
```

Con el directorio apagado (`DIRECTORIO_HABILITADO=false`, el valor por defecto), los backends quedan
igual que antes (`ModelBackend`): instalar la librería no cambia el login ni cierra sesiones.

**GlitchTip/Sentry:** si la app envía variables locales (`include_local_variables=True`), agregar
`CAMPOS_SENSIBLES` al `EventScrubber`:

```python
EventScrubber(denylist=[*DEFAULT_DENYLIST, *CAMPOS_SENSIBLES], recursive=True)
```

Si las tiene apagadas, como jpltag, no hace falta.

## 3. Migrar

`python manage.py migrate` crea `ingreso_directorio_vinculodirectorio`, que vincula un usuario de
Django con una cuenta del AD por su `objectGUID`. Mientras el directorio esté apagado, la tabla queda
vacía.

## 4. Variables de entorno (en el `.env` del servidor, permisos 600, nunca en git)

| Variable | Valor de referencia (Maipú) | Nota |
|---|---|---|
| `DIRECTORIO_HABILITADO` | `true` | Apagado por defecto |
| `DIRECTORIO_SERVIDORES` | `ldaps://maipudc.maipu.cl,ldaps://maipudc2.maipu.cl` | Solo `ldaps://`, en orden de preferencia |
| `DIRECTORIO_CA_ARCHIVO` | `/ruta/maipu-ca-bundle.pem` | Las dos CA del dominio |
| `DIRECTORIO_USUARIO_SERVICIO` | `svc_ldap_<app>@maipu.cl` | UPN o DN |
| `DIRECTORIO_CLAVE_SERVICIO` | (secreto) | |
| `DIRECTORIO_BASE_BUSQUEDA` | `DC=maipu,DC=cl` | |
| `DIRECTORIO_GRUPO_DN` | `CN=<grupo>,OU=…,DC=maipu,DC=cl` | |
| `DIRECTORIO_GRUPOS_ANIDADOS` | `false` si el grupo no tiene grupos dentro | `true` es más lento |
| `DIRECTORIO_MAX_FALLOS_POR_CUENTA` | `3` (una app sola) | Siempre bajo el umbral del AD |
| `DIRECTORIO_VENTANA_FALLOS_MINUTOS` | `35` | Al menos la ventana del AD (15) + 1 |
| `DIRECTORIO_FALLOS_OTRAS_APLICACIONES` | `0` | Suma de los topes de otras apps con personas en común |
| `DIRECTORIO_PSO_REVISADAS` | `true` cuando Operaciones confirme las PSO del grupo | Sin esto el diagnóstico no da el OK |
| `DIRECTORIO_CUENTAS_LOCALES` | `true` | Cuentas propias de Django (el admin de emergencia) |
| `DIRECTORIO_CACHE` | `default` | Alias en `CACHES` de la caché Valkey/Redis del tope |
| `DIRECTORIO_TIMEOUT_SEGUNDOS` | `5` | |
| `DIRECTORIO_ATRIBUTO_CUENTA` / `DIRECTORIO_ATRIBUTO_UPN` | `sAMAccountName` / `userPrincipalName` | |

Si el directorio está habilitado y algo falta o está mal, la app **no arranca** y el mensaje lista
todos los problemas. Una variable vacía cuenta como no definida y toma su valor por defecto.

**Regla del tope:** la suma de `DIRECTORIO_MAX_FALLOS_POR_CUENTA` y
`DIRECTORIO_FALLOS_OTRAS_APLICACIONES` debe dejar **al menos 2 intentos** bajo el umbral del AD, para
los errores del funcionario en su PC. Con el umbral 5 de Maipú, la suma es a lo más 3: una app sola
usa 3; dos apps con personas en común, 2 y 1.

En `settings.INGRESO_DIRECTORIO`, la clave de servicio queda como `PASSWORD_SERVICIO`. Con ese nombre,
Django la oculta en los informes de error.

## 5. Diagnóstico antes de abrir

```bash
python manage.py probar_directorio                  # conexión, cuenta de servicio, calibración del tope
python manage.py probar_directorio nombre.apellido  # además: ¿esa cuenta está en el grupo?
```

Termina con error si el tope puede bloquear cuentas de Windows. Avisa también de variables
`DIRECTORIO_*` desconocidas, que probablemente están mal escritas. Úsalo como verificación en el
script de despliegue.

## 6. Perfiles y cuentas existentes

- El directorio decide **quién entra**. La app sigue decidiendo **qué ve** cada persona: perfil, rol,
  juzgado o categoría. Quien entra por primera vez queda creado **sin perfil**, y la app lo trata como
  hoy trata a un usuario sin perfil.
- **Dar de alta a un funcionario antes de su primer ingreso** (para asignarle el perfil de una vez):
  `/admin/` → *Usuarios* → *Agregar usuario*. Con el directorio habilitado, el formulario pide solo la
  **cuenta de red** (`nombre.apellido`, `MAIPU\nombre.apellido` o su correo, si el AD lo conoce) y
  nunca una clave. El usuario queda vinculado al directorio y sin clave local. El admin consulta al AD
  con la cuenta de servicio (no suma intentos al bloqueo): si no lo encuentra en el grupo de acceso, lo
  crea igual y avisa que no podrá entrar hasta que Operaciones lo agregue.
  - La librería reemplaza sola el `UserAdmin` de serie de Django. Si la app tiene su propio
    `UserAdmin`, debe agregar `CuentasDelDirectorioAdminMixin` antes de `UserAdmin` en su clase; si no,
    `manage.py check` avisa con `ingreso_directorio.W001`.
  - Las cuentas locales (superusuarios de emergencia) se crean con `manage.py createsuperuser`.
  - El mensaje de éxito muestra el nombre y el correo que devolvió el AD: revisar que sea la persona
    correcta (un error de tipeo puede dar con otra cuenta del grupo).
  - Límites: el reemplazo automático y el chequeo `W001` miran solo el sitio de admin por defecto
    (`admin.site`, o el de `default_site`); un segundo `AdminSite` con usuarios debe usar el mixin. Una
    cuenta del AD con espacios en el nombre no se puede dar de alta en el admin (el validador de nombres
    de Django los rechaza): se crea sola en su primer ingreso.
- Para que un usuario local existente pase a entrar con su cuenta de red, sin perder su perfil: la
  acción *Pasar al ingreso con cuenta de red* de la lista de usuarios (exige permiso para modificar
  usuarios), o
  `python manage.py vincular_cuenta_directorio <usuario>`. El nombre debe coincidir con el del AD.
- Un superusuario nunca entra por el directorio. Si alguien es vinculado y después lo hacen
  superusuario, o le borran el vínculo, su sesión abierta deja de valer en la petición siguiente.
- Una cuenta local con el mismo nombre que una del AD sigue siendo local: el directorio no la toma.
