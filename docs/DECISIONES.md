# Decisiones de diseño

Registro de decisiones del proyecto (gestor de cargas por excedente solar para Home Assistant). Se completa y se corrige a medida que se prueba. Fecha de la primera versión: 12-12-2026.

Los nombres de entidades y las cifras de este documento son **ejemplos**. Cada instalación configura los suyos.

## Decisiones cerradas

| Tema | Decisión |
|---|---|
| Margen de arranque | Una carga arranca si `P_solar >= P_base + suma(P_activas) + 1,25 x P_nom(nueva)`. El margen del 25 % se aplica solo a la nueva carga. El factor (por defecto 1,25) es configurable: es el mismo valor para todas las cargas (por ejemplo, 1,0 para una relación 1 a 1). Un margen propio por carga podría añadirse más adelante. |
| Prioridad estricta | Las cargas se recorren en orden de prioridad y no se salta ninguna: si la siguiente de la lista no cabe, no se enciende otra de más abajo. Cada carga tiene un número de prioridad distinto (no puede haber empates). |
| Panel de prioridades | Habrá un panel visual en Home Assistant que muestre todas las cargas configuradas (radiadores, termo, aires acondicionados, con sus sondas y medidores) y permita reordenarlas de forma sencilla, por ejemplo arrastrando. La prioridad sale del orden de la lista, así que no puede haber empates. Se diseña en la fase de Home Assistant, después del motor. |
| Consumidor | En la interfaz, cada cosa que gestiona GausSolar (radiador, termo, más adelante aire acondicionado) se llama **consumidor**, para no confundirlo con las habitaciones o zonas de Home Assistant. En el código se llama `load`. |
| Estados de un consumidor | **Cargando** (Carga, encendido con excedente), **Templando** (Templar, encendido con excedente y la sonda interna aún por debajo de su objetivo), **En espera** (quiere cargar o templar pero ahora no hay excedente: aún no arrancó o se apagó por falta de producción), **Descarga** (ha terminado: en Carga, dejó de consumir por la regla de 1/10; en Templar, la sonda interna alcanzó su objetivo o dejó de consumir; no vuelve hasta el reinicio de ciclo), **Sin lectura** (falla un sensor que necesita; ver «Lecturas inválidas de un consumidor»), **Forzado** (encendido a mano, ocupa hueco) y **Apagado** (modo manual apagado). Apagar por falta de producción nunca lleva a Descarga. |
| Colores en la interfaz | Cada estado debe verse claramente, con un código de colores. Propuesta: Cargando verde, Templando turquesa, En espera amarillo, Descarga azul, Sin lectura rojo (avisa de un sensor con problemas), Forzado naranja, Apagado gris. |
| Excedente | Se usa únicamente la estimación del documento: producción solar menos consumo base fijo menos cargas gestionadas activas. Se ignoran los demás consumos de la casa; si la batería tiene que cubrirlos, se acepta. No se usa sensor de red. |
| Espera para encender | La condición de arranque debe mantenerse **10 minutos seguidos** antes de encender la carga. Las bajadas cortas se ignoran: si la producción baja del umbral o deja de estar disponible durante **1 minuto o menos** (configurable), la cuenta sigue; así no cuentan las nubes sueltas ni los fallos de comunicación. Si la bajada dura más, la cuenta vuelve a empezar desde cero. Nunca se enciende una carga mientras dura una bajada. Después de encender una carga, la siguiente necesita sus propios 10 minutos. |
| Apagado por caída de producción | Rápido: **1 minuto** de margen antes de apagar, para no sobredescargar la batería y cuidar los relés. Orden LIFO (se apaga primero la última que entró). Condición: se apaga la última carga si `P_solar < P_base + suma(P_activas)` durante **1 minuto seguido**. Al apagar no se aplica el margen del 25 %, para que haya una banda de histéresis entre arrancar y apagar. Da igual la causa (sombra, un inversor o un string caído): si el sensor responde, se trata como una sombra. El apagado es **escalonado**: si tras apagar una carga la producción sigue sin cubrir las demás, la anterior se apaga tras otro minuto seguido, y así una a una. La carga apagada queda **en espera** (no en Descarga) y vuelve a encenderse con la regla normal de arranque cuando la producción lo permita. |
| Tiempo mínimo de encendido | No se define: la espera de 10 minutos antes de encender ya evita conmutaciones continuas. Tampoco hay un número máximo de arranques al día; se añadiría si en las pruebas una carga conmuta demasiado. |
| Cargador del coche (VE) | **Radiadores primero; el coche con lo que quede.** El cargador sigue gestionando su propio excedente. |
| Regla de 1/10 | Periodo de gracia de **1 minuto** tras encender. Después, si el consumo está por debajo del 10 % de `P_nom` durante **1 minuto seguido**, se considera que la carga terminó: pasa a **Descarga** y libera su hueco para otro consumidor. Se aplica en Carga y en Templar, a todo consumidor con medidor propio. Cubre el equipo que ya estaba caliente y el radiador cuyo termostato se ha bajado a mano: aunque esté encendido, no gasta, y es mejor que lo gaste otro. El 10 % es configurable por consumidor. |
| Lecturas inválidas de un consumidor | Si falla un sensor que el consumidor necesita (su medidor de consumo, o la sonda interna en Templar) durante más de **1 minuto** (configurable), pasa a **Sin lectura**: se apaga si estaba encendido y se salta en la lista de prioridades, para que el hueco lo aproveche el siguiente. Un corte más corto no cambia nada. Mientras la lectura es inválida no se enciende. Cuando la lectura vuelve, pasa a **En espera** y arranca con la regla normal. Nunca se interpreta una lectura inválida como frío ni como cero. |
| Varios radiadores en una zona | Cada radiador es un consumidor propio, con su relé, su medidor y su estado. Si una zona (por ejemplo, un salón) tiene varios, ocupan puestos seguidos en la lista de prioridades y arrancan uno detrás de otro; el siguiente consumidor de la lista solo arranca cuando todos los de esa zona están encendidos o han terminado. El panel de prioridades los mostrará agrupados por zona de Home Assistant. Un modo «en bloque» (todos juntos) queda para más adelante. |
| Reinicio de ciclo | Hora fija: **06:00** (configurable). Decidido. Reinicia acumuladores gastados y marcas de modo manual: todos los consumidores en **Descarga** pasan a **En espera** y vuelven a arrancar con la regla normal. No cambia a los que están encendidos ni a los que están en Sin lectura. Si a esa hora el sistema no estaba evaluando, el reinicio se hace en la siguiente evaluación. Un Templar que sigue en su objetivo vuelve a Descarga al momento. |
| Botón STOP | Deja de dar órdenes a los automatismos. Lo que esté encendido sigue encendido. No arranca ninguna carga nueva mientras STOP esté activo. Al quitarlo se reanuda el funcionamiento normal. |
| Simultaneidades con batería baja | Por debajo del umbral de batería (por defecto 50 %): **1 carga a la vez**. El umbral y el número de cargas son **configurables por instalación**, no valores fijos. Objetivo: tras días de poca producción, priorizar cargar la batería antes que dar calor, aunque se pase algo de frío. Quien tenga más batería podrá bajar el umbral. Si el sensor de batería existe pero no está disponible, se trata como batería baja. Si la batería baja del umbral con varias cargas encendidas (por ejemplo, porque la lavadora la ha drenado), se **recorta hasta el límite**: tras **1 minuto seguido** por debajo se apaga la última que entró, y así una por minuto. Mientras la batería esté baja y se haya alcanzado el límite, no arranca nada y la espera de 10 minutos no corre. Al volver a estar en el umbral o por encima, se permiten más cargas, cada una con su regla normal de 10 minutos. |
| Temperatura ambiente | Se **ignora la mínima** (no se mantiene un mínimo de confort con red). **No hay límite de temperatura máxima** (decidido): los propios termostatos de los radiadores tienen límites mucho más altos. Cada acumulador tiene una **consigna** en su termostato de Home Assistant, **23 °C por defecto**, que se puede cambiar; se guarda y se muestra, pero GausSolar no apaga ni deja de encender un radiador por la temperatura de la habitación. La gestión de temperatura de los aires acondicionados se define en su fase posterior. |
| Arranque del Templar | Mismo criterio que la Carga: espera de 10 min, margen de 1,25 × `P_nom`, batería y simultaneidad, según su posición en la lista de prioridades. Cada radiador tiene su propio objetivo de temperatura interna (opciones habituales 30, 60, 90 y 125 °C), para templar más o menos, o para dar poca temperatura a varias habitaciones en lugar de calentar fuerte una sola. La finalidad (Carga o Templar) y el objetivo de templado **no se fijan en el alta**: se eligen en el día a día desde el panel, para cada acumulador. Ejemplo: con habitaciones de invitados vacías, un acumulador en Carga arriba en la lista y tres en Templar a 30 °C debajo; cada uno pasa a Descarga al llegar a su objetivo y deja el hueco al siguiente, así ninguno se queda toda la energía. Hasta que exista el panel, todos funcionan en Carga. |
| Sonda interna del radiador | Solo se usa en modo **Templar**, con objetivos de 30, 60, 90 o 125 °C. En modo Carga no manda: el acumulador carga hasta que su termostato corta (consumo por debajo de 1/10). Por encima de unos 125 °C o con lectura no disponible, la lectura es inválida: nunca se interpreta como frío, y el consumidor pasa a Sin lectura. Al alcanzar el objetivo, pasa a **Descarga** hasta el reinicio de ciclo; si ya está en el objetivo antes de arrancar, pasa a Descarga sin encenderse. |
| Días sin sol suficiente | No se enciende nada. Si hace demasiado frío y no hay batería ni producción, se tira de red de forma manual, o con una futura fuente de red/tarifa. Se prefiere pasar algo de frío antes que descargar la batería. |
| Cifras configurables | Ninguna cifra de la instalación (potencias, capacidad de batería, consumo base) puede quedar fija en el código: las instalaciones crecen (más batería, más potencia fotovoltaica). |
| Aires acondicionados | **Fase posterior, pero dentro del alcance.** Incluye equipos multisplit con una sola medida de consumo: el consumo medido se reparte entre las unidades/termostatos activos (1/N). El formulario permite que varios consumidores compartan un medidor (pensado sobre todo para los aires). En radiadores y termo se recomienda medidor propio: con un medidor compartido, la regla de 1/10 no sabría cuál de ellos ha terminado. En verano arrancan según la producción. En invierno, el calor va siempre primero a los acumuladores. |
| Alcance | Extensión pública (HACS): el diseño debe ser general, con textos en español e inglés. |
| Entradas globales | Genéricas, sin depender de ninguna marca: producción solar (uno o varios sensores de potencia; si son varios, se suman), batería opcional (% de carga) y consumo base fijo configurable. Una instalación sin comunicación con el inversor puede usar un medidor propio en la línea de producción. Se aceptan W y kW. El selector solo ofrece sensores con `device_class: power`. Detalle en «Modelo de datos». |
| Producción no disponible | Si el sensor de producción no está disponible, **nunca se interpreta como cero**: no se arranca ninguna carga nueva. Lo que ya está encendido sigue encendido durante **5 minutos** (configurable); si pasado ese tiempo la producción sigue sin estar disponible, se apaga todo a la vez. Los 5 minutos sirven para no reaccionar a microcortes de comunicación; esa energía la cubre la batería. Mientras no hay lectura no se aplica el corte de 1 minuto, porque no se sabe cuánto se produce. Si la lectura vuelve antes de los 5 minutos, no se apaga nada. |
| Validación de entradas | El flujo de configuración valida cada entidad (tipo y unidad), para evitar errores como una potencia leída como booleano o una sonda que apunta al sensor equivocado. |
| Fuente de control (futuro) | Se reserva un campo «fuente de control» (manual forzado, autoconsumo solar, red con tarifa PVPC) para no cerrar la puerta a las tarifas. No se diseña ahora. |
| Licencia e idiomas | Licencia **MIT**. Textos en español e inglés. |
| Otros proyectos | No se hace fork ni se copia código de proyectos parecidos; solo se toman ideas. Lo propio de GausSolar: ciclos térmicos de acumuladores, modo Templar con sonda interna, prioridad de batería, tiempos de 10 min / 1 min, apagado LIFO, corte 1/10 por carga, reparto 1/N de un medidor compartido y modos forzados que ocupan hueco. |

