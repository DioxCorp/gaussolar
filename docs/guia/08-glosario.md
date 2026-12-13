# 8. Glosario

[← Anterior: Cómo hacer un cambio](07-hacer-un-cambio.md) · [Índice](README.md)

Por orden alfabético. Entre paréntesis, el nombre en el código cuando es
distinto.

| Palabra | Significado |
|---|---|
| **Acumulador** (`storage_heater`) | Radiador de acumulación: guarda calor en ladrillos refractarios. Puede tener sonda interna. |
| **Árbitro único** | GausSolar es el único que decide sobre sus relés (el gestor). |
| **`async` / `await`** | Funciones que pueden esperar sin bloquear al resto de Home Assistant. Ver capítulo 2.11. |
| **Automático / Parado** (`automatic`) | Interruptor general. Parado = no toca relés, solo apunta lo que haría. |
| **Callback** | Función que Home Assistant llama cuando pasa algo (un cambio de estado, un temporizador). |
| **Carga** (`Purpose.CHARGE`) | Finalidad: cargar hasta que corte el termostato del aparato (regla de 1/10). |
| **Carga resistiva** (`resistive_load`) | Termo o radiador sencillo: solo relé y medidor. |
| **Ciclo / reinicio de ciclo** (`reset_cycle`) | Cada día a las 06:00: Descarga → En espera, modos manuales → Automático. |
| **Comprometido** (`committed_power_w`) | Suma de la potencia nominal de los consumidores encendidos (también Forzados). |
| **Config entry / subentry** | Entrada de configuración (la integración) y subentradas (cada consumidor). Las guarda Home Assistant. |
| **Consumidor** (`Consumer`, `load`) | Cada aparato que maneja GausSolar. |
| **Consumo base** (`base_load_w`) | Lo que gasta la casa siempre, fijo, en W. |
| **Descarga** (`DISCHARGED`) | Ha terminado por hoy y deja el hueco. |
| **Docstring** | El texto entre `"""` que explica una función. |
| **Entidad** | Cualquier cosa con estado en Home Assistant (`sensor.x`, `switch.y`). |
| **Enum** | Lista cerrada de opciones con nombre (`Mode.FORCED`). |
| **Evaluar** (`evaluate`) | Preguntar al motor qué hacer ahora. |
| **Evento** | Aviso de Home Assistant de que algo ha cambiado. |
| **Excedente** | Producción solar que sobra sobre el consumo. |
| **Finalidad** (`purpose`) | Carga o Templar. |
| **Forzado** (`Mode.FORCED`) | Encendido a mano, pase lo que pase. |
| **Gestor** (`GausSolarManager`, `manager.py`) | La parte que traduce entre Home Assistant y el motor y manda en los relés. |
| **HACS / Marketplace** | La tienda de integraciones de la comunidad desde la que se instala y actualiza GausSolar. |
| **LIFO** | *Last in, first out*: se apaga primero el último que se encendió. |
| **Margen de arranque** (`start_margin`) | El 1,25: hace falta un 25 % más de la potencia del aparato nuevo. |
| **Motor** (`Engine`, `engine.py`) | El cerebro: todas las reglas, sin Home Assistant. |
| **`None`** | "No hay valor". En GausSolar: lectura inválida o no configurada. Nunca es cero. |
| **Potencia nominal** (`nominal_power_w`) | Lo que gasta el aparato a tope, en W. Se puede medir desde el formulario. |
| **PR (pull request)** | Propuesta de cambio en GitHub, que otra persona revisa antes de unirla a `main`. |
| **Prioridad** (`priority`) | Posición en la cola. Número más bajo = antes. |
| **Prueba** (`test_...`) | Función que comprueba automáticamente que algo funciona. Se ejecutan con `pytest`. |
| **Rama** (*branch*) | Copia de trabajo en git donde se hacen los cambios sin tocar `main`. |
| **Regla de 1/10** (`cutoff_ratio`) | Consumo por debajo del 10 % de la nominal durante 1 minuto (tras 1 minuto de gracia) = ha terminado → Descarga. |
| **Relé** (`switch`) | El interruptor que enciende el aparato (normalmente un Shelly). |
| **Servicio / acción** | Una orden a Home Assistant, como `switch.turn_on`. |
| **Sin lectura** (`NO_READING`) | Falla un sensor que el consumidor necesita: se apaga y se salta. |
| **Sonda interna** (`internal_temp_sensor`) | Temperatura dentro del acumulador. Solo manda en Templar. |
| **Sonda de habitación** (`room_temp_sensor`) | Temperatura de la habitación; se muestra en el termostato. |
| **Store** | El almacén de Home Assistant donde GausSolar guarda su estado (`.storage/gaussolar.<id>`). |
| **Templar** (`Purpose.TEMPER`) | Finalidad para habitaciones vacías: calentar el acumulador solo hasta un rango de temperatura interna. |
| **Websocket** | La conexión permanente entre el navegador y Home Assistant; el panel la usa para sus comandos. |
