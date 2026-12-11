# Cómo contribuir

## Mensajes de commit

La versión se calcula sola a partir de los mensajes de commit, con
[Conventional Commits](https://www.conventionalcommits.org/es/v1.0.0/): `tipo: descripción`.

| Tipo | Efecto en la versión |
|---|---|
| `feat` | Sube MENOR (0.1.0 → 0.2.0) |
| `fix`, `perf`, `revert` | Sube PARCHE (0.1.0 → 0.1.1) |
| `docs`, `test`, `refactor`, `style`, `build`, `ci`, `chore` | No sube la versión |

Un cambio incompatible para las apps que usan la librería (variable renombrada, API distinta) lleva
`!` (`feat!: …`) y una línea `BREAKING CHANGE: qué deben cambiar las apps` en el cuerpo. La CI
revisa el formato en cada PR.

## Cómo sale una versión

1. Se mergea un PR a `main` con la CI en verde.
2. La acción **Versión** abre o actualiza el PR `chore: versión X.Y.Z` con el número nuevo
   (`pyproject.toml`, `__init__.py`, `version.txt`) y el `CHANGELOG.md`, ya escritos. No se editan a mano.
3. Al mergear ese PR se crean el tag `vX.Y.Z`, el release y su rueda
   (`ingreso_directorio-X.Y.Z-py3-none-any.whl` y su `.sha256`), construida en la CI.
4. Cada app sube de versión cambiando la URL en su `requirements.in` y regenerando
   `requirements.txt` con hashes (`pip-compile --generate-hashes`).