## Funcionamiento del arranque, el corte y el control global

- **Potencia nominal manual:** cada instancia define su `P_nom` aunque tenga medidor en tiempo real. Al encender, el gestor **reserva `P_nom`** como carga comprometida desde la orden, sin esperar a que el medidor suba, para no arrancar otra carga antes de que la primera esté a plena potencia.
- **Medir la potencia en el alta:** en el primer paso (tipo, nombre, zona y aparato) el formulario ofrece «Medir la potencia ahora», igual al añadir que al editar. Usa el relé y el medidor que se propondrán del aparato: enciende el relé 20 segundos (5 para estabilizar y 15 midiendo), toma la mediana del consumo y deja el relé como estaba. En el segundo paso la potencia nominal llega **ya rellena con lo medido, redondeado al alza a la centena** (1532 W → 1600 W), y se indica lo medido; el usuario puede cambiarla y nada se guarda hasta enviar. Si el aparato no tiene relé libre y medidor, o casi no consume (menos de 50 W, por ejemplo un acumulador ya lleno), el segundo paso avisa y la potencia se escribe a mano. Mientras mide, el árbitro de GausSolar no toca ese relé.
- **Medidor en tiempo real:** solo vigila el corte autónomo del equipo (su termostato propio). El consumo nunca llega a cero (reposo de 5-10 W), por eso el corte se detecta con el umbral de 1/10 de `P_nom` (por defecto 10 %, configurable por instancia).
- **Equipo ya caliente:** si tras el periodo de gracia el consumo no ha superado el 10 % de `P_nom`, se considera que ya estaba cargado: se apaga la orden y se marca el hueco como gastado, en lugar de esperar indefinidamente.
- **Consumo base:** potencia fija de la casa que no gestiona GausSolar. Es configurable.
- **Ejemplo** (consumo base de 900 W, radiadores de 1600 W): el primer radiador arranca con producción ≥ 900 + 2000 = 2900 W. El segundo arranca con ≥ 900 + 1600 + 2000 = 4500 W. Un sistema de peldaños fijos de 2000 W habría arrancado el segundo a 4900 W.
- **Automático y Parado (parada de emergencia):** GausSolar tiene un interruptor general «Automático» (también en el panel, con un botón rojo «Parar automatismo» y uno verde «Encender automatismo»: los botones dicen la orden en imperativo, y el texto de al lado dice el estado). Sustituye al STOP descrito antes; RESET queda pendiente.
  - **Automático:** GausSolar manda sobre los relés como se describe en este documento.
  - **Parar automatismo (estado Parado):** apaga una vez todos los relés de los consumidores, todos los modos vuelven a Automático y desde ese momento GausSolar no toca ningún relé. Se pueden encender a mano.
  - **Parado observa:** sigue leyendo producción, batería, consumos y sondas y decide como si mandara (un consumidor que tendría encendido cuenta con su potencia nominal), y registra lo que haría. Los modos no se pueden cambiar mientras está Parado.
  - **Una instalación nueva arranca Parada:** no toca nada hasta que se pulsa Automático. El estado se guarda y se mantiene tras reiniciar.
  - **Al pasar a Automático:** el motor empieza de cero (todos En espera, con su espera de 10 minutos). Un relé encendido a mano pasa a Forzado, así no se apaga nada que esté en uso.
