# 4. Cómo habla con Home Assistant

[← Anterior: Mapa de ficheros](03-mapa-de-ficheros.md) · [Índice](README.md) · [Siguiente: El motor →](05-el-motor.md)

Este capítulo explica el "pegamento": cómo GausSolar se instala dentro de Home
Assistant, cómo **lee** los sensores, cómo **enciende y apaga** los relés y
cómo **recuerda** las cosas al reiniciar. El código está casi todo en
`__init__.py` y `manager.py`.

## 4.1 Cuatro conceptos de Home Assistant que hay que conocer

| Concepto | Qué es | En GausSolar |
|---|---|---|
| **Entidad** | Cualquier cosa con un estado: `sensor.produccion_fv`, `switch.radiador_salon`. Su estado es siempre un **texto** (`"1520"`, `"on"`, `"unavailable"`) más unos atributos (unidad, etc.). | GausSolar lee entidades de otros (Shelly, inversor) y crea las suyas (termostatos, estados…). |
| **Servicio** (acción) | Una orden: `switch.turn_on` con `entity_id: switch.radiador_salon`. Es lo mismo que pulsar en la interfaz o lo que hace una automatización. | Es la **única** forma en que GausSolar mueve un relé. |
| **Evento** | Un aviso de que algo ha pasado. El más común: "ha cambiado el estado de tal entidad". | GausSolar se suscribe a los cambios de los sensores y relés que le interesan. |
| **Entrada de configuración** (*config entry*) | Lo que se crea al "Añadir integración". Guarda los datos del formulario. Puede tener **subentradas** (*subentries*). | Una entrada GausSolar (producción, batería, consumo base) y **una subentrada por consumidor** (relé, medidor, potencia, sondas). |

## 4.2 El arranque, paso a paso

Cuando Home Assistant arranca (o cuando se recarga GausSolar al añadir o editar
un consumidor), ejecuta `async_setup_entry` en `__init__.py`:

```python
async def async_setup_entry(hass, entry):
    manager = GausSolarManager(hass, entry)       # 1. crea el gestor
    entry.runtime_data = manager                  #    y lo deja guardado en la entrada
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)  # 2. crea las entidades
    _place_in_rooms(hass, manager)                # 3. pone cada consumidor en su habitación
    await manager.async_start()                   # 4. arranca el gestor
    await async_register_panel(hass)              # 5. añade el panel a la barra lateral
    await async_sync(hass, manager)               # 6. añade los consumidores al panel de Energía
    entry.async_on_unload(entry.add_update_listener(_async_reload))  # 7. si cambia algo, recargar
    return True
```

1. **El gestor** (`GausSolarManager.__init__`) lee la configuración: los
   sensores de producción, el de batería y la lista de consumidores (una
   `Consumer` por subentrada). Crea **el motor** con esos datos.
2. **Las entidades**: Home Assistant llama a `async_setup_entry` de cada
   plataforma (`switch.py`, `climate.py`, `select.py`, `sensor.py`,
   `binary_sensor.py`), y cada una crea sus entidades.
4. **`manager.async_start()`**:
   - `_restore()`: carga lo que guardó la última vez (ver 4.6).
   - Si está en **Automático**: `_take_relays()` pone cada relé como el motor
     quiere (apaga los que no deberían estar encendidos, enciende los Forzados).
     Si está **Parado**, no toca nada.
   - `_start_watching()`: se suscribe a los cambios (ver 4.4) y hace la primera
     evaluación.

Al quitar o recargar la integración se hace lo contrario
(`async_unload_entry`): se cancelan las suscripciones y se **guarda** el
estado.

## 4.3 Cómo lee un sensor

Todo pasa por dos funciones pequeñas de `manager.py`:

```python
def _float_state(hass, entity_id):
    """Numeric state, or None if missing, unavailable or not a number."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)     # pide a Home Assistant el estado actual
    if state is None:
        return None                        # la entidad no existe
    try:
        return float(state.state)          # "1520.5" → 1520.5
    except ValueError:
        return None                        # "unavailable", "unknown"… → None

def _power_reading(hass, entity_id):
    state = hass.states.get(entity_id)
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT, "W") if state else "W"
    return PowerReading(_float_state(hass, entity_id), unit)
```

