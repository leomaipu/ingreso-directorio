# Operación: soporte y limitaciones conocidas

Vale para cualquier aplicación que use la librería. Los mensajes salen en el logger
`ingreso_directorio`, que registra el motivo pero nunca la clave.

## Soporte: "no puedo entrar"

| Mensaje | Qué pasa |
|---|---|
| `la cuenta no existe, está deshabilitada o no está en el grupo de acceso` | No está en el grupo, o la cuenta está deshabilitada en el AD. |
| `Ingreso rechazado para X: incorrecta` | Clave errónea. |
| `... clave vencida` / `debe cambiar la clave` | La clave era correcta, pero el AD exige cambiarla. Se cambia en Windows. |
| `... cuenta bloqueada en el directorio` | El AD bloqueó la cuenta por intentos desde otro lado. |
| `X alcanzó el tope de claves erróneas` | Tope de la app. Termina solo al cumplirse la ventana. |
| `X es una cuenta local de la aplicación: no se consulta al directorio` | Existe un usuario local, sin vínculo, con ese nombre. Entra con su clave local, no con la de red. Pasa si se creó con una clave (antes de la v0.2.0, el alta del admin lo hacía siempre). Para pasarlo al AD: acción *Pasar al ingreso con cuenta de red* en `/admin/` → *Usuarios*, o `vincular_cuenta_directorio`. |
| `X es superusuario: no entra por el directorio` | Los superusuarios entran solo con su cuenta local. |
| `no es la que se vinculó (objectGUID distinto…)` | La cuenta del AD con ese nombre es otra: se borró la original y se reutilizó el nombre. Revisar en `/admin/` → *Vínculos con el directorio*; si corresponde, borrar el vínculo y el usuario antiguo. |
| `usuario desactivado en Django` | Credenciales válidas, pero el usuario está inactivo en `/admin/`. |
| `Ingreso por directorio no disponible: …` (ERROR, llega a GlitchTip) | Ningún controlador respondió, rechazó la cuenta de servicio, o la caché (Valkey) del tope no responde. El mensaje trae el detalle de red o TLS de cada controlador. |

En pantalla, todos los rechazos muestran el mismo error genérico del formulario: no revela si la
cuenta existe.

## Limitaciones conocidas

- **La sesión no se revoca al instante en el AD.** Si se saca a alguien del grupo o se deshabilita su
  cuenta en el AD, la sesión que ya tenía abierta dura hasta que vence (según la app). Para cortarla
  antes, desactivar el usuario o borrar su vínculo en `/admin/`: cualquiera de las dos corta la sesión
  en la petición siguiente. No usar "hacerlo superusuario" para esto, aunque también la corte.
- **Diferencia de tiempos de respuesta.** Un usuario que no existe se rechaza sin bind, así que
  responde algo más rápido que uno que existe con la clave errónea. Se acepta si la app solo
  es accesible desde la red municipal.
- **Ingresos correctos simultáneos de la misma cuenta.** Cada intento reserva un cupo mientras dura
  su bind. Si la misma persona envía más ingresos a la vez que el tope (por ejemplo, varias pestañas
  o un doble clic repetido), los que sobran se rechazan como "demasiados intentos" hasta que
  terminan los primeros. Es benigno: el siguiente intento entra.
- **Al habilitar el directorio, las sesiones abiertas se cierran una vez.** Las cuentas locales
  pasan a `CuentaLocalBackend` y Django invalida las sesiones creadas con el backend anterior.
  Conviene habilitarlo fuera del horario de atención.
- **Controladores que no contestan.** Cada login prueba los controladores en orden, con
  `DIRECTORIO_TIMEOUT_SEGUNDOS` de espera por cada uno. Con controladores que no responden, un
  login puede tardar hasta servidores × timeout × 2 (búsqueda + verificación) y ocupar un worker de
  gunicorn todo ese tiempo. Si eso pasa, conviene bajar el timeout (por ejemplo a 3 s) y poner
  primero el controlador más estable.
