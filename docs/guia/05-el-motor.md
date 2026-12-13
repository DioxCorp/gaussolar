# 5. El motor de decisiones (`engine.py`)

[← Anterior: Cómo habla con Home Assistant](04-como-habla-con-home-assistant.md) · [Índice](README.md) · [Siguiente: Un minuto en la vida de GausSolar →](06-recorrido-de-una-decision.md)

El motor es una calculadora con memoria. Se le da una foto de la situación y
devuelve una lista de órdenes. No sabe qué es un Shelly ni Home Assistant: un
consumidor es solo un nombre (`load_id`), una potencia y unos números.

## 5.1 Cómo está organizado el fichero

El fichero tiene cuatro partes, separadas por líneas de guiones:

1. **Constantes** (arriba del todo): todas las cifras de las reglas.

   ```python
   DEFAULT_START_MARGIN = 1.25                     # margen de arranque
   DEFAULT_START_DELAY = timedelta(minutes=10)     # espera de arranque
   DEFAULT_START_DIP_TOLERANCE = timedelta(minutes=1)  # nube perdonada
   DEFAULT_STOP_DELAY = timedelta(minutes=1)       # espera de parada
   DEFAULT_PRODUCTION_UNAVAILABLE_TIMEOUT = timedelta(minutes=5)
   DEFAULT_BATTERY_LOW_THRESHOLD_PCT = 50.0
   DEFAULT_LOW_BATTERY_MAX_LOADS = 1
   DEFAULT_CYCLE_RESET_TIME = time(6, 0)
   DEFAULT_CUTOFF_GRACE = timedelta(minutes=1)     # 1/10: gracia tras encender
   DEFAULT_CUTOFF_HOLD = timedelta(minutes=1)      # 1/10: tiempo por debajo
   DEFAULT_CUTOFF_RATIO = 0.10                     # 1/10
   DEFAULT_LOAD_READING_TOLERANCE = timedelta(minutes=1)
   INTERNAL_PROBE_MAX_VALID_C = 125.0              # sonda por encima = lectura inválida
   ```

   **Si hay que cambiar una cifra, casi siempre es aquí** (y en
   `docs/DECISIONES.md`, y en las pruebas que la comprueban).

2. **Entradas** (*Inputs*): cómo llegan los datos.
   - `PowerReading(value, unit)`: una lectura de potencia con su unidad.
     `to_watts` la pasa a vatios; `total_production_w` suma los sensores de
     producción (si **uno** falla, el total es `None`, porque una suma a medias
     engañaría).
   - `LoadReading(power_w, internal_temp_c)`: lo que se sabe de un consumidor
     ahora mismo.

3. **Configuración**:
   - `GlobalConfig`: lo de toda la instalación (consumo base, márgenes,
     tiempos, si hay batería). Comprueba al crearse que nada es absurdo
     (`__post_init__`).
   - `LoadConfig`: un consumidor (id, potencia nominal, prioridad, Carga o
     Templar, si tiene medidor, su 1/10, su rango de Templar).
   - `reading_is_valid`: decide si las lecturas que **ese** consumidor necesita
     sirven (medidor si lo tiene; sonda interna si está en Templar, y que no
     pase de 125 °C).

4. **Salida y motor**:
   - `Mode` (Automático / Forzado / Apagado), `LoadState` (los 7 estados),
     `Command` (una orden: `load_id` + `TURN_ON` o `TURN_OFF`).
   - La clase `Engine`, con toda la lógica.

## 5.2 Lo que el motor recuerda (su "memoria")

En `Engine.__init__` se ve todo lo que el motor lleva apuntado entre una
evaluación y la siguiente. Es la mejor forma de entenderlo:

| Variable | Qué apunta |
|---|---|
| `_loads` | Los consumidores, ordenados por prioridad. |
| `_on` | Los encendidos en Automático, **en el orden en que se encendieron** (para apagar el último primero). |
| `_on_since` | Desde cuándo está encendido cada uno. |
| `_modes` | Los que están en Forzado o Apagado (si no aparece, está en Automático). |
| `_forced_temper` | De los Forzado + Templar, en qué fase están: recién forzado, calentando o descansando. |
| `_discharged` | Los que están en Descarga hasta las 06:00. |
| `_invalid_since`, `_no_reading` | Desde cuándo falla la lectura de cada uno, y quién está ya en Sin lectura. |
| `_past_grace`, `_below_since` | Regla de 1/10: quién ha pasado su minuto de gracia, y desde cuándo consume por debajo del 10 %. |
| `_candidate_id`, `_condition_since`, `_dip_since` | La cuenta de arranque: quién es el siguiente, desde cuándo se cumple la condición, y si hay una nube en curso. |
| `_shortfall_since` | Desde cuándo la producción no llega (para apagar). |
| `_unavailable_since` | Desde cuándo no hay lectura de producción. |
| `_next_reset` | Cuándo es el próximo reinicio de las 06:00. |
| `_battery_low`, `_battery_shed_since` | Si rige el límite de batería y desde cuándo sobran consumidores encendidos. |

## 5.3 `evaluate`: el orden en que se toman las decisiones

`evaluate(now, production_w, readings, battery_pct)` es **la** función. Se
llama en cada cambio y en cada cita. Va por pasos y, en cuanto un paso da
órdenes, devuelve esas y **no sigue** (así nunca enciende y apaga en la misma
evaluación):

1. **¿Toca el reinicio de las 06:00?** → `reset_cycle()`: Descarga vuelve a En
   espera; Forzado y Apagado vuelven a Automático (salvo Forzado + Templar).