- **Encendidos desde fuera:** cualquier cambio de un relé que no ha ordenado GausSolar se registra como encendido o apagado externo (manual), tanto en Automático como Parado.
- **Registro de datos minuto a minuto:** un archivo CSV por día en la carpeta `gaussolar_log` de Home Assistant, se guardan 7 días y se descarga desde el panel. Cada minuto, una fila por consumidor (relé, lo que GausSolar quiere, estado, modo, potencia, temperaturas, con producción, batería y potencia comprometida) y una fila por suceso (orden enviada, orden que daría estando Parado, cambio externo, parada). En español usa «;» y coma decimal para abrirlo directamente en Excel.
- **Robustez:** estado guardado en disco, órdenes idempotentes, un único árbitro que gobierna cada relé (sin flujos que compitan), límite de frecuencia de órdenes por relé y comprobación del estado real tras cada orden. El motor recibe la hora desde fuera, para poder simular el paso del tiempo en los tests.
- **Al añadir o editar un consumidor** (Home Assistant recarga GausSolar sin reiniciarse): los consumidores que GausSolar tenía encendidos **siguen encendidos** y en su estado, con su hora de arranque original, sin volver a esperar. Vuelve a empezar desde En espera solo un consumidor al que se le haya cambiado el tipo, el relé, el medidor, la potencia nominal o el umbral de corte. Solo vale si la recarga llega como mucho 2 minutos después de la parada.
- **Al arrancar GausSolar en Automático tras un reinicio de Home Assistant**: se apagan los relés de los consumidores que estén encendidos y todos empiezan de nuevo en En espera, con su espera de 10 minutos. Se guarda en disco qué consumidores estaban en **Descarga**, y siguen en Descarga hasta el reinicio de ciclo que tocaba cuando se guardaron; así no se vuelve a encender un radiador que ya estaba lleno. Los modos manuales (Forzado y Apagado) se guardan igual: un consumidor en Forzado se vuelve a encender tras el reinicio. El objetivo del termostato se guarda siempre.
- **En Automático, una orden de fuera es la voluntad del usuario:** si alguien enciende o apaga el relé de un consumidor sin pasar por GausSolar (el botón físico del relé, su aplicación o Home Assistant), GausSolar lo respeta y no lo corrige:
  - **Encendido de fuera:** el consumidor pasa a **Forzado** y sigue encendido hasta que el usuario lo cambie (o hasta el reinicio de ciclo de las 06:00).
  - **Apagado de fuera:** el consumidor vuelve a **Automático** y queda **En espera**, con su espera normal de 10 minutos antes de volver a arrancar si hay excedente.
  - Un cambio que llega en el minuto siguiente a una orden de GausSolar en el mismo sentido se toma como propio. GausSolar solo corrige un relé si no ha hecho caso a una orden suya.
