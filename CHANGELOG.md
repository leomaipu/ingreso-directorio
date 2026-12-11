# Changelog

## 0.1.0 (2026-12-11)

### Agregado

* Ingreso de funcionarios con su cuenta de red (Active Directory por LDAPS), extraído del login de
  maireservas (PR #37) como librería común: núcleo con puertos y adaptadores, adaptador LDAP,
  integración Django (backends, vínculo por objectGUID, comandos `probar_directorio` y
  `vincular_cuenta_directorio`) y tope de intentos por cuenta en Valkey/Redis.
