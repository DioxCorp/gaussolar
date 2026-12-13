# Guía de GausSolar para principiantes

Esta guía explica **cómo funciona por dentro** GausSolar, paso a paso y sin dar
nada por sabido. Está pensada para alguien que sabe usar Home Assistant pero
que **no programa en Python**, y que algún día tendrá que revisar el programa,
arreglar algo o explicárselo a otra persona.

No hace falta leerla de un tirón. Cada capítulo se entiende por sí solo, pero
el orden recomendado es este:

| # | Capítulo | Qué aprenderás |
|---|---|---|
| 1 | [Qué hace GausSolar](01-que-hace.md) | La idea, sin código: excedente, cola de prioridades, estados y modos. |
| 2 | [Python mínimo para leer este código](02-python-minimo.md) | Lo justo de Python para entender los ficheros, con ejemplos sacados del propio GausSolar. |
| 3 | [Mapa de ficheros](03-mapa-de-ficheros.md) | Qué hay en cada fichero y cuáles importan de verdad. |
| 4 | [Cómo habla con Home Assistant](04-como-habla-con-home-assistant.md) | Cómo se instala, cómo lee los sensores, cómo enciende un relé, cómo recuerda las cosas al reiniciar. |
| 5 | [El motor de decisiones](05-el-motor.md) | Las reglas: cuándo enciende, cuándo apaga, la regla de 1/10, Templar, batería. |
| 6 | [Un minuto en la vida de GausSolar](06-recorrido-de-una-decision.md) | Un ejemplo completo, desde que sube el sol hasta que salta el relé. |
| 7 | [Cómo hacer un cambio sin romper nada](07-hacer-un-cambio.md) | Preparar el ordenador, pasar las pruebas, probar en un Home Assistant de pruebas, abrir un PR. |
| 8 | [Glosario](08-glosario.md) | Todas las palabras raras, en una línea cada una. |

Otros documentos del proyecto:

- [`docs/DECISIONES.md`](../DECISIONES.md): **todas las reglas acordadas** (los
  10 minutos, el 1,25, la batería al 50 %…). Si el código y ese documento no
  dicen lo mismo, uno de los dos está mal. Es el documento que manda.
- [`README.md`](../../README.md) (en inglés): instalación y uso para quien solo
  quiere usarlo.
- [`dev/README.md`](../../dev/README.md) (en inglés): el Home Assistant de
  pruebas con sensores y aparatos simulados.
- [`CONTRIBUTING.md`](../../CONTRIBUTING.md) (en inglés): normas para quien
  quiera colaborar.

## Tres ideas que conviene tener claras desde el principio

1. **El cerebro no sabe que existe Home Assistant.** Todas las reglas están en
   un solo fichero, `engine.py` (el *motor*), escrito en Python "puro". Recibe
   números (producción, potencia de cada aparato, temperaturas, batería, la
   hora) y devuelve órdenes ("enciende el radiador 2", "apaga el termo"). Por
   eso se puede probar sin Home Assistant, miles de veces y en segundos.
2. **Todo lo demás es traducción.** El resto de ficheros (`manager.py`,
   `climate.py`, `sensor.py`, `panel.py`…) solo traducen: leen los sensores de
   Home Assistant, se los pasan al motor, y convierten sus órdenes en
   "enciende `switch.radiador_salon`".
3. **Un solo jefe para los relés.** Nadie más que GausSolar decide sobre los
   relés que tiene a su cargo. Si alguien los toca a mano, GausSolar lo apunta
   y lo interpreta como un deseo del usuario (encender a mano = Forzado).