Fíjate en la clave de todo el diseño: **si la lectura no es un número, el
resultado es `None`, nunca 0**. Luego el motor convierte kW a W (`to_watts`) y
decide qué hacer con un `None` (por ejemplo, "Sin lectura").

`hass.states.get(...)` **no pregunta al aparato**: lee la última foto que tiene
Home Assistant en memoria. Es instantáneo y no carga la red.

## 4.4 Cuándo decide: eventos y temporizadores (nunca "preguntar cada segundo")

GausSolar no está preguntando sin parar. Se despierta solo en tres casos
(todo en `manager.py`):

1. **Cuando cambia algo que le importa.** En `_start_watching` hace una lista
   con los sensores de producción, la batería y, de cada consumidor, su relé,
   su medidor y sus sondas, y se suscribe:

   ```python
   async_track_state_change_event(self.hass, sorted(watched), self._on_change)
   ```

   Desde ese momento, cada vez que cambia una de esas entidades, Home Assistant
   llama a `_on_change`, que llama a `_evaluate`.

2. **Un latido cada minuto** (`HEARTBEAT`): `_on_heartbeat` evalúa también, y
   escribe una fila en el registro CSV. Sirve de red de seguridad.

3. **Una cita exacta.** Después de cada evaluación, el motor dice cuándo es el
   próximo momento interesante (`engine.next_check_at()`, por ejemplo "dentro
   de 10 minutos se cumple la espera de arranque", o "a las 06:00 el reinicio").
   `_schedule` pone un temporizador para ese momento exacto.

## 4.5 Una evaluación: de los sensores a los relés

`_evaluate` es el corazón del gestor. En resumen:

```python
def _evaluate(self):
    now = dt_util.now()
    # 1. Leer la producción (suma de los sensores)
    self.production_w = total_production_w([...lecturas de producción...])
    # 2. Leer cada consumidor: potencia y sonda interna
    readings = {c.id: LoadReading(power_w=..., internal_temp_c=...) for c in consumidores}
    # 3. Leer la batería
    battery = _float_state(self.hass, self.battery_sensor)
    # 4. Preguntar al motor
    commands = self.engine.evaluate(hora_local, self.production_w, readings, battery)
    # 5. Obedecer (solo en Automático)
    if self.automatic:
        for command in commands:
            self._send(command, now)          # enciende / apaga
        self._enforce(now, ...)               # corrige relés que no están como deberían
    else:
        ...apunta en el registro "habría encendido X"...
    # 6. Programar la próxima cita, guardar si hace falta, refrescar entidades y panel
    self._schedule()
    self._after_change()
```

### Encender o apagar un relé

`_send` apunta la orden en el registro y llama a `_call`:

```python
async def _call(self, consumer, service):
    self._ordered[consumer.id] = (state, dt_util.now())   # "esta orden la he dado yo"
    await self.hass.services.async_call(
        "switch", service, {ATTR_ENTITY_ID: consumer.switch}, blocking=True
    )
```

Es exactamente lo mismo que ejecutar la acción `switch.turn_on` desde
Herramientas para desarrolladores. Si el relé falla, se apunta el error y se
sigue con los demás.

### Comprobar que se ha cumplido (`_enforce`)

Después de cada evaluación, `_enforce` mira **todos** los relés: si alguno no
está como el motor decidió (por ejemplo, un Shelly que se reinició y volvió
encendido), lo corrige y avisa en el registro con un `warning`. Como mucho una
corrección por relé y minuto (`ENFORCE_INTERVAL`), para no machacar un aparato
que no responde.

### Cuando alguien toca un relé a mano

`_note_outside_switching` mira cada cambio de un relé. Si GausSolar **no** dio
esa orden en el último minuto (`OWN_ORDER_WINDOW`), es que lo ha tocado otra
persona o automatización. Lo apunta en el registro (`outside_on` /
`outside_off`) y, en Automático, lo interpreta como el deseo del usuario:
encendido a mano → **Forzado**; apagado a mano → vuelve a **Automático**.

## 4.6 Cómo recuerda las cosas al reiniciar

Home Assistant ofrece un pequeño almacén (`Store`) que guarda un fichero JSON
en `<config>/.storage/gaussolar.<id_de_la_entrada>`. GausSolar guarda ahí
(`_save`) y lo lee al arrancar (`_restore`):

| Clave | Qué guarda |
|---|---|
| `automatic` | Si estaba en Automático o Parado. |
| `order` | El orden de prioridades del panel. |
| `discharged` y `discharged_until` | Quién estaba en Descarga y hasta qué reinicio de ciclo vale. |
| `modes` | Forzado / Apagado de cada consumidor (se descartan si ya pasaron las 06:00, salvo Forzado + Templar). |
| `purposes` | Carga o el rango de Templar de cada acumulador. |
| `targets` | La consigna (informativa) del termostato de cada habitación. |
| `running` y `saved_at` | Quién estaba encendido, para no apagarlo al **recargar** la configuración (al añadir o editar un consumidor). Tras un **reinicio** de Home Assistant todos empiezan de nuevo desde En espera. |

Se guarda cada vez que cambia algo de eso, y siempre al parar.

Lo que **no** guarda GausSolar, porque ya lo guarda Home Assistant: la
configuración (sensores, consumidores), que va en
`.storage/core.config_entries`, y el historial de estados, que va en la base de
datos del *recorder* (de ahí sale la gráfica del panel).

## 4.7 Cómo se enteran las entidades de que algo ha cambiado

Las entidades de GausSolar no preguntan nada (`_attr_should_poll = False`). Al
crearse, se apuntan en el gestor (`entity.py`):

```python
async def async_added_to_hass(self):
    self.async_on_remove(self.manager.add_listener(self.async_write_ha_state))
```

Después de cada evaluación, el gestor llama a todos los apuntados
(`_notify`), y cada entidad vuelve a escribir su estado en Home Assistant,
leyéndolo del gestor. Por ejemplo, el sensor de estado de un consumidor
devuelve `manager.state_of(consumer.id)`, que a su vez pregunta al motor.

Y al revés: cuando cambias el termostato a "Calor", `climate.py` llama a
`manager.set_mode(consumer.id, Mode.FORCED)`, que se lo dice al motor y evalúa.

## 4.8 Cómo habla con el panel

El panel (`frontend/gaussolar-panel.js`) es una página que corre en tu
navegador. Habla con Home Assistant por la misma conexión que usa la interfaz
normal (el **websocket**), con comandos propios que registra `panel.py`:

| Comando | Para qué |
|---|---|
| `gaussolar/subscribe` | Recibir una "foto" completa ahora y otra cada vez que cambie algo. |
| `gaussolar/reorder` | Guardar el nuevo orden de prioridades. |
| `gaussolar/set_purpose` | Carga o Templar (con su rango) de un acumulador. |
| `gaussolar/set_automatic` | Botón Parar / Encender automatismo. |
| `gaussolar/log/days`, `gaussolar/log/day` | Lista de días del registro CSV y descarga de uno. |
| `gaussolar/history` | Datos para la gráfica de historial. |

Todos exigen ser **administrador**. Cada comando del panel llama a un método
del gestor (`manager.reorder(...)`, `manager.set_purpose(...)`…), igual que
hacen las entidades.

## 4.9 Las horas

El motor **nunca mira el reloj**: el gestor le pasa la hora en cada llamada
(`dt_util.now()`, convertida a hora local "sin zona" con `_naive_local`). Así
el reinicio de las 06:00 es a las 06:00 de tu reloj, también en el cambio de
hora, y las pruebas pueden "viajar en el tiempo" sin esperar de verdad.
