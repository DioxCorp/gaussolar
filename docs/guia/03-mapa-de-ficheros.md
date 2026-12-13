# 3. Mapa de ficheros

[← Anterior: Python mínimo](02-python-minimo.md) · [Índice](README.md) · [Siguiente: Cómo habla con Home Assistant →](04-como-habla-con-home-assistant.md)

## La carpeta del proyecto

```
gaussolar/
├── custom_components/gaussolar/   ← EL PROGRAMA (lo que se instala en Home Assistant)
├── tests/                         ← las pruebas automáticas
├── docs/                          ← documentación (DECISIONES.md y esta guía)
├── dev/                           ← Home Assistant de pruebas con aparatos simulados
├── docker-compose.yml             ← arranca ese Home Assistant de pruebas
├── hacs.json                      ← ficha para HACS / Marketplace
├── pyproject.toml                 ← ajustes de las pruebas
├── requirements_dev.txt           ← lo que hay que instalar para pasar las pruebas
├── README.md                      ← presentación (inglés)
├── CONTRIBUTING.md                ← cómo colaborar (inglés)
└── CLAUDE.md                      ← instrucciones para el asistente de IA
```

Lo único que llega a la casa de alguien es `custom_components/gaussolar/`.

## Dentro de `custom_components/gaussolar/`

Ordenado de **más importante** a menos. Las líneas son aproximadas.

### El cerebro

| Fichero | Líneas | Qué hace |
|---|---|---|
| `engine.py` | ~935 | **El motor.** Todas las reglas: cuándo encender, cuándo apagar, 1/10, Templar, batería, modos, reinicio de las 06:00. No sabe nada de Home Assistant. Capítulo 5. |

### El que traduce y manda en los relés

| Fichero | Líneas | Qué hace |
|---|---|---|
| `manager.py` | ~770 | **El gestor** (`GausSolarManager`). Lee los sensores de Home Assistant, se los da al motor, envía las órdenes a los relés, comprueba que se cumplen, guarda el estado para después de un reinicio y avisa a las entidades y al panel. Capítulo 4. |

### Arranque e instalación

| Fichero | Qué hace |
|---|---|
| `manifest.json` | La "ficha" de la integración: nombre, versión, de qué depende. **La versión se cambia aquí** al publicar. |
| `__init__.py` | Lo primero que ejecuta Home Assistant: crea el gestor, las entidades y el panel, y lo deshace al quitarlo. |
| `config_flow.py` | Los **formularios** de "Añadir integración" y "Añadir consumidor" (con sus pasos: aparato, medir potencia, sonda interna, sonda de habitación). |
| `const.py` | Constantes compartidas: nombres de los campos, tipos de consumidor, rangos de Templar, valores por defecto. |
| `power_test.py` | El botón "Medir potencia" del formulario: enciende el relé un momento y lee el medidor. |

### Lo que ves en Home Assistant (entidades)

| Fichero | Entidades que crea |
|---|---|
| `entity.py` | La base común: un dispositivo "GausSolar" y uno por consumidor. |
| `switch.py` | El interruptor **Automático** (encendido = Automático, apagado = Parado). |
| `climate.py` | Un **termostato** por radiador de acumulación (Auto / Calor = Forzado / Apagado). |
| `select.py` | El desplegable **Modo** de las cargas resistivas (termo, radiador simple). |
| `sensor.py` | Producción, potencia comprometida, **estado** de cada consumidor y su **energía** (kWh). |
| `binary_sensor.py` | "Batería baja". |

### El panel de la barra lateral

| Fichero | Qué hace |
|---|---|
| `panel.py` | Registra el panel y los **comandos** que usa (por websocket): recibir los datos en vivo, cambiar el orden, Carga/Templar, Parar/Encender, descargar el registro, historial. |
| `frontend/gaussolar-panel.js` | El panel en sí (JavaScript, lo que se dibuja en el navegador). |
| `state_history.py` | Saca del historial de Home Assistant los estados de cada consumidor para la gráfica de barras. |

### Extras

| Fichero | Qué hace |
|---|---|
| `energy.py` | Añade cada consumidor al **panel de Energía** de Home Assistant. |
| `datalog.py` | El **registro de datos**: un CSV por día en `<config>/gaussolar_log/`, una fila por minuto y consumidor, más una fila por cada orden. Se guarda 7 días. |
| `translations/es.json`, `en.json` | Todos los textos que ve el usuario, en español e inglés. **Siempre se cambian los dos.** |
| `icons.json` | Iconos de las entidades. |

## Dentro de `tests/`

Cada fichero prueba una parte. Los nombres lo dicen:

| Ficheros | Qué prueban |
|---|---|
| `test_engine_*.py` | El motor solo, sin Home Assistant: arranque, parada, descarga (1/10), batería, reinicio, modos, Forzado + Templar… Son rapidísimas. |
| `test_manager*.py`, `test_stop.py` | El gestor dentro de un Home Assistant simulado: que los relés se muevan de verdad, que se recuerde todo al recargar. |
| `test_config_flow*.py` | Los formularios. |
| `test_panel*.py`, `test_state_history.py` | Los comandos del panel y la gráfica. |
| `test_energy.py` | El panel de Energía. |
| `conftest.py` | Preparación común (carga el motor sin Home Assistant). |

## Dentro de `dev/`

Un Home Assistant de pruebas que corre en Docker, con **sensores y aparatos
simulados** (placas, batería, termo, radiadores que se calientan y cortan a
90 °C). Sirve para ver GausSolar funcionando sin tocar nada real. Está
explicado en [`dev/README.md`](../../dev/README.md) y en el capítulo 7.
