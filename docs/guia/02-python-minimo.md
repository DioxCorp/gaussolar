# 2. Python mínimo para leer este código

[← Anterior: Qué hace](01-que-hace.md) · [Índice](README.md) · [Siguiente: Mapa de ficheros →](03-mapa-de-ficheros.md)

No hace falta saber Python para **leer** GausSolar. Hace falta reconocer una
docena de piezas. Todos los ejemplos están copiados (a veces recortados) del
propio código.

## 2.1 Comentarios y textos de ayuda

```python
# Esto es un comentario: Python lo ignora. Es una nota para personas.

def total_production_w(readings):
    """Sum one or more production sensors in W.

    If any sensor is invalid the total is unavailable (None).
    """
```

- Lo que va detrás de `#` es un comentario.
- El texto entre tres comillas `"""…"""` justo debajo de una función es su
  **docstring**: la explicación de qué hace. **Léelos siempre primero**: en
  GausSolar casi todas las funciones dicen en inglés qué hacen y por qué.

## 2.2 La sangría manda

En Python los bloques no se cierran con llaves `{ }`: se marcan con
**espacios al principio de la línea** (4 por nivel). Todo lo que está más a la
derecha "pertenece" a la línea de arriba que acaba en `:`.

```python
if production_w is None:          # si no hay lectura de producción…
    self._shortfall_since = None  # …esto se hace
    return []                     # …y esto también
self._unavailable_since = None    # esto ya está fuera del "if"
```

Un espacio de más o de menos rompe el programa. Por eso conviene editar con un
editor que lo muestre (VS Code, por ejemplo).

## 2.3 Variables y tipos de datos

```python
DEFAULT_START_MARGIN = 1.25                  # un número con decimales (float)
MAX_BASE_LOAD_W = 100_000                    # un número entero (int); el _ es solo para leerlo mejor
DOMAIN = "gaussolar"                         # un texto (str), entre comillas
has_battery_sensor = False                   # verdadero/falso (bool): True o False
production_w = None                          # None = "no hay valor"
```

- Los nombres en **MAYÚSCULAS** son constantes: valores fijos que no cambian
  mientras el programa funciona.
- **`None`** es muy importante en GausSolar: significa "no hay lectura" o "no
  configurado". **Nunca** se confunde con cero.

Colecciones:

```python
POWER_UNITS = ("W", "kW")                          # tupla: lista fija
watched = set()                                    # conjunto: sin repetidos ni orden
self.consumers = [...]                             # lista: ordenada, se puede cambiar
TEMPER_RANGES = {"30-60": (30.0, 60.0), ...}       # diccionario: clave → valor
low, high = TEMPER_RANGES["60-90"]                 # low = 60.0, high = 90.0
```

## 2.4 Funciones

Una función es una receta con nombre. Recibe datos (los **parámetros**, entre
paréntesis) y normalmente devuelve un resultado con `return`.

```python
def start_threshold_w(base_load_w, committed_w, nominal_power_w, start_margin):
    """P_base + sum(P_active) + margin x P_nom(new)."""
    return base_load_w + committed_w + start_margin * nominal_power_w
```

Esta es la fórmula de arranque del capítulo 1. Se **usa** (se "llama") así:

```python
start_threshold_w(900, 0, 1600, 1.25)   # devuelve 2900.0
```

En el código verás anotaciones de tipo, como `base_load_w: float` o
`-> float | None`. Son solo ayudas para leer: dicen "esto es un número" o "esto
devuelve un número o None". Python no las comprueba al ejecutar.

## 2.5 Decisiones: `if`, `elif`, `else`

```python
if battery_pct is None:
    return True                                   # sin lectura: se trata como batería baja
return battery_pct < self._config.battery_low_threshold_pct
```

Se lee tal cual: "si no hay lectura de batería, devuelve verdadero (batería
baja); si no, devuelve si está por debajo del umbral". `and`, `or` y `not`
significan "y", "o" y "no".

## 2.6 Repeticiones: `for`

```python
for consumer in self.consumers:      # para cada consumidor de la lista…
    watched.add(consumer.switch)     # …añade su relé a los vigilados
```

## 2.7 Clases y objetos (la parte "rara")

Una **clase** es un molde; un **objeto** es una cosa hecha con ese molde.
`Consumer` es el molde de "un consumidor"; cada radiador configurado es un
objeto `Consumer` distinto, con sus propios datos.

```python
class Consumer:
    """One configured consumer, as the manager needs it."""

    def __init__(self, subentry_id, title, data):
        self.id = subentry_id
        self.name = title
        self.switch = data[CONF_SWITCH]
        self.nominal_power_w = data[CONF_NOMINAL_POWER_W]

    @property
    def is_storage_heater(self):
        return self.kind == KIND_STORAGE_HEATER
```