- **Modos manuales** (Automático, Forzado, Apagado), por consumidor:
  - **Automático:** GausSolar decide con sus reglas.
  - **Forzado:** se enciende al momento y **sigue encendido hasta que el usuario lo cambie**, aunque no haya sol ni batería, falte una lectura o el propio termostato del aparato haya cortado. **Ocupa hueco**: su potencia cuenta como comprometida y cuenta para el límite de cargas con batería baja, así que puede impedir que arranque otro consumidor o hacer que se apague uno en Automático (el último que entró). Nunca lo apaga una regla automática.
  - **Apagado:** se apaga al momento y no se enciende hasta que el usuario lo cambie. El siguiente de la lista ocupa su lugar.
  - **De Forzado a Automático:** se apaga y vuelve a En espera, con su espera normal de 10 minutos.
  - **Reinicio de ciclo (06:00):** todos los consumidores en Forzado o Apagado vuelven a Automático (los forzados se apagan), para que ningún radiador se quede olvidado gastando de la red.
- **Termostato por acumulador:** cada acumulador tiene un termostato de Home Assistant en la habitación elegida en el alta (si después se cambia la habitación del dispositivo a mano, se respeta). Muestra la temperatura de la sonda de estancia, la consigna (23 °C por defecto, se cambia en el propio termostato) y, como información adicional, la temperatura interna y el estado de GausSolar. Sus botones son los modos: Auto = Automático, Calor = Forzado, Apagado = Apagado. El color sigue al relé (calentando cuando está encendido, en reposo cuando no). Se usa el termostato **oficial** de Home Assistant (decidido): sirve para el día a día en cada habitación, también para un usuario que solo tenga acceso a esa habitación, en el móvil y por voz. No se depende de tarjetas de terceros. La tarjeta estándar no permite los siete colores de estado; esos colores van en el panel de GausSolar.
- **Panel de GausSolar:** un panel propio en la barra lateral de Home Assistant, incluido en la integración (sin instalar nada aparte), con diseño propio (CSS). Da la visión global: todos los consumidores a la vez con su color de estado, temperaturas, potencia y modo; producción, excedente, batería y potencia comprometida; accesos rápidos a los modos; gráficas históricas. Es también donde irá el panel de prioridades (reordenar) y los ajustes del día a día (Carga/Templar, objetivo de templado, umbral de 1/10).
- **Carga resistiva (termo):** no tiene termostato; su modo se elige en un desplegable «Modo».
- **Historial de estados en el panel:** una tarjeta «Historial» con una barra por consumidor (el nombre en pequeño encima y la barra a todo el ancho, igual en el móvil y en el escritorio, para que todas midan lo mismo), en el mismo orden que la lista de prioridades, pintada con los colores de estado (Cargando, Templando, En espera, Descarga, Sin lectura, Forzado, Apagado; rayado cuando no hay datos). Por defecto muestra **el día de hoy completo, de 00:00 a 24:00**, con el eje del día entero (las horas que aún no han llegado quedan vacías), para ver de un vistazo la noche y la mañana. También se puede elegir «Últimas 24 h» o un día completo de los que guarda el historial de Home Assistant (10 días por defecto). Se lee del historial oficial de Home Assistant (los sensores de estado de cada consumidor): GausSolar no guarda nada aparte. Al pasar el ratón por una barra se ven el estado y las horas.
- **Altas y cambios de consumidores:** se hacen en el formulario oficial de Home Assistant (Ajustes → Dispositivos y servicios → GausSolar), no en el panel. El panel tiene un botón «Añadir o editar consumidores» que lleva allí. Así hay un único formulario, con las comprobaciones y los selectores de Home Assistant.
- **Panel de Energía (dispositivos individuales):** al dar de alta un consumidor, GausSolar lo añade solo a Energía → Dispositivos individuales, con su nombre.
  - **Con medidor propio:** se usa el contador de kWh del mismo aparato y del mismo canal que el medidor de consumo elegido (por ejemplo, la pinza del Shelly), con su potencia en tiempo real. Si ese contador viene desactivado de fábrica, GausSolar lo activa para que empiece a guardar históricos (el historial empieza en ese momento). Solo se activa el contador de kWh consumidos: ni tensión, ni corriente, ni factor de potencia, ni la energía devuelta, ni otros canales. Si lo desactivaste tú a mano, se respeta.
  - **Sin medidor propio** (sin medidor, o un medidor compartido con otros consumidores): GausSolar crea un contador estimado, «Energía estimada» = potencia nominal × tiempo con el relé encendido.
  - **Incluido en:** campo opcional del formulario para elegir el medidor que ya lo contiene (por ejemplo, el de una planta), para que el diagrama de flujo no lo cuente dos veces. Ese medidor tiene que estar ya en Dispositivos individuales. Casi siempre se deja vacío; el formulario no deja elegir el contador del propio consumidor.
  - **Lo que es tuyo se respeta:** si el contador ya estaba en Energía, no se duplica ni se toca. Si quitas a mano una entrada que puso GausSolar, no se vuelve a poner. Al borrar un consumidor (o GausSolar entero) se quitan solo las entradas que añadió GausSolar.
  - Los ajustes de Energía no son una función oficial para integraciones: si un cambio de Home Assistant lo impide, GausSolar deja un aviso en el registro y sigue funcionando.

