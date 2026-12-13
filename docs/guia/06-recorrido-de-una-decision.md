# 6. Un minuto en la vida de GausSolar

[← Anterior: El motor](05-el-motor.md) · [Índice](README.md) · [Siguiente: Cómo hacer un cambio →](07-hacer-un-cambio.md)

Un ejemplo completo, con números, siguiendo el camino por el código. Las cifras
son de ejemplo.

## La situación

- Consumo base configurado: **900 W**.
- Lista de prioridades: 1.º **Radiador Salón** (1600 W, con medidor, en
  Carga), 2.º **Termo** (1800 W, con medidor).
- GausSolar en **Automático**. Son las 10:50 y todo está En espera.
- Batería al 80 % (no limita nada).

## 10:50 — sube el sol

El inversor publica una nueva lectura: `sensor.produccion` pasa a `"2950"`.

1. **Home Assistant** cambia el estado de la entidad y lanza un evento "ha
   cambiado el estado".
2. GausSolar estaba suscrito a esa entidad (`_start_watching`), así que Home
   Assistant llama a **`manager._on_change`**.
3. `_on_change` comprueba si era un relé tocado a mano (no lo es) y llama a
   **`manager._evaluate`**.
4. `_evaluate` lee todo:
   - producción: `_power_reading("sensor.produccion")` → `PowerReading(2950, "W")`
     → `total_production_w` → **2950.0**;
   - cada consumidor: potencia actual (0 W, están apagados) y sonda interna;
   - batería: **80.0**.
5. Llama a **`engine.evaluate(10:50, 2950, lecturas, 80)`**. Dentro del motor:
   - no toca el reinicio de las 06:00;
   - `_check_loads`: nada que revisar (nadie encendido, lecturas válidas);
   - batería bien; producción presente; nadie encendido que apagar;
   - `_evaluate_start`: el candidato es el **Radiador Salón** (el primero En
     espera). El umbral es `900 + 0 + 1,25 × 1600 = 2900 W`. 2950 ≥ 2900 →
     **se cumple**. Es la primera vez: apunta `_condition_since = 10:50`. Aún
     no han pasado 10 minutos → **no hay órdenes** (lista vacía).
6. De vuelta en `_evaluate`: no hay órdenes que enviar. `_schedule` pregunta
   al motor `next_check_at()` → **11:00** (10:50 + 10 min) y pone un
   temporizador para esa hora.
7. `_after_change` refresca las entidades y el panel.

## 10:54 — pasa una nube

La producción baja a 2700 W durante 40 segundos y vuelve a 3000 W.

- A las 10:54:00 `_evaluate_start` ve que no se cumple y apunta
  `_dip_since = 10:54:00`. La cuenta **no** se borra todavía.
- A las 10:54:40 vuelve a cumplirse: la nube ha durado 40 s (menos de 1 minuto),
  así que se perdona: `_dip_since` vuelve a vacío y `_condition_since` sigue en
  10:50.

## 11:00 — se cumple la espera

1. Salta el temporizador (`manager._on_deadline`) → `_evaluate`.
2. El motor: la condición se cumple desde 10:50, han pasado 10 minutos y la
   lectura del Radiador Salón es válida → **`Command("salon", TURN_ON)`**.
   Lo añade a `_on` y apunta `_on_since = 11:00`.
3. El gestor está en Automático: **`_send`** apunta "turn_on" en el registro
   CSV y llama a `_call`, que apunta "esta orden es mía" (`_ordered`) y ejecuta
   la acción `switch.turn_on` sobre `switch.radiador_salon`.
4. El Shelly enciende. Su estado cambia a `"on"` → otro evento → `_on_change`.
   `_note_outside_switching` ve que coincide con la orden que GausSolar acaba
   de dar (menos de 1 minuto) y **no** lo toma como un cambio a mano.
5. El sensor de estado del Radiador Salón pasa a **Cargando**. El panel lo
   pinta del color de "Cargando".
6. La próxima cita: `next_check_at()` → **11:01** (fin del minuto de gracia de
   la regla de 1/10).

Para el **Termo** ahora haría falta `900 + 1600 + 1,25 × 1800 = 4750 W` durante
otros 10 minutos.

## 13:30 — el radiador está lleno

El termostato interno del radiador corta. El medidor pasa de 1600 W a 8 W.

1. El cambio del medidor dispara `_evaluate`.
2. `_check_loads`: el Radiador Salón está encendido, ya pasó su gracia, y
   8 W < 10 % de 1600 W (160 W) → apunta `_below_since = 13:30`. Aún no lleva
   1 minuto → sin órdenes. Cita a las 13:31.
3. A las 13:31 sigue por debajo → **`TURN_OFF`** y lo añade a `_discharged`.
4. El gestor apaga el relé. Estado: **Descarga**. Como ha cambiado algo que hay
   que recordar, `_after_change` llama a `_save` (por si se reinicia Home
   Assistant, que siga en Descarga).
5. Su hueco queda libre: el Termo pasa a ser el candidato y empieza su propia
   cuenta de 10 minutos.

## 17:10 — se va el sol

La producción baja a 1500 W con el Termo encendido.

- `1500 < 900 + 1800` → apunta `_shortfall_since = 17:10`, cita a las 17:11.
- A las 17:11 sigue sin llegar → apaga **el último encendido** (el Termo) y
  vuelve a **En espera** (no a Descarga: no ha terminado).

## 06:00 del día siguiente

Al primer `evaluate` después de las 06:00, `reset_cycle` pasa el Radiador Salón
de Descarga a En espera. Todo empieza de nuevo.

## ¿Y si estaba Parado?

Exactamente igual, salvo el paso de enviar: en vez de `_send`, el gestor apunta
en el registro `would_turn_on` / `would_turn_off` ("habría encendido…") y no
toca el relé. Así se puede revisar un día entero de decisiones en el CSV sin
haber movido nada.