- `__init__` es lo que se ejecuta al **crear** el objeto: guarda sus datos.
- `self` significa "este objeto en concreto". `self.name` es "el nombre de
  este consumidor".
- Las funciones dentro de una clase se llaman **métodos**. Se usan con un
  punto: `consumer.is_storage_heater`, `manager.set_mode(...)`.
- `@property` delante de un método permite usarlo sin paréntesis, como si
  fuera un dato.
- Por costumbre, un nombre que empieza por guion bajo (`_evaluate`,
  `self._on`) es **interno**: solo lo usa la propia clase.

Herencia: `class AutomaticSwitch(GausSolarEntity, SwitchEntity):` quiere decir
"un `AutomaticSwitch` es un `GausSolarEntity` y también un `SwitchEntity`
(el interruptor de Home Assistant), y hereda todo lo que esos saben hacer".

## 2.8 Dataclasses y Enum: datos con forma fija

```python
@dataclass(frozen=True)
class PowerReading:
    value: float | None
    unit: str = "W"
```

`@dataclass` es un atajo para clases que solo guardan datos. `frozen=True`
significa que no se pueden cambiar una vez creados (más seguro). El `= "W"` es
el valor por defecto.

```python
class Mode(Enum):
    AUTO = "auto"
    FORCED = "forced"
    OFF = "off"
```

Un **Enum** es una lista cerrada de opciones con nombre. En vez de escribir el
texto `"forced"` por todas partes (y equivocarse un día escribiendo
`"froced"`), se escribe `Mode.FORCED`.

## 2.9 Errores a propósito: `raise`

```python
if not math.isfinite(self.base_load_w) or self.base_load_w < 0:
    raise ValueError("base_load_w must be >= 0")
```

`raise` detiene lo que se estaba haciendo y avisa de un error. Se usa para
negarse a trabajar con datos imposibles. `try: … except …:` es lo contrario:
"intenta esto y, si falla, haz esto otro en vez de romperte":

```python
try:
    await self.hass.services.async_call("switch", service, {...}, blocking=True)
except Exception:
    _LOGGER.exception("%s: could not %s %s", consumer.name, service, consumer.switch)
```

(si un relé no responde, se apunta en el registro y se sigue con los demás).

## 2.10 `import`: usar código de otro fichero

```python
from .engine import Engine, Mode        # el punto = "de esta misma carpeta"
from homeassistant.core import HomeAssistant
```

Si ves `from homeassistant…`, ese fichero habla con Home Assistant. En
`engine.py` **no puede aparecer nunca** (hay una prueba automática que lo
comprueba).

## 2.11 `async` y `await`: esperar sin bloquear

Home Assistant hace muchas cosas a la vez. Cuando una tarea tiene que esperar
(a que un relé conteste, a leer un fichero), no puede bloquear a las demás.

```python
async def _call(self, consumer, service):
    await self.hass.services.async_call("switch", service, {...}, blocking=True)
```

- `async def` = "esta función puede tener esperas dentro".
- `await` = "espera aquí a que termine esto, y mientras tanto deja trabajar a
  los demás".
- `@callback` delante de una función significa lo contrario: "esta es rápida y
  no espera nunca".

Para leer el código basta con saber eso: `async`/`await` son esperas educadas.

## 2.12 Registro (`_LOGGER`)

```python
_LOGGER.info("%s: mode %s", consumer.name, mode.value)
```

Escribe una línea en el registro de Home Assistant (Ajustes → Sistema →
Registros). `%s` se sustituye por los valores que van detrás, en orden. Hay
niveles: `debug`, `info`, `warning`, `error`, `exception`.

## 2.13 Pruebas automáticas (`tests/`)

```python
def test_forced_temper_heats_below_the_top_without_sun():
    engine, commands = forced(40)            # radiador en Forzado + Templar, sonda a 40 °C, sin sol
    assert commands == [on("radiator_t")]    # la orden tiene que ser "enciéndelo"
    assert engine.committed_power_w == 1600  # y ocupa su hueco
```

(de `tests/test_engine_forced_temper.py`)

Una prueba es una función que empieza por `test_` y comprueba algo con
`assert` ("asegúrate de que…"). Si lo que va detrás de `assert` no es cierto,
la prueba falla. GausSolar tiene más de 200; se ejecutan todas con una sola
orden (`pytest`, ver el capítulo 7). Leer las pruebas es la mejor forma de
entender qué hace una regla: cada una es un pequeño ejemplo con nombre.
