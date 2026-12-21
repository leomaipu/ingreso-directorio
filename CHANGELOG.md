# Changelog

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
