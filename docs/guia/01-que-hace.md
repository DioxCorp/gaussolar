# 1. Qué hace GausSolar

[← Índice](README.md) · [Siguiente: Python mínimo →](02-python-minimo.md)

## El problema

Las placas solares producen más de lo que la casa gasta a ciertas horas. Ese
sobrante (el **excedente**) se regala a la red o se desperdicia. GausSolar lo
aprovecha encendiendo aparatos que acumulan calor: **radiadores de
acumulación**, **radiadores sencillos** y **termos**.

## La cuenta que hace

GausSolar conoce tres cosas:

- **Producción**: lo que dan ahora las placas (uno o varios sensores de
  potencia, que suma).
- **Consumo base**: un número fijo, en vatios, que representa lo que la casa
  gasta siempre (nevera, router…). Se configura una vez.
- **Lo ya comprometido**: la potencia nominal de los aparatos que GausSolar ya
  tiene encendidos.

Para encender **el siguiente** aparato de la lista, exige:

```
producción ≥ consumo base + lo ya comprometido + 1,25 × potencia del nuevo
```

El **1,25** es un margen de seguridad (un 25 % más de lo que gasta el aparato
nuevo). Y no basta con que se cumpla un instante: tiene que cumplirse **durante
10 minutos seguidos**. Si en esos 10 minutos pasa una nube de menos de 1 minuto,
se perdona.

Para **apagar**: si la producción no llega para cubrir `consumo base + lo
comprometido` durante **1 minuto**, apaga **el último que encendió** (el último
en entrar es el primero en salir; en inglés se llama *LIFO*). Si sigue sin
llegar, al minuto siguiente apaga otro, y así.

## La cola de prioridades

Los aparatos (los **consumidores**) están en una lista ordenada. Siempre se
enciende el primero de la lista que esté esperando; nunca se salta a uno de más
abajo aunque gaste menos. Así el calor se concentra (un radiador cargado del
todo aguanta más que tres a medias). El orden se cambia en el panel de
GausSolar arrastrando las tarjetas.

## Los estados de un consumidor

Lo que verás en el panel y en el sensor `sensor.<nombre>_state`:

| Estado | Qué significa |
|---|---|
| **Cargando** | Encendido con excedente, en modo Carga. |
| **Templando** | Encendido con excedente, en modo Templar (todavía no ha llegado a su temperatura). |
| **En espera** | Quiere funcionar pero ahora no hay excedente. |
| **Descarga** | Ha terminado por hoy (está lleno o ha llegado a su temperatura). Deja el hueco al siguiente. Vuelve a En espera a las 06:00. |
| **Sin lectura** | Falla un sensor que necesita. Se apaga y se salta su turno. |
| **Forzado** | Encendido a mano, pase lo que pase. Ocupa hueco. |
| **Apagado** | Apagado a mano. |

## ¿Cómo sabe que un radiador está lleno? La regla de 1/10

Un radiador de acumulación tiene su propio termostato: cuando está lleno, corta
y deja de gastar. GausSolar lo nota con el **medidor de consumo**: si después
del primer minuto encendido el consumo baja del **10 %** de su potencia nominal
durante **1 minuto**, entiende que ha terminado, lo apaga y lo pasa a
**Descarga**. Así el hueco queda libre para el siguiente.

## Carga o Templar (solo acumuladores con sonda interna)

- **Carga**: carga hasta que corta su propio termostato (la regla de 1/10). Es
  lo recomendado.
- **Templar**: para habitaciones vacías, solo para evitar humedades. Se elige
  un **rango** de la sonda interna del radiador: 30–60, 60–90 o 90–120 °C.
  - En **Automático** solo cuenta el techo: al llegar (por ejemplo a 90 °C)
    pasa a Descarga hasta las 06:00.
  - En **Forzado** funciona como un termostato, haya sol o no: calienta hasta
    el techo, descansa hasta bajar del suelo, y repite. Esto no se reinicia a
    las 06:00.

## Los modos (lo que elige el usuario)

| Modo | Qué hace |
|---|---|
| **Automático** | GausSolar decide según el excedente. |
| **Forzado** | Encendido siempre (ocupa hueco en la cuenta). Vuelve a Automático a las 06:00, salvo Forzado + Templar. |
| **Apagado** | Apagado siempre. Vuelve a Automático a las 06:00. |

En los radiadores de acumulación el modo se elige con su **termostato** en Home
Assistant (Auto = Automático, Calor = Forzado, Apagado). En el resto, con un
desplegable "Modo".

Además hay un interruptor general, **Automático / Parado**:

- **Parado** (es lo que trae una instalación nueva): GausSolar apaga una vez
  todos los relés y a partir de ahí **no toca nada**. Solo mira y apunta lo que
  *habría hecho*. Sirve para probar sin riesgo.
- **Automático**: GausSolar manda sobre los relés.

## Batería

Si hay un sensor de batería y baja del **50 %** (o deja de dar lectura), solo
se permite **un** consumidor encendido a la vez; si hay más, se apagan de uno
en uno, el último primero.

## El reinicio de ciclo (06:00)

Cada día a las 06:00 los consumidores en **Descarga** vuelven a **En espera**, y
los modos Forzado y Apagado vuelven a Automático (salvo Forzado + Templar).

## Lecturas que fallan

Una lectura que falla **nunca** se interpreta como "frío" ni como "cero":

- Si falla la producción más de 5 minutos, se apaga todo.
- Si falla el medidor o la sonda de un consumidor más de 1 minuto, ese
  consumidor pasa a **Sin lectura**, se apaga y el turno pasa al siguiente.

Todas estas cifras (10 min, 1 min, 1,25, 50 %, 06:00…) están acordadas y
explicadas en [`docs/DECISIONES.md`](../DECISIONES.md).
