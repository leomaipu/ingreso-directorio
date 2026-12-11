# Changelog

## [0.2.0](https://github.com/leomaipu/ingreso-directorio/compare/v0.1.0...v0.2.0) (2026-12-11)


### Agregado

* librería ingreso-directorio (AD por LDAPS) extraída del PR [#37](https://github.com/leomaipu/ingreso-directorio/issues/37) de maireservas ([d589fcf](https://github.com/leomaipu/ingreso-directorio/commit/d589fcf42a3d24ec6053ab69438d022171e7a379))


### Corregido

* hallazgos BAJA del árbitro, ronda 2 ([9452d4a](https://github.com/leomaipu/ingreso-directorio/commit/9452d4a8aad993264e2864ec7094a7dd43afe065))
* hallazgos del árbitro, ronda 1 ([aa45b98](https://github.com/leomaipu/ingreso-directorio/commit/aa45b98b31dcc5010869406b3089f0ff289b99b0))

## 0.1.0 (2026-12-11)

### Agregado

* Ingreso de funcionarios con su cuenta de red (Active Directory por LDAPS), extraído del login de
  maireservas (PR #37) como librería común: núcleo con puertos y adaptadores, adaptador LDAP,
  integración Django (backends, vínculo por objectGUID, comandos `probar_directorio` y
  `vincular_cuenta_directorio`) y tope de intentos por cuenta en Valkey/Redis.