2. **Revisión de cada consumidor** → `_check_loads()`:
   - Forzado + Templar: su propio termostato (`_check_forced_temper`).
   - Lectura inválida más de 1 minuto → Sin lectura (y se apaga si estaba
     encendido).
   - Templar en Automático y la sonda llega al techo → apagar y Descarga.
   - Regla de 1/10: encendido, pasado el minuto de gracia, consumiendo menos
     del 10 % durante 1 minuto → apagar y Descarga.
3. **Batería baja** (menos del 50 % o sin lectura, si hay sensor) y más de un
   consumidor encendido → apagar el último encendido, uno por minuto. Los
   Forzados cuentan pero nunca se apagan por esto.
4. **Sin lectura de producción**: si dura 5 minutos, apagar todo.
5. **Producción insuficiente** (`producción < consumo base + comprometido`)
   durante 1 minuto → apagar el último encendido. Uno por minuto.
6. **Regla de arranque** → `_evaluate_start()` (siguiente apartado).

## 5.4 La regla de arranque, en detalle

```python
candidate = self.next_candidate()     # el primero de la lista que esté En espera
```

`next_candidate` recorre la lista en orden de prioridad y devuelve el primero
en estado **En espera**. Los que están en Descarga o Sin lectura se saltan
(no esperan nada); uno que simplemente **no cabe** no se salta nunca.

Luego:

```python
condition_met = production_w >= start_threshold_w(base, comprometido, candidato.potencia, 1.25)
```

- Si se cumple por primera vez, apunta la hora (`_condition_since`).
- Si deja de cumplirse, apunta el inicio de la "nube" (`_dip_since`). Si la
  nube dura **más de 1 minuto**, la cuenta vuelve a empezar desde cero.
- Cuando lleva **10 minutos** cumpliéndose (y su lectura es válida), da la
  orden de encender y lo añade a `_on`.

Si cambia el candidato (por ejemplo, el primero pasa a Sin lectura), la cuenta
también empieza de cero.

## 5.5 Apagar: siempre el último

```python
def _turn_off_last(self):
    """LIFO: the last load started goes back to WAITING."""
    command = self._turn_off(self._on[-1])     # [-1] = el último de la lista
```

`_on` está en orden de encendido, así que `_on[-1]` es el último que entró. Se
apaga y vuelve a **En espera** (no a Descarga: no ha terminado, solo faltó
sol).

## 5.6 Los estados: `load_state`

El estado que ves en el panel no se guarda: **se calcula** cada vez a partir
de la memoria del motor:

- en `_modes` como Apagado → **Apagado**;
- en `_modes` como Forzado → **Forzado** (o, en Forzado + Templar,
  **Descarga** mientras descansa y **Sin lectura** si falla la sonda);
- en `_no_reading` → **Sin lectura**;
- en `_discharged` → **Descarga**;
- en `_on` → **Cargando** o **Templando** (según su finalidad);
- si no → **En espera**.

## 5.7 Los modos: `set_mode`

`set_mode(load_id, mode)` cambia el modo y devuelve la orden necesaria
comparando "¿estaba encendido?" con "¿debe estarlo ahora?". Forzado enciende al
momento (salvo Forzado + Templar, que lo decide la siguiente evaluación según
la sonda); Apagado apaga; volver a Automático apaga y lo pone En espera.

`switched_from_outside` es lo mismo pero sin devolver órdenes (el relé ya está
donde lo dejó la persona).

## 5.8 Forzado + Templar: `_check_forced_temper`

Un pequeño termostato con tres fases:

```
RECIÉN FORZADO ──(sonda < techo)──► CALENTANDO ──(sonda ≥ techo)──► DESCANSANDO
       └────────(sonda ≥ techo)──────────────────────────────────────────►┘
DESCANSANDO ──(sonda < suelo)──► CALENTANDO
```

Solo en **CALENTANDO** el relé está encendido. Si la sonda falla más de
1 minuto: se apaga, Sin lectura, y al volver la lectura empieza otra vez como
recién forzado.

## 5.9 Cuándo hay que volver a mirar: `next_check_at`

Junta todas las esperas en curso (fin de los 10 minutos de arranque, fin del
minuto de parada, fin del minuto de gracia del 1/10, el reinicio de las
06:00…) y devuelve **la más cercana**. El gestor pone un temporizador justo ahí.
Gracias a esto los tiempos son exactos sin estar mirando cada segundo.

## 5.10 Recordar tras un reinicio

El motor no escribe ficheros. Ofrece métodos para que el gestor le devuelva lo
que guardó: `restore_discharged`, `restore_modes`, `restore_running`, y
propiedades para leerlo: `discharged_load_ids`, `modes`, `running_since`,
`priority_order`.

## 5.11 Dónde están las pruebas de cada regla

| Regla | Fichero de pruebas |
|---|---|
| Unidades, suma de producción, arranque | `tests/test_engine_start.py` |
| Apagado (LIFO, sin producción) | `tests/test_engine_stop.py` |
| 1/10, Templar en Automático, Sin lectura | `tests/test_engine_discharge.py` |
| Batería | `tests/test_engine_battery.py` |
| Reinicio de las 06:00 | `tests/test_engine_cycle_reset.py` |
| Modos | `tests/test_engine_modes.py` |
| Forzado + Templar | `tests/test_engine_forced_temper.py` |
| Mantener encendidos al recargar | `tests/test_engine_restore_running.py` |

Antes de tocar una regla, lee sus pruebas: cada una es un ejemplo con nombre de
lo que tiene que pasar.
