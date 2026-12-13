# 7. Cómo hacer un cambio sin romper nada

[← Anterior: Un minuto en la vida de GausSolar](06-recorrido-de-una-decision.md) · [Índice](README.md) · [Siguiente: Glosario →](08-glosario.md)

## 7.1 Las reglas de oro

1. **Primero se decide, luego se programa.** Si cambia una regla (una cifra, un
   comportamiento), se apunta antes en [`docs/DECISIONES.md`](../DECISIONES.md).
   Ese documento y el código tienen que decir lo mismo.
2. **El motor no importa nada de Home Assistant.** Las reglas van en
   `engine.py`; el resto solo traduce.
3. **Una lectura que falla nunca es cero ni frío.** Siempre `None`, y el motor
   decide qué hacer (normalmente: apagar y pasar el turno).
4. **Los textos que ve el usuario, en los dos idiomas**: `translations/es.json`
   y `translations/en.json`.
5. **Nunca subir secretos**: contraseñas, tokens, IPs de casa, copias de
   Node-RED. El repositorio es público.
6. **Nunca directamente a `main`.** Todo cambio va en una rama y un *pull
   request* (PR) que revisa otra persona.
7. **Pasar las pruebas antes de cada PR.**

## 7.2 Preparar el ordenador (una sola vez)

Hace falta Linux (o macOS, o Windows con WSL), **git** y **Python 3.14** o la
versión que pida la versión de Home Assistant que se usa en las pruebas.

```bash
git clone https://github.com/DioxCorp/gaussolar.git
cd gaussolar
python3 -m venv .venv                      # una "caja" de Python solo para este proyecto
.venv/bin/pip install -r requirements_dev.txt
```

La segunda orden crea la carpeta `.venv` con un Python aislado; la tercera
instala ahí `pytest` y el kit de pruebas de Home Assistant
(`pytest-homeassistant-custom-component`, que trae un Home Assistant entero
para pruebas). Tarda unos minutos.

## 7.3 Pasar las pruebas

```bash
.venv/bin/python -m pytest -q
```

Al final tiene que decir algo como `227 passed`. Si dice `failed`, encima
aparece qué prueba ha fallado y por qué (busca las líneas que empiezan por
`E `).

Pruebas de una sola parte (más rápido):

```bash
.venv/bin/python -m pytest -q tests/test_engine_start.py         # un fichero
.venv/bin/python -m pytest -q tests/test_engine_*.py             # solo el motor
.venv/bin/python -m pytest -q -k templar                         # las que lleven "templar" en el nombre
```

## 7.4 Probar a mano en un Home Assistant de pruebas

Con Docker instalado, desde la carpeta del proyecto:

```bash
docker compose up -d
```

Arranca un Home Assistant **aislado** en `http://<este-ordenador>:8123`, con la
carpeta `custom_components/gaussolar` de tu copia ya montada dentro: lo que
cambies en el código lo verás al reiniciar ese Home Assistant
(`docker compose restart`). Trae placas, batería, termo y radiadores
**simulados**, con deslizadores para mover la producción y botones para
simular fallos. Todo está explicado en [`dev/README.md`](../../dev/README.md).

Nunca conectes ese Home Assistant de pruebas a aparatos reales.

## 7.5 Mirar qué está haciendo (registros)

- **Registro de Home Assistant**: Ajustes → Sistema → Registros, y buscar
  `gaussolar`. Cada orden a un relé aparece como una línea `info`, y cada
  corrección como `warning`.
- Para ver aún más detalle, en `configuration.yaml`:

  ```yaml
  logger:
    default: warning
    logs:
      custom_components.gaussolar: debug
  ```

- **Registro de datos CSV**: desde el panel de GausSolar, "Registro de datos".
  Una fila por minuto y consumidor, y una por cada orden (`turn_on`,
  `would_turn_on` si estaba Parado, `outside_on` si lo tocó otra persona).
  Se abre directamente con Excel.

## 7.6 Ejemplo práctico: cambiar la espera de arranque de 10 a 15 minutos

1. **Decidirlo y apuntarlo**: en `docs/DECISIONES.md`, la fila de la regla de
   arranque pasa de 10 a 15 minutos.
2. **Crear una rama**:

   ```bash
   git checkout main && git pull
   git checkout -b espera-15-minutos
   ```

3. **Cambiar la cifra** en `custom_components/gaussolar/engine.py`:

   ```python
   DEFAULT_START_DELAY = timedelta(minutes=15)
   ```

4. **Pasar las pruebas**. Fallarán las que comprobaban los 10 minutos: es lo
   esperado, porque comprueban la regla antigua. Hay que leerlas y
   actualizarlas para que comprueben la nueva (buscar `minutes(10)` o
   `start_delay` en `tests/`). Hasta que pasen todas.
5. **Probarlo a mano** en el Home Assistant de pruebas si hace falta.
6. **Guardar y subir**:

   ```bash
   git add -A
   git commit -m "Start delay: 15 minutes instead of 10"
   git push -u origin espera-15-minutos
   ```

7. **Abrir el PR** en GitHub (aparece un botón amarillo "Compare & pull
   request"), explicar qué cambia y por qué, y pedir revisión.

## 7.7 Publicar una versión nueva

Cuando los cambios ya están en `main`:

1. Una rama y un PR que **solo** cambia el número de versión en
   `custom_components/gaussolar/manifest.json` (`"version": "0.1.0b8"`, por
   ejemplo) y la línea de estado del `README.md`.
2. Cuando se aprueba y se une, en GitHub → Releases → *Draft a new release*:
   etiqueta `v0.1.0b8` (con la `v`), título `0.1.0b8` y una lista corta de
   novedades.
3. En el Home Assistant de casa, el Marketplace/HACS ofrece la actualización.
   Se instala y se **reinicia Home Assistant**.

## 7.8 Dónde tocar según lo que quieras cambiar

| Quiero cambiar… | Fichero |
|---|---|
| Una cifra o regla de decisión | `engine.py` (+ `DECISIONES.md` + pruebas `test_engine_*.py`) |
| Qué sensores lee o cómo los lee | `manager.py` (`_evaluate`, `_float_state`, `_power_reading`) |
| Un paso o campo del formulario de alta | `config_flow.py` + `translations/*.json` |
| Un texto que ve el usuario | `translations/es.json` y `en.json` (y en el panel, el bloque de textos al principio de `frontend/gaussolar-panel.js`) |
| El aspecto o los botones del panel | `frontend/gaussolar-panel.js` (+ el comando en `panel.py` si necesita datos nuevos) |
| Una entidad nueva | el fichero de su tipo (`sensor.py`, `climate.py`…) + `translations` |
| El panel de Energía | `energy.py` |
| El CSV | `datalog.py` |
| Rangos de Templar o valores por defecto | `const.py` |

## 7.9 Si algo va mal en casa

- **Botón rojo "Parar automatismo"** en el panel (o el interruptor
  **Automático** del dispositivo GausSolar): apaga todos los relés una vez y GausSolar deja
  de tocar nada. Los relés vuelven a manejarse a mano con normalidad.
- Volver a una versión anterior: en el Marketplace/HACS, en GausSolar,
  "Volver a descargar" y elegir la versión anterior; después reiniciar.
