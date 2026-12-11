# ADR-0001: el ingreso con cuenta de red es una librería con puertos y adaptadores

- **Estado:** aceptada, 11-dic-2026
- **Contexto de origen:** PR #37 de maireservas (`feature/login-ldaps`), que resolvió el ingreso por AD solo para reservas.

## Contexto

Reservas ya valida a los funcionarios contra el Active Directory municipal por LDAPS. Ahora se quiere lo
mismo en jpltag (servidor local *mercurio*) y en los sistemas que vengan, sin copiar el código en cada
uno.

Restricciones:

- Solo software libre y gratuito.
- Clean Architecture: alta cohesión y bajo acoplamiento.
- Pasar SonarQube.
- La contraseña de dominio de un funcionario es el secreto más sensible que toca cualquiera de estas
  aplicaciones.

Datos de Operaciones (correo del 11-dic-2026):

- Dos controladores, en el puerto 636.
- **Una cuenta de servicio y un grupo por aplicación.** La ofrecen también para Sigov.
- El dominio bloquea la cuenta al 5.º intento fallido en 15 minutos.

## Opciones

| | A. Librería (puertos y adaptadores) | B. Servidor de identidad central (Keycloak + OIDC) |
|---|---|---|
| Qué es | Un paquete Python que cada app instala y configura por variables de entorno | Un servicio aparte que federa el AD; las apps lo usan por OIDC |
| «La flecha» | Cada app apunta con `DIRECTORIO_*` a su directorio, con su cuenta de servicio y su grupo | Cada app apunta a la URL del emisor OIDC |
| Infraestructura nueva | Ninguna | Keycloak (Java), su base, TLS, respaldo, actualizaciones y firewall propio |
| Quién ve la clave de dominio | Cada app, en memoria, durante el bind | Solo Keycloak |
| Tope de intentos frente al AD | Uno por app: hay que repartir el umbral entre apps (ver Consecuencias) | Uno central |
| Inicio de sesión único (SSO) | No | Sí |
| Calza con lo que arma Operaciones | Sí: cuenta y grupo por app | Requiere renegociar: una cuenta para el IdP y grupos por app |
| Esfuerzo hoy | Bajo: extraer el código ya arbitrado del PR #37 | Alto: instalar, operar y asegurar un servicio crítico nuevo |

## Decisión

**A ahora.** B queda como evolución, y el diseño de A no la estorba.

- El caso de uso (`ingreso.py`) depende solo de puertos (`Directorio`, `Cuentas`, `Contador`). El
  adaptador LDAP es el único que conoce `ldap3`, y la integración Django es la única que conoce Django.
- La raíz de composición es `django/backend.py:construir_directorio`. Cambiar de tipo de directorio
  (otro adaptador) es cambiar esa sola función.
- **Límite honesto:** el puerto `Directorio` sirve para directorios que verifican usuario y clave
  (Active Directory, Samba AD, y con otro adaptador OpenLDAP o FreeIPA). Un IdP OIDC no es otro
  adaptador de este puerto: es otro flujo (redirección). Si se adopta B, se agrega a esta librería
  una integración OIDC para Django (por ejemplo con `mozilla-django-oidc`, MPL-2.0) y cada app cambia
  la variable que elige el ingreso. Los modelos de vínculo y los perfiles de cada app no cambian.
  reservas ya habla OIDC con ClaveÚnica.

Se reconsidera B cuando haya **tres o más** aplicaciones con personas en común, o cuando se pida SSO
o un segundo factor.

## Consecuencias

- **Tope repartido entre aplicaciones.** El AD suma los fallos de una persona en todas las apps. Si
  alguien está en los grupos de reservas y de jpltag, los topes de ambas se suman frente al umbral de 5.
  `DIRECTORIO_FALLOS_OTRAS_APLICACIONES` declara los topes de las otras, y `probar_directorio` no da
  el OK si la suma deja menos de 2 intentos bajo el umbral. Con el umbral 5 de Maipú: una app sola usa 3; dos apps que
  comparten personas suman a lo más 3 (por ejemplo, 2 y 1). Este es el costo principal de A, y el
  argumento más fuerte para B.
- Cada app necesita Valkey/Redis para el tope (la librería lo exige al arrancar).
- Cada app recibe la clave de dominio en claro, así que el tramo proxy → app debe ir cifrado. En
  reservas hoy no va cifrado: está pedido a Operaciones.
- Se publica una versión de la librería por cada cambio, y cada app la fija por hash.
- `ldap3` (LGPL-3.0) no publica versiones desde 2021. El riesgo queda acotado porque solo un módulo la
  usa. Si hubiera que cambiarla (por ejemplo, por `python-ldap`, licencia tipo PSF), se reescribe
  `adaptadores/ldap.py` y nada más.