## Modelo de datos

### Entradas globales (una vez por instalación)

Se piden al instalar GausSolar y se pueden cambiar después con «Reconfigurar» (por ejemplo, al añadir un inversor). El formulario comprueba que cada sensor existe y tiene la unidad correcta; un sensor no disponible se acepta si su unidad es conocida.

| Campo | Tipo | Obligatorio | Reglas |
|---|---|---|---|
| Producción solar | Lista de entidades `sensor` (una o varias) | Sí, al menos una | El selector solo ofrece sensores con `device_class: power`. Unidad W o kW; internamente se trabaja en W. Si hay varios, se suman. Puede ser el inversor o un medidor propio en la línea de producción. Si no está disponible, nunca vale cero: no se arranca nada nuevo. Con varios sensores, basta con que uno no esté disponible para que la producción total se considere no disponible. |
| Batería | Entidad `sensor` (% de carga) | No | El selector solo ofrece sensores con `device_class: battery` y se exige la unidad %. Sin sensor de batería no se aplican las reglas de batería baja. Si el sensor existe pero no está disponible, se trata como batería baja: se aplica el límite de cargas simultáneas con batería baja (por defecto 1 carga a la vez). |
| Consumo base | Número (W) | Sí | Potencia fija de la casa que no gestiona GausSolar. Configurable. |
| Umbral de batería baja | Número (%) | Sí | Por defecto 50 %. Solo se usa si hay sensor de batería. |
| Cargas simultáneas con batería baja | Número entero | Sí | Por defecto 1. |
| Hora de reinicio de ciclo | Hora | Sí | Por defecto 06:00. |
| Tolerancia a bajadas antes de encender | Minutos | Sí | Por defecto 1. Una bajada de producción o de lectura de esta duración o menos no reinicia la espera de 10 minutos. |
| Factor de margen de arranque | Número | Sí | Por defecto 1,25. El mismo para todas las cargas. Mínimo 1,0 (relación 1 a 1). |
| Espera con producción no disponible | Minutos | Sí | Por defecto 5. Pasado este tiempo se apaga todo lo encendido a la vez. |
| Gracia de la regla de 1/10 | Minutos | Sí | Por defecto 1. Tiempo tras encender antes de vigilar el consumo. |
| Duración de la regla de 1/10 | Minutos | Sí | Por defecto 1. Tiempo seguido por debajo del 10 % para pasar a Descarga. |
| Tolerancia a lecturas inválidas de un consumidor | Minutos | Sí | Por defecto 1. Pasado este tiempo, el consumidor pasa a Sin lectura. |

