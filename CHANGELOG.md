# Changelog

## [0.2.1](https://github.com/leomaipu/ingreso-directorio/compare/v0.2.0...v0.2.1) (2026-12-31)


### Corregido

* **deps:** exigir Django 6.1.4 por CVE-2026-132092 ([#5](https://github.com/leomaipu/ingreso-directorio/issues/5)) ([36dcb2a](https://github.com/leomaipu/ingreso-directorio/commit/36dcb2a7d1e7a8e5371cce5feb7b99cf983f8b39))

## [0.2.0](https://github.com/leomaipu/ingreso-directorio/compare/v0.1.1...v0.2.0) (2026-12-22)


### Agregado

* **admin:** el alta de usuarios crea cuentas del directorio ([63699b2](https://github.com/leomaipu/ingreso-directorio/commit/63699b238001d8860a1335ea86ea0f1c69167cd7))
* **admin:** el alta de usuarios crea cuentas del directorio ([496a4a7](https://github.com/leomaipu/ingreso-directorio/commit/496a4a75e55093d1784b6669b0c7425f64ab373e))


### Corregido

* **admin:** observaciones del árbitro, ronda 1 ([c333575](https://github.com/leomaipu/ingreso-directorio/commit/c3335758f5524067ed5ef40cb6af70cadb54b2e4))
* **admin:** observaciones del árbitro, ronda 2 ([55692c8](https://github.com/leomaipu/ingreso-directorio/commit/55692c8988a396a6d072f35a5007cad1d63e8bb2))

## [0.1.1](https://github.com/leomaipu/ingreso-directorio/compare/v0.1.0...v0.1.1) (2026-12-21)


### Corregido

* **ldap:** el tiempo de espera decimal impedía todo ingreso por el directorio ([f991aa7](https://github.com/leomaipu/ingreso-directorio/commit/f991aa7d56befa8f61eb77a393e0250a3d36c527))
* **ldap:** el tiempo de espera decimal impedía todo ingreso por el directorio ([4cac54f](https://github.com/leomaipu/ingreso-directorio/commit/4cac54f5de6a76c01e8571da383118e6dd96e0eb))

## 0.1.0 (2026-12-11)

### Agregado

* Ingreso de funcionarios con su cuenta de red (Active Directory por LDAPS), extraído del login de
  maireservas (PR #37) como librería común: núcleo con puertos y adaptadores, adaptador LDAP,
  integración Django (backends, vínculo por objectGUID, comandos `probar_directorio` y
  `vincular_cuenta_directorio`) y tope de intentos por cuenta en Valkey/Redis.