### Por consumidor

Cada consumidor se da de alta con el botón «Añadir consumidor» de la página de GausSolar y se puede editar o borrar después. Cada consumidor es individual y exclusivo; más adelante se podrán agrupar, pero cada uno seguirá siendo independiente. El alta solo recoge cómo está conectado el aparato y parte de su **dispositivo** de Home Assistant (por ejemplo, su Shelly), en cuatro pasos:

1. **Qué y cuál:** tipo (carga resistiva o acumulador), nombre, zona y dispositivo.
2. **Relé, medidor y potencia:** se proponen el relé y el medidor del dispositivo; se pueden cambiar. La potencia nominal aparece vacía y hay que escribirla.
3. **Sonda interna** (solo acumuladores): se elige entre las sondas de temperatura del dispositivo (nunca la temperatura del propio chip), cada una con su lectura de ese momento, o «No tiene sonda interna». Como los formularios de Home Assistant no se actualizan solos, la opción «Volver a leer las temperaturas» muestra de nuevo el paso con lecturas frescas: se toca una sonda con la mano y se ve cuál sube. Si una sonda está al menos 10 °C más caliente que las demás, se propone como interna.
4. **Sonda de ambiente** (solo acumuladores, opcional): cualquier sonda de temperatura que no sea interna; se propone por eliminación la otra sonda del dispositivo. Puede ser una sonda propia de la habitación, más precisa.

Los desplegables ocultan lo que no se puede elegir: los relés de otros consumidores; las sondas internas de otros consumidores (y las que otros usan como ambiente) en el paso 3; todas las sondas internas en el paso 4. El medidor y la sonda de ambiente sí se pueden compartir. Al editar un consumidor, sus propias entidades siguen apareciendo. Unidades: W o kW en el medidor, °C en las sondas.

| Campo | Tipo | Obligatorio | Reglas |
|---|---|---|---|
| Nombre | Texto | Sí | Por ejemplo, «Radiador 3». |
| Zona | Zona de Home Assistant | No | Para ordenar y agrupar en el panel. |
| Tipo | Carga resistiva o acumulador | Sí | **Carga resistiva:** termo o radiador sencillo; solo relé y medidor, siempre en Carga. **Acumulador:** radiador de acumulación; si tiene sonda interna, se puede templar. El aire acondicionado se añade en una fase posterior como tercer tipo, junto con su medidor compartido y el control por `climate`. |
| Dispositivo | Dispositivo de Home Assistant | Sí | El que tiene el relé (por ejemplo, su Shelly). Sirve para proponer el relé, el medidor y las sondas. |
| Qué lo enciende | Entidad `switch` (relé) o, en aires, `climate` | Sí | Un relé pertenece a un solo consumidor. |
| Medidor de consumo | Entidad `sensor` con `device_class: power` | Casi siempre | Se puede compartir entre consumidores (en aires, reparto 1/N). En radiadores y termo se recomienda propio. Sin medidor no se aplica la regla de 1/10. |
| Sonda interna | Entidad `sensor` de temperatura (°C) del dispositivo | No (solo acumuladores) | Exclusiva de un consumidor. Permite templar desde el panel y mostrar la temperatura; un acumulador sin sonda interna solo funciona en Carga. Lectura inválida por encima de 125 °C o no disponible. |
| Sonda de ambiente | Entidad `sensor` de temperatura (°C) | No (solo acumuladores) | Se muestra en el termostato de la habitación, junto a la consigna; puede estar en otra zona y compartirse. Nunca una sonda interna. |
| Potencia nominal | Número (W) | Sí | Aparece vacía. Mínimo **500 W**: por debajo, el formulario da un error. |
| Finalidad | Carga o Templar | No se pide en el alta | Se elige en el panel, solo para acumuladores, junto con el objetivo de templado (30, 60, 90 o 125 °C). Por defecto, Carga. |
| Modo | Automático, Forzado o Apagado | Sí | No se pide en el alta: se cambia en el día a día desde el termostato (acumuladores) o el desplegable «Modo» (cargas resistivas), y en el futuro desde el panel. Vuelve a Automático en el reinicio de ciclo. |
| Umbral de la regla de 1/10 | Porcentaje | No se pide en el alta | Se guarda con el 10 % por defecto y se podrá personalizar desde el panel. Al editar el consumidor se conserva el valor que tenga. |
| Consigna de la habitación | Número (°C) | No se pide en el alta | Solo acumuladores. Se guarda con 23 °C por defecto y se cambia en el termostato del acumulador. Es informativa: no limita el funcionamiento. Una carga resistiva (por ejemplo, un termo) no la tiene. |

La prioridad no se escribe a mano: sale del orden en el panel de prioridades de GausSolar (arrastrando o con flechas, y pulsando Guardar). El nuevo orden se aplica al momento, sin apagar nada: lo que está encendido sigue encendido y, si cambia el siguiente en la lista, su espera de 10 minutos empieza de nuevo. El orden se guarda y se conserva tras un reinicio. Un consumidor nuevo entra al final de la lista; mientras no se ordene, la prioridad es el orden de alta.

## Tipos de carga (qué se define en cada instancia)

Cada instancia define: relé o interruptor que se activa, sensor de consumo (casi siempre) y, **opcionalmente**, una sonda de temperatura (interna, de ambiente o ninguna). La sonda de ambiente puede estar en otra zona distinta de la del radiador.

| Tipo | Ejemplo | Cómo funciona |
|---|---|---|
| Termo | Termo eléctrico | Solo relé y medidor. Su termostato corta al llegar a temperatura y el consumo cae (regla de 1/10). |
| Radiador sencillo | Radiador 1, radiador 2 | Solo relé y medidor, sin sonda interna. Se enciende con excedente y **funciona hasta que deja de consumir** (regla de 1/10). No hay temperatura objetivo: el fin es aportar calor a la casa, no climatizar. |
| Acumulador con sonda interna | Radiador 3 a radiador N | Dos finalidades excluyentes: **Carga** (hasta que su termostato corte por consumo) y **Templar** (objetivo de temperatura interna de 30, 60, 90 o 125 °C, para aprovechar excedente y evitar humedades y olores). La sonda interna solo manda en el templar. Una sonda externa o un sensor de ambiente inalámbrico sirve como referencia de la habitación. Una lectura inválida detiene el templar. |
| Aire acondicionado (fase posterior) | Split de una habitación o multisplit | Control por la entidad `climate`. El consumo se mide con un medidor o pinza, solo lectura. |

Regla de prioridad: para **aportar calor**, el excedente va siempre primero a los acumuladores. Los aires se usan para **frío** en verano.

## Aclaraciones y puntos a validar en pruebas

1. **Cargador del coche.** "Radiadores primero" significa que el consumo del cargador **no se descuenta** al decidir si arrancan los radiadores, porque el cargador cede al seguir el excedente. Hay que comprobar en real cuánto tarda el cargador en reaccionar y si la batería o la red absorben ese retardo.
2. **Regla de 1/10 con gracia de 1 minuto.** Es una elección rápida. Si en las pruebas hay falsos cortes al arrancar, se sube la gracia.

## Lecciones de un sistema anterior basado en sondeo (Node-RED)

**Cómo funcionaba**
- Cada 3 segundos leía la producción solar (p. ej. `sensor.pv_power`), un interruptor de seguridad (p. ej. `input_boolean.gaussolar_stop`) y, por cada radiador, unos 14 datos: consumo, temperaturas, modo, prioridad, estado de carga y contador.
- Número de cargas permitidas = el menor entre la parte entera de `(producción - potencia reservada) / potencia por paso` y el límite configurado.
- Se ordenaba por prioridad (número menor primero). Cada ciclo partía con todos los relés apagados y solo encendía los que cabían.
- Modos por radiador: 0 apagado, 1 automático, 2 forzado encendido.
- Un radiador en carga esperaba 15 s. Después, si consumía más de 50 W y su sonda interna no superaba el máximo del rango, seguía. Si no, se marcaba como cargado y quedaba en descarga hasta el reinicio.
- Rangos de trabajo: 30-60 °C, 60-90 °C y 90-120 °C. El máximo es donde para de cargar; el mínimo solo servía para un reencendido que estaba desactivado. Las cargas sin sonda usaban una temperatura interna ficticia y paraban solo por consumo.
- Reinicio diario y al pulsar RESET: marca todos como pendientes de carga.
- Datos que se leían pero **no se usaban**: la potencia nominal (fija para todos), las temperaturas ambiente mínima, máxima y real, y la batería.

**Causas probables de los cuelgues y errores**
1. Uniones (`join`) con número fijo de mensajes y sin tiempo de espera: si un sensor no respondía, el ciclo quedaba esperando o se descuadraba.
2. Más de cien lecturas y 10 órdenes a relés cada 3 segundos.
3. Errores de configuración por carga (una potencia leída como booleano, una sonda interna apuntando al sensor de ambiente) que el sistema no detectaba.
4. Los forzados no ocupaban hueco, y la comprobación de seguridad recorría por identificador, no por prioridad.
5. El reencendido horario no podía activarse nunca, porque el contador se ponía a 0.
6. Un comentario del propio código reconoce que a veces entraba "basura" en las variables.
7. Un radiador tenía sus sensores en "no disponible": es un caso real para la regla de lecturas inválidas (no se debe tratar como frío).

**Para el nuevo diseño**
- Modos por instancia: apagado, automático y forzado encendido. El forzado ocupa un hueco.
- Potencia nominal propia de cada instancia y corte por 1/10, en lugar del umbral fijo de 50 W.
- Funcionamiento por cambios de estado, enviando órdenes solo cuando algo cambia, no cada 3 segundos.

## Funciones futuras (acordadas, sin implementar)

Ideas revisadas el 13-12-2026 tras las primeras pruebas reales. Se harán en próximas versiones; cada una se detallará y se probará por separado.

| Tema | Decisión |
|---|---|
| Filosofía de calefacción | En casas con poco aislamiento, un acumulador cargado a tope mantiene el calor más que varios a medias: puede aguantar varios días sin sol. Por eso se **concentra el calor**: la prioridad estricta y el modo **Carga** (hasta que corta el termostato físico del radiador) son el uso recomendado para acumuladores; **Templar** queda para habitaciones vacías (humedades). Se **descartan** «saltarse la cola si la siguiente no cabe» y «primero la habitación más fría», porque repartirían el calor. |
| Límite de corriente por circuito | Se podrá definir un **circuito** (por ejemplo, una planta) con un medidor que mide todo su consumo, incluido el que no gestiona GausSolar (cocina, enchufes), un **límite en amperios** y los consumidores que cuelgan de él. **Antes de encender** un consumidor del circuito, GausSolar comprueba que lo medido más su potencia nominal no pasa del límite; si no cabe, queda en espera aunque haya excedente. Si lo medido se acerca al límite (propuesta: 90 % durante unos 5 s), **corta rápido**: primero las cargas resistivas (la última que entró, primero) y el **aire acondicionado en último lugar**. Los forzados también se cortan: la seguridad de la instalación va antes. Lo cortado pasa a En espera y vuelve con la regla normal. Si el medidor del circuito no responde, no se enciende nada nuevo en él, pero no se apaga lo encendido. Solo protege del disparo **térmico** del magnetotérmico (sobrecarga, tarda segundos o minutos), no del magnético (cortocircuito, instantáneo). El mismo mecanismo servirá para no pasar de la **potencia contratada**. |
| Por qué en GausSolar y no en Home Assistant | El panel de Energía de Home Assistant solo **mide**: un medidor puede contener a otros, pero no admite un límite ni actúa sobre nada. Una automatización aparte que apagara relés chocaría con GausSolar, que es el único árbitro de sus relés y tomaría ese apagado como una orden manual. Por eso el límite vive dentro de GausSolar. |
| Forzado con tiempo | Al forzar, elegir la duración (por ejemplo 1 h, 2 h o hasta el reinicio de ciclo) y volver a Automático al acabar, para que un forzado olvidado no vacíe la batería ni tire de red. |
| Aviso de avería | Avisar (notificación) si un consumidor recibe la orden de encender y no consume, o si su relé o su sonda dejan de responder. |
| Previsión solar y tarifa | Se usará la previsión de producción y, con la «fuente de control», la red en horas baratas (PVPC) como opción manual y limitada. Con la filosofía de concentrar el calor, la previsión servirá sobre todo para decidir cuándo empezar, no para repartir. |
| Resumen diario | **No se hará**: la pestaña de Energía de Home Assistant ya lo muestra por consumidor. |

## Pendiente de decidir

Nada pendiente por ahora. (El nombre GausSolar, dominio `gaussolar`, está comprobado como libre en GitHub y HACS.)
