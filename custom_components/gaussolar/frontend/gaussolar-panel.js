// GausSolar panel: priority order of the consumers, with their live state.
// Plain web component, no build step and no third-party cards. It follows
// the user's Home Assistant theme through its CSS variables.

const TEXT = {
  es: {
    title: "Prioridades",
    intro:
      "Arrastra desde los puntitos para ordenar. El primero de la lista es el primero en arrancar cuando hay excedente y el último en apagarse.",
    save: "Guardar",
    saved: "Guardado",
    undo: "Deshacer",
    manage: "Consumidores",
    automatic: "Automático",
    seasonHeat: "Modo calor",
    badWeather: "Mal tiempo previsto: en el próximo reinicio de ciclo, los forzados siguen en Forzado.",
    cheapGrid: "Red barata: los acumuladores en Carga y las cargas resistivas pueden encenderse con la red, sin pasar de la potencia contratada.",
    peakStop: "Precio de pico: todo apagado salvo los aires acondicionados. Los forzados vuelven a encenderse al acabar.",
    seasonCool: "Modo frío",
    seasonLabel: "Modo general",
    seasonHeatText: "Calor: funcionan los acumuladores y los aires acondicionados, en Calor.",
    seasonCoolText: "Frío: todos los aires pasan a Frío y todos los acumuladores a Apagado. Las cargas resistivas (termo, piscina) siguen igual.",
    confirmCool: "¿Pasar a modo frío? Todos los aires acondicionados pasarán a Frío y todos los acumuladores a Apagado.",
    confirmHeat: "¿Pasar a modo calor? Todos los aires acondicionados pasarán a Calor y los acumuladores apagados volverán a Automático.",
    stopped: "Parado",
    automaticText: "GausSolar enciende y apaga los consumidores según el excedente.",
    stoppedText: "GausSolar no toca ningún relé: solo observa y registra lo que haría. Puedes encender los consumidores a mano.",
    stop: "Parar automatismo",
    resume: "Encender automatismo",
    confirmResume: "GausSolar tomará el control de los relés. Los que estén encendidos a mano pasarán a Forzado. ¿Continuar?",
    relayOn: "relé encendido",
    relayOff: "relé apagado",
    wouldOn: "GausSolar lo encendería",
    wouldOff: "GausSolar lo apagaría",
    waitingRoom: "esperando sitio en la red",
    history: "Historial",
    historyText: "Mismo orden que la lista. Pasa el ratón por encima para ver más.",
    today: "Hoy",
    last24: "Últimas 24 h",
    noData: "Sin datos",
    log: "Registro de datos",
    logText: "Un archivo por día con lo que GausSolar ve y decide minuto a minuto. Se guardan 7 días.",
    download: "Descargar",
    noLog: "Todavía no hay registro: se escribe cada minuto.",
    production: "Producción",
    committed: "Comprometida",
    baseLoad: "Consumo base",
    baseMeasured: "Consumo base medido",
    battery: "Batería",
    atOnce: "Cargas a la vez",
    grid: "Red",
    overLimit: "al límite",
    noLimit: "Sin límite",
    noBattery: "Sin batería",
    low: "baja",
    drag: "Arrastrar para ordenar (o flechas del teclado):",
    legend: "Colores de estado",
    empty: "Todavía no hay consumidores. Añádelos en Ajustes → Dispositivos y servicios → GausSolar.",
    notLoaded: "GausSolar no está en marcha.",
    saveError: "No se pudo guardar el orden",
    resistive_load: "Carga resistiva",
    storage_heater: "Acumulador",
    air_conditioner: "Aire acondicionado",
    acModes: { heat: "Calor", cool: "Frío" },
    acMode: "Modo del aire",
    acModeError: "No se pudo cambiar el modo del aire",
    acRunning: { heat: "Calentando", cool: "Enfriando" },
    setpoint: "consigna",
    room: "hab.",
    internal: "int.",
    purpose: "Finalidad",
    charge: "Carga",
    temper: "Templar",
    purposeError: "No se pudo cambiar la finalidad",
    modes: { auto: "Automático", forced: "Forzado", off: "Apagado" },
    changeMode: "Cambiar el modo de",
    modeError: "No se pudo cambiar el modo",
    tabState: "Estado",
    tabSettings: "Ajustes",
    settingsTitle: "Ajustes",
    settingsIntro: "Valores de toda la instalación. Al guardar, GausSolar se recarga con ellos; los consumidores encendidos siguen encendidos.",
    times: "Tiempos",
    startup: "Arranque",
    contract: "Potencia contratada",
    contractText: "Con el medidor de red configurado, GausSolar no enciende ningún consumidor que haga pasar la red de la potencia contratada menos el margen, y si se pasa apaga uno cada pocos segundos (primero los automáticos, luego los forzados, los aires al final). 0 = sin límite.",
    noGridText: "No hay medidor de red configurado (Ajustes de la integración): este límite no se aplica.",
    batteryTiers: "Batería",
    ranges: "Rangos de Templar",
    rangesText: "Las tres opciones del desplegable «Finalidad». Cambiarlas afecta a todos los acumuladores que las usan.",
    batteryText: "Cuántos consumidores pueden estar encendidos a la vez según la carga de la batería. Los forzados cuentan, salvo uno lleno que no consume.",
    noBatteryText: "No hay sensor de batería configurado: estos tramos no se aplican.",
    tierBelow: "Por debajo de",
    tierLoads: "a la vez",
    check: "revisa",
    tierRest: "A partir del segundo umbral: sin límite.",
    range: "Rango",
    from: "de",
    to: "a",
    byDefault: "Por defecto",
    restoreDefaults: "Valores por defecto",
    settingsSaved: "Guardado. GausSolar se ha recargado con los nuevos ajustes.",
    settingsUnchanged: "No había cambios que guardar.",
    settingsError: "No se pudo guardar",
    loading: "Cargando…",
    fields: {
      start_delay_min: ["Espera para encender", "min", "Minutos seguidos con excedente antes de encender el siguiente consumidor."],
      handover_delay_min: ["Espera en un relevo", "min", "Cuando un consumidor termina por sí solo, el siguiente solo espera esto."],
      stop_delay_min: ["Corte por falta de producción", "min", "Minutos seguidos sin producción suficiente antes de apagar el último que entró."],
      start_dip_tolerance_min: ["Tolerancia a bajadas", "min", "Una bajada de producción de esta duración o menos no reinicia la espera."],
      compressor_rest_min: ["Pausa del compresor", "min", "Aires acondicionados: cuando se apagan todas las unidades de un compresor, ninguna vuelve a encenderse hasta pasado este tiempo."],
      contracted_power_w: ["Potencia contratada", "W", "La de tu contrato de luz (la del periodo más bajo si tienes dos)."],
      contract_safety_w: ["Margen de seguridad", "W", "GausSolar se queda siempre este margen por debajo de la potencia contratada."],
      overload_cut_s: ["Tiempo de corte", "s", "Cuánto tiempo seguido por encima del límite antes de apagar un consumidor."],
      base_load_w: ["Consumo base", "W", "Lo que gasta la casa sin contar los consumidores de GausSolar."],
      measured_base_from_pct: ["Consumo base medido desde", "%", "Con la batería a este nivel o más, GausSolar mide lo que gasta la casa (media de 5 minutos) y lo usa en lugar del consumo base fijo. 0 = no medirlo. Necesita la batería y la red en el panel de Energía."],
      start_margin: ["Margen de arranque", "×", "Para encender, el excedente debe cubrir la potencia del consumidor multiplicada por este número, además de lo ya encendido."],
    },
    states: {
      charging: "Cargando",
      tempering: "Templando",
      waiting: "En espera",
      discharged: "Descarga",
      forced: "Forzado",
      off: "Apagado",
      no_reading: "Sin lectura",
    },
  },
  en: {
    title: "Priorities",
    intro:
      "Drag by the dots to reorder. The first in the list is the first to start when there is surplus and the last to switch off.",
    save: "Save",
    saved: "Saved",
    undo: "Undo",
    manage: "Consumers",
    automatic: "Automatic",
    seasonHeat: "Heat mode",
    badWeather: "Bad weather forecast: forced loads stay Forced at the next cycle reset.",
    cheapGrid: "Cheap grid: storage heaters in Charge and resistive loads may run on the grid, within the contracted power.",
    peakStop: "Price peak: everything off except the air conditioners. Forced loads come back on afterwards.",
    seasonCool: "Cool mode",
    seasonLabel: "Season",
    seasonHeatText: "Heat: storage heaters and air conditioners (in Heat) run.",
    seasonCoolText: "Cool: every air conditioner goes to Cool and every storage heater to Off. Resistive loads (water heater, pool) are left alone.",
    confirmCool: "Switch to cool mode? Every air conditioner goes to Cool and every storage heater to Off.",
    confirmHeat: "Switch to heat mode? Every air conditioner goes to Heat and storage heaters in Off go back to Automatic.",
    stopped: "Stopped",
    automaticText: "GausSolar switches the consumers on and off with the surplus.",
    stoppedText: "GausSolar touches no relay: it only watches and logs what it would do. You can switch the consumers by hand.",
    stop: "Stop automation",
    resume: "Start automation",
    confirmResume: "GausSolar will take control of the relays. Those switched on by hand become Forced. Continue?",
    relayOn: "relay on",
    relayOff: "relay off",
    wouldOn: "GausSolar would switch it on",
    wouldOff: "GausSolar would switch it off",
    waitingRoom: "waiting for room on the grid",
    history: "History",
    historyText: "Same order as the list. Hover over a bar for details.",
    today: "Today",
    last24: "Last 24 h",
    noData: "No data",
    log: "Data log",
    logText: "One file per day with what GausSolar sees and decides, minute by minute. Kept for 7 days.",
    download: "Download",
    noLog: "No log yet: it is written every minute.",
    production: "Production",
    committed: "Committed",
    baseLoad: "Base load",
    baseMeasured: "Measured base load",
    battery: "Battery",
    atOnce: "Loads at once",
    grid: "Grid",
    overLimit: "at the limit",
    noLimit: "No limit",
    noBattery: "No battery",
    low: "low",
    drag: "Drag to reorder (or keyboard arrows):",
    legend: "State colours",
    empty: "No consumers yet. Add them in Settings → Devices & services → GausSolar.",
    notLoaded: "GausSolar is not running.",
    saveError: "Could not save the order",
    resistive_load: "Resistive load",
    storage_heater: "Storage heater",
    air_conditioner: "Air conditioner",
    acModes: { heat: "Heat", cool: "Cool" },
    acMode: "Air conditioner mode",
    acModeError: "Could not change the air conditioner mode",
    acRunning: { heat: "Heating", cool: "Cooling" },
    setpoint: "setpoint",
    room: "room",
    internal: "int.",
    purpose: "Purpose",
    charge: "Charge",
    temper: "Temper",
    purposeError: "Could not change the purpose",
    modes: { auto: "Automatic", forced: "Forced", off: "Off" },
    changeMode: "Change the mode of",
    modeError: "Could not change the mode",
    tabState: "Status",
    tabSettings: "Settings",
    settingsTitle: "Settings",
    settingsIntro: "Values for the whole installation. On save, GausSolar reloads with them; consumers that are on stay on.",
    times: "Times",
    startup: "Start",
    contract: "Contracted power",
    contractText: "With the grid meter set up, GausSolar starts no consumer that would take the grid above the contracted power minus the margin, and if it goes over it switches one off every few seconds (automatic first, then forced, air conditioners last). 0 = no limit.",
    noGridText: "No grid meter is set up (integration settings): this limit does not apply.",
    batteryTiers: "Battery",
    ranges: "Templar ranges",
    rangesText: "The three choices of the Purpose list. Changing them affects every storage heater that uses them.",
    batteryText: "How many consumers may be on at once, by battery charge. Forced ones count, except a full one that draws nothing.",
    noBatteryText: "No battery sensor is configured: these tiers do not apply.",
    tierBelow: "Below",
    tierLoads: "at once",
    check: "check",
    tierRest: "From the second threshold: no limit.",
    range: "Range",
    from: "from",
    to: "to",
    byDefault: "Default",
    restoreDefaults: "Default values",
    settingsSaved: "Saved. GausSolar has reloaded with the new settings.",
    settingsUnchanged: "There was nothing to save.",
    settingsError: "Could not save",
    loading: "Loading…",
    fields: {
      start_delay_min: ["Wait before starting", "min", "Minutes in a row with surplus before the next consumer starts."],
      handover_delay_min: ["Wait on a handover", "min", "When a consumer finishes on its own, the next one only waits this long."],
      stop_delay_min: ["Cut for low production", "min", "Minutes in a row without enough production before the last one started is switched off."],
      start_dip_tolerance_min: ["Dip tolerance", "min", "A production dip this long or shorter does not restart the wait."],
      compressor_rest_min: ["Compressor rest", "min", "Air conditioners: once every unit of a compressor is off, none starts again before this time."],
      contracted_power_w: ["Contracted power", "W", "The one in your electricity contract (the lowest period's if you have two)."],
      contract_safety_w: ["Safety margin", "W", "GausSolar always stays this far below the contracted power."],
      overload_cut_s: ["Cut time", "s", "How long above the limit, without a break, before a consumer is switched off."],
      base_load_w: ["Base load", "W", "What the house uses, not counting GausSolar's consumers."],
      measured_base_from_pct: ["Measured base load from", "%", "With the battery at this level or above, GausSolar measures what the house uses (5-minute average) and uses it instead of the fixed base load. 0 = never measure it. Needs the battery and the grid in the Energy dashboard."],
      start_margin: ["Start margin", "×", "To start, the surplus must cover the consumer's power multiplied by this number, on top of what is already on."],
    },
    states: {
      charging: "Charging",
      tempering: "Tempering",
      waiting: "Waiting",
      discharged: "Discharged",
      forced: "Forced",
      off: "Off",
      no_reading: "No reading",
    },
  },
};

const STATE_COLORS = {
  charging: "#EA580C",
  tempering: "#F59E0B",
  waiting: "#7f7f7f", // grey: nothing happening, barely above the empty track
  discharged: "#0284C7",
  forced: "#7C3AED",
  off: "#374151",
  no_reading: "#DC2626",
};

const STYLE = `
:host {
  display: block;
  min-height: 100vh;
  background: var(--primary-background-color, #111111);
  color: var(--primary-text-color, #e1e1e1);
  font-family: var(--paper-font-body1_-_font-family, Roboto, system-ui, sans-serif);
  --gs-card: var(--ha-card-background, var(--card-background-color, #1c1c1c));
  --gs-border: var(--divider-color, rgba(225, 225, 225, 0.12));
  --gs-muted: var(--secondary-text-color, #9e9e9e);
  --gs-primary: var(--primary-color, #03a9f4);
  --gs-radius: var(--ha-card-border-radius, 12px);
}
.toolbar {
  display: flex; align-items: center; gap: 4px; height: 56px; padding: 0 12px;
  background: var(--app-header-background-color, var(--primary-background-color, #111111));
  color: var(--app-header-text-color, var(--primary-text-color, #e1e1e1));
  border-bottom: 1px solid var(--app-header-border-bottom, var(--gs-border));
  box-sizing: border-box; font-size: 20px;
}
.toolbar .logo { width: 32px; height: 32px; margin-left: 4px; }
.toolbar .name { margin-left: 8px; }
main { max-width: 920px; margin: 0 auto; padding: 24px 16px 48px; display: flex; flex-direction: column; gap: 20px; }
header { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; align-items: stretch; }
header .intro-block { grid-column: 1 / span 2; display: flex; flex-direction: column; gap: 14px; justify-content: flex-end; }
@media (max-width: 640px) { header { grid-template-columns: minmax(0, 1fr); } header .intro-block { grid-column: 1; } .actions { gap: 8px; flex-wrap: nowrap; } .actions .pill { padding: 0 12px; } }
h1 { margin: 0; font-size: 28px; font-weight: 400; }
.intro { margin: 6px 0 0; font-size: 14px; line-height: 1.5; color: var(--gs-muted); max-width: 560px; }
.actions { display: flex; gap: 10px; flex-wrap: wrap; }
button { font-family: inherit; }
.pill { height: 40px; min-width: 44px; padding: 0 20px; border-radius: 20px; font-size: 14px; font-weight: 500; cursor: pointer; }
.pill.outline { border: 1px solid var(--outline-color, #5f5f5f); background: transparent; color: var(--gs-primary); }
.pill.filled { border: none; background: var(--gs-primary); color: var(--text-primary-color, #fff); }
.pill.manage { display: inline-flex; align-items: center; gap: 8px; padding: 0 16px; }
.pill.manage span { display: flex; }
.pill:disabled { opacity: 0.45; cursor: default; }
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }
@media (max-width: 640px) { .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.card { background: var(--gs-card); border: 1px solid var(--gs-border); border-radius: var(--gs-radius); }
.stat { padding: 14px 16px; }
.stat .label { font-size: 12px; color: var(--gs-muted); }
.stat .value { font-size: 22px; margin-top: 4px; }
.stat .value .limit { font-size: 14px; color: var(--gs-muted); white-space: nowrap; }
ol { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
li { position: relative; padding: 10px 12px 10px 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 14px; transition: background 0.15s; }
li:hover { background: var(--secondary-background-color, #242424); }
/* Start countdown: a watermark in free space of the row, in the text
   colour, so it lightens a dark card and darkens a light one. No stacking
   context on the row: the mode menu must open above the next rows. */
.countdown { position: absolute; z-index: 0; top: 50%; right: 470px; transform: translateY(-50%); font-size: 34px; font-weight: 800; font-variant-numeric: tabular-nums; color: var(--primary-text-color, #e1e1e1); opacity: 0.13; pointer-events: none; user-select: none; }
li.dragging { opacity: 0.4; }
li.over { outline: 2px dashed var(--gs-primary); outline-offset: 2px; }
.handle { cursor: grab; color: var(--gs-muted); display: flex; padding: 10px 4px; touch-action: none; border: none; background: transparent; border-radius: 8px; }
.handle:active { cursor: grabbing; }
.handle:focus-visible { outline: 2px solid var(--gs-primary); }
.pos { width: 36px; height: 36px; border-radius: 50%; background: var(--secondary-background-color, #2e2e2e); display: flex; align-items: center; justify-content: center; font-weight: 500; flex: none; }
.who { flex: 1 1 200px; min-width: 0; }
.who .name { font-size: 16px; font-weight: 500; }
.who .detail { font-size: 13px; color: var(--gs-muted); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
select.purpose { flex: none; width: 170px; max-width: 100%; height: 32px; border-radius: 8px; padding: 0 8px; background: var(--gs-card); color: var(--primary-text-color, #e1e1e1); border: 1px solid var(--outline-color, #5f5f5f); font-family: inherit; font-size: 13px; }
.chip { display: inline-flex; align-items: center; height: 28px; padding: 0 12px; border-radius: 14px; font-size: 13px; font-weight: 500; white-space: nowrap; }
button.chipbtn { border: none; background: transparent; padding: 0; cursor: pointer; border-radius: 14px; flex: none; }
button.chipbtn:focus-visible { outline: 2px solid var(--gs-primary); outline-offset: 2px; }
.chip .caret { margin-left: 4px; font-size: 10px; opacity: 0.8; }
.modemenu { position: absolute; z-index: 5; min-width: 150px; padding: 6px; display: flex; flex-direction: column; gap: 2px; background: var(--gs-card); border: 1px solid var(--gs-border); border-radius: 12px; box-shadow: 0 6px 20px rgba(0, 0, 0, 0.45); }
.modemenu button { height: 40px; border: none; background: transparent; color: var(--primary-text-color, #e1e1e1); text-align: left; padding: 0 12px; border-radius: 8px; font-size: 14px; cursor: pointer; display: flex; align-items: center; gap: 8px; }
.modemenu button:hover, .modemenu button:focus-visible { background: rgba(127, 127, 127, 0.16); outline: none; }
.modemenu button[aria-checked="true"] { font-weight: 700; color: var(--gs-primary); }
.modemenu .tick { width: 14px; }
li .chip { width: 104px; justify-content: center; padding: 0 8px; flex: none; } /* one aligned column */
.power { font-size: 14px; font-weight: 500; width: 72px; text-align: right; }
.meta { display: contents; }
@media (max-width: 640px) {
  li { display: grid; grid-template-columns: auto auto minmax(0, 1fr) auto; column-gap: 10px; row-gap: 6px; align-items: center; padding: 8px 4px; }
  .handle { grid-column: 1; grid-row: 1 / span 2; }
  .pos { grid-column: 2; grid-row: 1 / span 2; width: 32px; height: 32px; }
  .who { grid-column: 3; grid-row: 1; }
  .meta { display: flex; align-items: center; gap: 8px; grid-column: 3 / span 2; grid-row: 2; }
  .power { width: auto; text-align: left; white-space: nowrap; }
  li .chip { width: auto; padding: 0 10px; }
  .who { grid-column: 3 / span 2; }
  select.purpose { order: 3; flex: 1 1 120px; min-width: 0; width: auto; padding: 0 2px 0 6px; }
  .who .detail { white-space: normal; }
  .icon { width: 40px; height: 40px; }
  .countdown { top: 6px; right: 12px; transform: none; font-size: 28px; }
}
.icon { width: 44px; height: 44px; border: none; background: transparent; border-radius: 50%; color: var(--primary-text-color, #e1e1e1); cursor: pointer; display: flex; align-items: center; justify-content: center; }
.icon:hover:not(:disabled) { background: rgba(127, 127, 127, 0.16); }
.icon:disabled { opacity: 0.25; cursor: default; }
.control { grid-column: 3 / span 2; padding: 14px 16px; display: flex; flex-direction: column; justify-content: space-between; gap: 12px; border-left: 6px solid var(--gs-control); }
@media (max-width: 640px) { .control { grid-column: 1; order: -1; } }
.control .state { font-size: 20px; font-weight: 500; display: flex; align-items: center; gap: 10px; }
.control .dot { width: 12px; height: 12px; border-radius: 50%; background: var(--gs-control); }
.season { display: flex; gap: 0; border: 1px solid var(--gs-border); border-radius: 999px; padding: 3px; align-self: flex-start; }
.season button { height: 34px; padding: 0 14px; border: none; border-radius: 999px; background: transparent; color: var(--gs-muted); font: inherit; font-size: 14px; font-weight: 500; cursor: pointer; display: flex; align-items: center; gap: 6px; }
.season button[aria-pressed="true"] { color: #fff; }
.season button.heat[aria-pressed="true"] { background: #EA580C; }
.season button.cool[aria-pressed="true"] { background: #0284C7; }
.season button:focus-visible { outline: 2px solid var(--gs-primary); outline-offset: 2px; }
.control .top { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.control .weather { font-size: 13px; color: var(--gs-muted); line-height: 1.4; }
.control .text { font-size: 14px; color: var(--gs-muted); margin-top: 4px; line-height: 1.4; }
.pill.stop { border: none; background: #e53935; color: #fff; font-weight: 700; height: 48px; border-radius: 24px; width: 100%; }
.pill.resume { border: none; background: #43a047; color: #fff; font-weight: 700; height: 48px; border-radius: 24px; width: 100%; }
.log { padding: 16px 18px; display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.log .what { flex: 1 1 260px; }
.log .label { font-size: 16px; font-weight: 500; }
.log .text { font-size: 13px; color: var(--gs-muted); margin-top: 4px; }
.log select { height: 40px; border-radius: 8px; padding: 0 10px; background: var(--gs-card); color: var(--primary-text-color, #e1e1e1); border: 1px solid var(--outline-color, #5f5f5f); font-family: inherit; font-size: 14px; }
.history { padding: 16px 18px; display: flex; flex-direction: column; gap: 12px; }
.history .head { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.history .what { flex: 1 1 260px; }
.history .label { font-size: 16px; font-weight: 500; }
.history .text { font-size: 13px; color: var(--gs-muted); margin-top: 4px; }
.history select { height: 40px; border-radius: 8px; padding: 0 10px; background: var(--gs-card); color: var(--primary-text-color, #e1e1e1); border: 1px solid var(--outline-color, #5f5f5f); font-family: inherit; font-size: 14px; }
.timeline { display: flex; flex-direction: column; gap: 5px; }
.track { position: relative; height: 10px; border-radius: 3px; overflow: hidden; background: var(--secondary-background-color, #2e2e2e); }
.span { position: absolute; top: 0; bottom: 0; }
.span.no_data { background: repeating-linear-gradient(45deg, transparent 0 4px, rgba(127, 127, 127, 0.18) 4px 8px); }
.axis { position: relative; height: 18px; font-size: 12px; color: var(--gs-muted); }
.axis span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
.legend { padding: 16px 18px; }
.legend .label { font-size: 13px; color: var(--gs-muted); margin-bottom: 10px; }
.legend .chips { display: flex; flex-wrap: wrap; gap: 8px; }
.tabs { display: flex; align-self: stretch; margin-left: 24px; overflow-x: auto; scrollbar-width: none; }
.tab { height: 100%; padding: 0 16px; border: none; background: transparent; color: inherit; opacity: 0.7; font: inherit; font-size: 14px; font-weight: 500; letter-spacing: 0.02em; cursor: pointer; border-bottom: 2px solid transparent; border-top: 2px solid transparent; white-space: nowrap; }
.tab:hover { opacity: 1; }
.tab[aria-selected="true"] { opacity: 1; color: var(--gs-primary); border-bottom-color: var(--gs-primary); }
.tab:focus-visible { outline: 2px solid var(--gs-primary); outline-offset: -4px; }
@media (max-width: 560px) { .toolbar .name { display: none; } .tabs { margin-left: 8px; } .tab { padding: 0 12px; } }
.settings { padding: 16px 18px; display: flex; flex-direction: column; gap: 14px; }
.settings h2 { margin: 0; font-size: 17px; font-weight: 500; }
.settings .text { font-size: 13px; color: var(--gs-muted); margin: 0; line-height: 1.4; }
.fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 20px; }
@media (max-width: 640px) { .fields { grid-template-columns: minmax(0, 1fr); } .settings .tier input, .settings .rangerow input { width: 56px; } .tier .hint, .rangerow .hint { flex-basis: 100%; } }
.field label { display: block; font-size: 14px; font-weight: 500; margin-bottom: 4px; }
.field .hint { font-size: 12px; color: var(--gs-muted); margin-top: 4px; line-height: 1.35; }
.inputs { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 14px; }
.settings input { width: 76px; height: 36px; box-sizing: border-box; border-radius: 8px; padding: 0 8px; background: var(--gs-card); color: var(--primary-text-color, #e1e1e1); border: 1px solid var(--outline-color, #5f5f5f); font-family: inherit; font-size: 14px; }
.settings input.bad { border-color: var(--error-color, #ef5350); outline: 1px solid var(--error-color, #ef5350); }
.settings input:focus-visible { outline: 2px solid var(--gs-primary); }
.tier, .rangerow { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 14px; }
.notice { font-size: 14px; color: var(--success-color, #43a047); }
.message { padding: 24px; color: var(--gs-muted); }
.error { color: var(--error-color, #ef5350); font-size: 14px; }
`;

const ICON_GEAR = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 15.5A3.5 3.5 0 0 1 8.5 12 3.5 3.5 0 0 1 12 8.5a3.5 3.5 0 0 1 3.5 3.5 3.5 3.5 0 0 1-3.5 3.5m7.43-2.53c.04-.32.07-.64.07-.97s-.03-.66-.07-1l2.11-1.63c.19-.15.24-.42.12-.64l-2-3.46c-.12-.22-.39-.31-.61-.22l-2.49 1c-.52-.39-1.06-.73-1.69-.98l-.37-2.65A.506.506 0 0 0 14 2h-4c-.25 0-.46.18-.5.42l-.37 2.65c-.63.25-1.17.59-1.69.98l-2.49-1c-.22-.09-.49 0-.61.22l-2 3.46c-.13.22-.07.49.12.64L4.57 11c-.04.34-.07.67-.07 1s.03.65.07.97l-2.11 1.66c-.19.15-.25.42-.12.64l2 3.46c.12.22.39.3.61.22l2.49-1.01c.52.4 1.06.74 1.69.99l.37 2.65c.04.24.25.42.5.42h4c.25 0 .46-.18.5-.42l.37-2.65c.63-.26 1.17-.59 1.69-.99l2.49 1.01c.22.08.49 0 .61-.22l2-3.46c.12-.22.07-.49-.12-.64z"/></svg>';
const ICON_DRAG = '<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M9 3a2 2 0 1 1 0 4 2 2 0 0 1 0-4m6 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4M9 10a2 2 0 1 1 0 4 2 2 0 0 1 0-4m6 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4m-6 7a2 2 0 1 1 0 4 2 2 0 0 1 0-4m6 0a2 2 0 1 1 0 4 2 2 0 0 1 0-4"/></svg>';

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "html") node.innerHTML = value; // static icons only
    else if (value !== false && value != null) node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children) {
    if (child != null) node.append(child);
  }
  return node;
}

// The view an address shows: /gaussolar/settings is "Ajustes".
function tabOfRoute(route) {
  const first = ((route && route.path) || "").replace(/^\//, "").split("/")[0];
  return first === "settings" ? "settings" : "state";
}

// The logo follows Home Assistant's light or dark theme.
function logoUrl(hass) {
  const dark = !!(hass && hass.themes && hass.themes.darkMode);
  return "/gaussolar_static/logo-" + (dark ? "dark" : "light") + ".svg";
}

function chip(state, t, label) {
  const color = STATE_COLORS[state] || STATE_COLORS.off;
  const node = el("span", { class: "chip" }, label || t.states[state] || state);
  node.style.color = color;
  node.style.background = color + "26";
  node.style.border = "1px solid " + color + "66";
  return node;
}

// Power: watts below 1000 W, kilowatts above (up to two decimals:
// 4400 -> "4,4 kW"). Spanish uses a decimal comma.
function watts(value, t) {
  if (value == null) return "—";
  if (Math.abs(value) < 1000) return Math.round(value) + " W";
  const kw = String(Math.round(value / 10) / 100);
  return (t === TEXT.es ? kw.replace(".", ",") : kw) + " kW";
}

// A stat value: a string, or [reading, limit] with the limit drawn smaller.
function statText(value) {
  return Array.isArray(value) ? value : [value, ""];
}

function statParts(value) {
  const [main, limit] = statText(value);
  return limit ? [main, el("span", { class: "limit" }, limit)] : [main];
}

function degrees(value) {
  return value == null ? null : value.toFixed(1).replace(".", ",") + " °C";
}

// The snapshot without the readings that change every few seconds: while
// this stays the same, only those numbers are written into the page (no
// redraw, so nothing flickers: the toolbar badge, the row under the mouse).
const LIVE_KEYS = ["production_w", "committed_power_w", "base_load_w", "battery_pct", "grid_w", "circuits"];
const LIVE_CONSUMER_KEYS = ["power_w", "room_temp_c", "internal_temp_c", "target_temp_c", "relay_on", "wanted_on"];
function shapeOf(data) {
  if (!data) return null;
  const strip = (obj, keys) => Object.fromEntries(Object.entries(obj).filter(([k]) => !keys.includes(k)));
  return JSON.stringify({ ...strip(data, LIVE_KEYS), consumers: data.consumers.map((c) => strip(c, LIVE_CONSUMER_KEYS)) });
}

class GausSolarPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._order = null; // local order while editing; null = not edited
    this._error = null;
    this._notLoaded = false;
    this._dragId = null;
    this._shape = null; // shapeOf() of the snapshot last drawn in full
    this._tab = "state"; // "state" or "settings"
    this._settings = null; // {values, defaults, has_battery} from the server
    this._draft = null; // settings being edited
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    if (this._logo) this._logo.src = logoUrl(hass);
    if (first) {
      this._subscribe();
      if (this._tab === "settings") this._loadSettings();
    }
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  get _t() {
    const lang = (this._hass && this._hass.language) || "en";
    return TEXT[lang.split("-")[0]] || TEXT.en;
  }

  connectedCallback() {
    if (this._hass && !this._unsub) this._subscribe();
    this._render();
  }

  disconnectedCallback() {
    if (this._countdownTimer) {
      clearInterval(this._countdownTimer);
      this._countdownTimer = null;
    }
    if (this._historyTimer) {
      clearInterval(this._historyTimer);
      this._historyTimer = null;
    }
    if (this._unsub) {
      this._unsub.then((unsub) => unsub()).catch(() => {});
      this._unsub = null;
    }
  }

  _subscribe() {
    if (!this.isConnected || this._unsub) return;
    this._unsub = this._hass.connection.subscribeMessage(
      (data) => {
        const first = !this._data;
        this._data = data;
        this._setCountdown(data);
        this._notLoaded = false;
        // Never redraw in the middle of a drag or while a select is open:
        // it would cancel it. In Ajustes only the first snapshot draws.
        if (this._dragId || this._picking || (this._tab === "settings" && !first)) this._pending = true;
        else if (this._shape !== null && shapeOf(data) === this._shape) this._patch();
        else this._render();
      },
      { type: "gaussolar/subscribe" }
    );
    this._unsub.catch(() => {
      this._unsub = null;
      this._notLoaded = true;
      this._render();
    });
  }

  get _ids() {
    return this._order || (this._data ? this._data.consumers.map((c) => c.id) : []);
  }

  _move(index, delta) {
    const ids = this._ids.slice();
    const target = index + delta;
    if (target < 0 || target >= ids.length) return;
    [ids[index], ids[target]] = [ids[target], ids[index]];
    // Keep keyboard focus on the same arrow of the moved consumer.
    this._focus = ids[target] + ":handle";
    this._setOrder(ids);
  }

  _setOrder(ids) {
    const saved = this._data.consumers.map((c) => c.id);
    this._order = ids.join() === saved.join() ? null : ids;
    this._error = null;
    this._render();
  }

  async _save() {
    if (!this._order) return;
    try {
      await this._hass.connection.sendMessagePromise({
        type: "gaussolar/reorder",
        order: this._order,
      });
      this._order = null;
      this._error = null;
    } catch (err) {
      this._error = this._t.saveError + (err && err.message ? ": " + err.message : "");
    }
    this._render();
  }

  _render() {
    const t = this._t;
    const root = this.shadowRoot;
    if (!this._main) {
      // Built once: the toolbar keeps Home Assistant's menu button (and its
      // notifications badge) alive instead of creating it again.
      root.textContent = "";
      root.append(el("style", {}, STYLE));
      this._menu = document.createElement("ha-menu-button");
      this._menu.hass = this._hass;
      this._menu.narrow = this._narrow;
      this._logo = el("img", { class: "logo", src: logoUrl(this._hass), alt: "" });
      // The two views ("Estado", "Ajustes") are tabs in the toolbar, like
      // the views of a dashboard.
      this._tabBar = this._tabs(t);
      root.append(el("div", { class: "toolbar" }, this._menu, this._logo, el("span", { class: "name" }, "GausSolar"), this._tabBar));
      this._main = el("main");
      root.append(this._main);
    }
    const main = this._main;
    main.textContent = "";
    this._shape = this._notLoaded ? null : shapeOf(this._data);
    if (this._notLoaded || !this._data) {
      main.append(el("div", { class: "message" }, this._notLoaded ? t.notLoaded : ""));
      return;
    }
    for (const tab of this._tabBar.children) tab.setAttribute("aria-selected", String(tab.dataset.tab === this._tab));
    if (this._tab === "settings") {
      this._shape = null;
      main.append(this._settingsView(t));
      return;
    }
    const data = this._data;
    const edited = this._order !== null;

    // State of the automation and the button to change it, in the header
    // (over Battery and Loads at once): the state as text, the order as a verb.
    const control = el(
      "section",
      { class: "card control", "aria-live": "polite", title: data.automatic ? t.automaticText : t.stoppedText },
      el("div", { class: "top" }, el("div", { class: "state" }, el("span", { class: "dot" }), data.automatic ? t.automatic : t.stopped), this._seasonToggle(data, t)),
      data.bad_weather ? el("div", { class: "weather" }, "🌧 " + t.badWeather) : null,
      data.stopped_for_peak ? el("div", { class: "weather" }, "⛔ " + t.peakStop) : null,
      data.cheap_grid && !data.stopped_for_peak ? el("div", { class: "weather" }, "🌙 " + t.cheapGrid) : null,
      data.automatic
        ? el("button", { type: "button", class: "pill stop", onclick: () => this._setAutomatic(false) }, t.stop)
        : el("button", { type: "button", class: "pill resume", onclick: () => { if (confirm(t.confirmResume)) this._setAutomatic(true); } }, t.resume)
    );
    control.style.setProperty("--gs-control", data.automatic ? "#43a047" : "#e53935");

    main.append(
      el(
        "header",
        {},
        el(
          "div",
          { class: "intro-block" },
          el("div", {}, el("h1", {}, t.title), el("p", { class: "intro" }, t.intro)),
          el(
          "div",
          { class: "actions" },
          el("button", { type: "button", class: "pill outline manage", onclick: () => this._navigate("/config/integrations/integration/gaussolar") }, el("span", { html: ICON_GEAR }), t.manage),
          el("button", { type: "button", class: "pill outline", disabled: !edited, onclick: () => this._setOrder(data.consumers.map((c) => c.id)) }, t.undo),
          el("button", { type: "button", class: "pill filled", disabled: !edited, onclick: () => this._save() }, edited ? t.save : t.saved)
          )
        ),
        control
      )
    );
    if (this._error) main.append(el("div", { class: "error", role: "alert" }, this._error));

    const values = this._statValues(data, t);
    const stat = (key, label) => el("div", { class: "card stat" }, el("div", { class: "label" }, label), el("div", { class: "value", "data-stat": key }, ...statParts(values[key])));
    main.append(
      el(
        "div",
        { class: "stats" },
        stat("production", t.production),
        stat("committed", t.committed),
        stat("base", data.base_measured ? t.baseMeasured : t.baseLoad),
        stat("battery", t.battery),
        stat("atOnce", t.atOnce),
        data.has_grid ? stat("grid", t.grid) : null,
        ...(data.circuits || []).map((c) => stat("circuit:" + c.id, c.name || c.id))
      )
    );

    const byId = Object.fromEntries(data.consumers.map((c) => [c.id, c]));
    const ids = this._ids.filter((id) => byId[id]);
    if (!ids.length) {
      main.append(el("div", { class: "card message" }, t.empty));
    } else {
      const list = el("ol", { "aria-label": t.title });
      ids.forEach((id, index) => list.append(this._row(byId[id], index, ids.length, t)));
      main.append(list);
    }

    main.append(this._historyCard(t, ids));
    main.append(this._logCard(t));

    const legend = el("div", { class: "chips" });
    for (const state of Object.keys(STATE_COLORS)) legend.append(chip(state, t));
    main.append(el("section", { class: "card legend", "aria-label": t.legend }, el("div", { class: "label" }, t.legend), legend));

    if (this._focus) {
      const target = root.querySelector('[data-focus="' + CSS.escape(this._focus) + '"]');
      this._focus = null;
      if (target && !target.disabled) target.focus();
    }
  }

  // -- tabs and settings -----------------------------------------------------

  _tabs(t) {
    const tab = (key, label) =>
      el(
        "button",
        {
          type: "button",
          class: "tab",
          role: "tab",
          "aria-selected": String(this._tab === key),
          "data-tab": key,
          onclick: () => this._openTab(key),
        },
        label
      );
    return el("nav", { class: "tabs", role: "tablist" }, tab("state", t.tabState), tab("settings", t.tabSettings));
  }

  // Each view has its own address (/gaussolar and /gaussolar/settings), so
  // the back button and a reload keep the view.
  set route(route) {
    this._route = route;
    if (this._hass) this._showTab(tabOfRoute(route));
    else this._tab = tabOfRoute(route);
  }

  _openTab(key) {
    this._showTab(key);
    if (this._route && this._route.prefix) {
      const path = this._route.prefix + (key === "settings" ? "/settings" : "");
      if (location.pathname !== path) this._navigate(path);
    }
  }

  _showTab(key) {
    if (this._tab === key) return;
    this._tab = key;
    this._pending = false;
    this._settingsNotice = null;
    this._settingsError = null;
    if (key === "settings") this._loadSettings();
    this._render();
  }

  async _loadSettings() {
    try {
      this._settings = await this._hass.connection.sendMessagePromise({ type: "gaussolar/settings/get" });
      this._draft = JSON.parse(JSON.stringify(this._settings.values));
      this._settingsError = null;
    } catch (err) {
      this._settingsError = err && err.message ? err.message : String(err);
    }
    if (this._tab === "settings") this._render();
  }

  get _settingsEdited() {
    return !!this._settings && JSON.stringify(this._draft) !== JSON.stringify(this._settings.values);
  }

  _settingsView(t) {
    const box = el("div", { class: "settingsview", style: "display:flex;flex-direction:column;gap:20px" });
    const head = el(
      "header",
      {},
      el("div", { class: "intro-block", style: "grid-column: 1 / -1" }, el("div", {}, el("h1", {}, t.settingsTitle), el("p", { class: "intro" }, t.settingsIntro)))
    );
    box.append(head);
    if (!this._settings || !this._draft) {
      box.append(el("div", { class: "card message" }, this._settingsError || t.loading));
      return box;
    }
    const s = this._settings;
    const draft = this._draft;
    const badField = this._settingsBadField;
    const edited = this._settingsEdited;
    const refreshButtons = () => {
      const now = this._settingsEdited;
      for (const node of box.querySelectorAll("[data-needs-edit]")) node.disabled = !now;
      const save = box.querySelector("[data-save]");
      if (save) save.textContent = now ? t.save : t.saved;
    };
    const number = (path, step, label) => {
      const [key, index] = path;
      const value = index == null ? draft[key] : draft[key][index];
      const input = el("input", {
        type: "number",
        inputmode: "decimal",
        step: String(step),
        value: String(value),
        "aria-label": label,
        class: badField === key ? "bad" : null,
      });
      input.addEventListener("input", () => {
        const parsed = input.value === "" ? NaN : Number(input.value);
        if (index == null) draft[key] = parsed;
        else draft[key][index] = parsed;
        this._settingsNotice = null;
        refreshButtons();
      });
      return input;
    };
    const fmt = (v) => String(v).replace(".", t === TEXT.es ? "," : ".");
    const field = (key, step) => {
      const [label, unit, hint] = t.fields[key];
      return el(
        "div",
        { class: "field" },
        el("label", {}, label),
        el("div", { class: "inputs" }, number([key], step, label), el("span", {}, unit)),
        el("div", { class: "hint" }, hint + " " + t.byDefault + ": " + fmt(s.defaults[key]) + (unit === "×" ? "" : " " + unit) + ".")
      );
    };
    const section = (title, text, ...body) =>
      el("section", { class: "card settings" }, el("h2", {}, title), text ? el("p", { class: "text" }, text) : null, ...body);

    box.append(
      section(
        t.times,
        null,
        el(
          "div",
          { class: "fields" },
          field("start_delay_min", 0.5),
          field("handover_delay_min", 0.5),
          field("stop_delay_min", 0.5),
          field("start_dip_tolerance_min", 0.5),
          field("compressor_rest_min", 0.5)
        )
      )
    );
    box.append(section(t.startup, null, el("div", { class: "fields" }, field("base_load_w", 50), field("measured_base_from_pct", 1), field("start_margin", 0.05))));
    box.append(
      section(
        t.contract,
        s.has_grid ? t.contractText : t.noGridText,
        el("div", { class: "fields" }, field("contracted_power_w", 50), field("contract_safety_w", 50), field("overload_cut_s", 1))
      )
    );

    const tier = (pctKey, loadsKey, def) =>
      el(
        "div",
        { class: "tier" },
        el("span", {}, t.tierBelow),
        number([pctKey], 1, t.tierBelow + " %"),
        el("span", {}, "% →"),
        number([loadsKey], 1, t.tierLoads),
        el("span", {}, t.tierLoads),
        el("span", { class: "hint", style: "font-size:12px;color:var(--gs-muted)" }, "(" + t.byDefault + ": " + def + ")")
      );
    box.append(
      section(
        t.batteryTiers,
        s.has_battery ? t.batteryText : t.noBatteryText,
        tier("battery_low_pct", "battery_low_max_loads", s.defaults.battery_low_pct + " % → " + s.defaults.battery_low_max_loads),
        tier("battery_mid_pct", "battery_mid_max_loads", s.defaults.battery_mid_pct + " % → " + s.defaults.battery_mid_max_loads),
        el("p", { class: "text" }, t.tierRest)
      )
    );

    const rangeRow = (id, n) => {
      const key = "temper_" + id;
      const def = s.defaults[key];
      return el(
        "div",
        { class: "rangerow" },
        el("span", { style: "min-width:64px;font-weight:500" }, t.range + " " + n),
        el("span", {}, t.from),
        number([key, 0], 1, t.range + " " + n + " " + t.from),
        el("span", {}, t.to),
        number([key, 1], 1, t.range + " " + n + " " + t.to),
        el("span", {}, "°C"),
        el("span", { class: "hint", style: "font-size:12px;color:var(--gs-muted)" }, "(" + t.byDefault + ": " + def[0] + "–" + def[1] + " °C)")
      );
    };
    box.append(section(t.ranges, t.rangesText, ...s.temper_range_ids.map((id, i) => rangeRow(id, i + 1))));

    if (this._settingsError) box.append(el("div", { class: "error", role: "alert" }, this._settingsError));
    if (this._settingsNotice) box.append(el("div", { class: "notice", role: "status" }, this._settingsNotice));
    box.append(
      el(
        "div",
        { class: "actions" },
        el(
          "button",
          {
            type: "button",
            class: "pill outline",
            onclick: () => {
              this._draft = JSON.parse(JSON.stringify(s.defaults));
              this._settingsNotice = null;
              this._render();
            },
          },
          t.restoreDefaults
        ),
        el(
          "button",
          {
            type: "button",
            class: "pill outline",
            "data-needs-edit": "",
            disabled: !edited,
            onclick: () => {
              this._draft = JSON.parse(JSON.stringify(s.values));
              this._settingsError = null;
              this._settingsBadField = null;
              this._render();
            },
          },
          t.undo
        ),
        el(
          "button",
          { type: "button", class: "pill filled", "data-needs-edit": "", "data-save": "", disabled: !edited, onclick: () => this._saveSettings() },
          edited ? t.save : t.saved
        )
      )
    );
    return box;
  }

  async _saveSettings() {
    const t = this._t;
    try {
      const result = await this._hass.connection.sendMessagePromise({ type: "gaussolar/settings/set", values: this._draft });
      this._settingsError = null;
      this._settingsBadField = null;
      this._settingsNotice = result && result.changed ? t.settingsSaved : t.settingsUnchanged;
      this._settings = { ...this._settings, values: JSON.parse(JSON.stringify(this._draft)) };
    } catch (err) {
      const message = err && err.message ? err.message : String(err);
      const field = message.split(":")[0];
      this._settingsBadField = field;
      // Which setting to look at, in the user's language.
      const ids = (this._settings && this._settings.temper_range_ids) || [];
      let label = t.fields[field] ? t.fields[field][0] : null;
      if (!label && field.startsWith("temper_")) label = t.range + " " + (ids.indexOf(field.slice(7)) + 1);
      if (!label && field.startsWith("battery_")) label = t.batteryTiers;
      this._settingsError = label
        ? t.settingsError + ": " + t.check + " «" + label + "»." + (t === TEXT.es ? "" : " (" + message.slice(message.indexOf(":") + 1).trim() + ")")
        : t.settingsError + ": " + message;
      this._settingsNotice = null;
    }
    this._render();
    // GausSolar reloads: read back what it is now using.
    if (!this._settingsError) setTimeout(() => this._loadSettings(), 1500);
  }

  _seasonToggle(data, t) {
    // Heat or Cool for the whole installation; asks before changing.
    const season = data.season || "heat";
    const option = (key, icon, label, question) =>
      el(
        "button",
        {
          type: "button",
          class: key,
          "aria-pressed": String(season === key),
          title: key === "heat" ? t.seasonHeatText : t.seasonCoolText,
          onclick: () => { if (season !== key && confirm(question)) this._setSeason(key); },
        },
        el("span", { "aria-hidden": "true" }, icon),
        label
      );
    return el(
      "div",
      { class: "season", role: "group", "aria-label": t.seasonLabel },
      option("heat", "🔥", t.seasonHeat, t.confirmHeat),
      option("cool", "❄", t.seasonCool, t.confirmCool)
    );
  }

  async _setSeason(season) {
    try {
      await this._hass.connection.sendMessagePromise({ type: "gaussolar/set_season", season });
      this._error = null;
    } catch (err) {
      this._error = err && err.message ? err.message : String(err);
      this._render();
    }
  }

  async _setAutomatic(automatic) {
    try {
      await this._hass.connection.sendMessagePromise({ type: "gaussolar/set_automatic", automatic });
      this._error = null;
    } catch (err) {
      this._error = err && err.message ? err.message : String(err);
      this._render();
    }
  }

  async _loadHistory() {
    const day = this._historyDay || null;
    try {
      this._history = await this._hass.connection.sendMessagePromise({ type: "gaussolar/history", day });
      this._historyError = null;
    } catch (err) {
      this._historyError = err && err.message ? err.message : String(err);
    }
    this._historyAt = Date.now();
    if (!this._dragId && !this._picking) this._redrawHistory();
  }

  _redrawHistory() {
    // Only the history card: the rest of the page is left alone.
    if (this._tab === "settings") return;
    const old = this.shadowRoot.querySelector("section.history");
    if (!old || !this._data) {
      this._render();
      return;
    }
    const byId = new Set(this._data.consumers.map((c) => c.id));
    old.replaceWith(this._historyCard(this._t, this._ids.filter((id) => byId.has(id))));
  }

  _historyCard(t, ids) {
    // Today and the last 24 hours are read again every 2 minutes; a past day once.
    const live = !this._historyDay || this._historyDay === "last24";
    const stale = !this._historyAt || (live && Date.now() - this._historyAt > 120000);
    if (stale && !this._historyLoading) {
      this._historyLoading = true;
      this._loadHistory().finally(() => (this._historyLoading = false));
    }
    if (!this._historyTimer) {
      this._historyTimer = setInterval(() => {
        if (this.isConnected && (!this._historyDay || this._historyDay === "last24") && !this._dragId && !this._picking) this._redrawHistory();
      }, 120000);
    }
    const lang = (this._hass && this._hass.language) || "en";
    const select = el("select", { "aria-label": t.history });
    select.append(el("option", { value: "" }, t.today));
    select.append(el("option", { value: "last24" }, t.last24));
    const history = this._history;
    for (const day of ((history && history.days) || []).slice(1)) {
      const label = new Date(day + "T12:00:00").toLocaleDateString(lang, { weekday: "short", day: "numeric", month: "short" });
      select.append(el("option", { value: day }, label));
    }
    select.value = this._historyDay || "";
    select.addEventListener("change", () => {
      this._historyDay = select.value || null;
      this._historyAt = 0;
      this._render();
    });
    const card = el(
      "section",
      { class: "card history", "aria-label": t.history },
      el("div", { class: "head" }, el("div", { class: "what" }, el("div", { class: "label" }, t.history), el("div", { class: "text" }, t.historyText)), select)
    );
    if (this._historyError) card.append(el("div", { class: "error" }, this._historyError));
    if (!history || (history.day || null) !== (this._historyDay || null)) return card;
    const total = history.end - history.start;
    if (total <= 0) return card;
    const pct = (ms) => (((ms - history.start) / total) * 100).toFixed(3) + "%";
    const time = (ms) => new Date(ms).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
    const byId = Object.fromEntries(history.consumers.map((c) => [c.id, c]));
    const order = ids.filter((id) => byId[id]).concat(history.consumers.map((c) => c.id).filter((id) => !ids.includes(id)));
    const grid = el("div", { class: "timeline" });
    for (const id of order) {
      const consumer = byId[id];
      const track = el("div", { class: "track" });
      for (const span of consumer.spans) {
        const name = span.state === "no_data" ? t.noData : t.states[span.state] || span.state;
        const bar = el("div", { class: "span " + span.state, title: consumer.name + " · " + name + " · " + time(span.start) + " – " + time(span.end) });
        bar.style.left = pct(span.start);
        bar.style.width = (((span.end - span.start) / total) * 100).toFixed(3) + "%";
        if (STATE_COLORS[span.state]) {
          // Waiting is see-through, so it stays just above the empty track in any theme.
          bar.style.background = STATE_COLORS[span.state] + (span.state === "waiting" ? "73" : "");
        }
        track.append(bar);
      }
      // No names: the bars follow the priority list above, in the same order.
      grid.append(track);
    }
    // Time axis: a mark every 2 hours (4 on a phone).
    const axis = el("div", { class: "axis" });
    const step = (this._narrow ? 4 : 2) * 3600000;
    const first = new Date(history.start);
    first.setMinutes(0, 0, 0);
    let tick = first.getTime() + 3600000;
    while (tick < history.end) {
      if (new Date(tick).getHours() % (step / 3600000) === 0 && tick - history.start > total * 0.03 && history.end - tick > total * 0.03) {
        // On a phone only the hour, so "12:00 AM" style labels do not overlap.
        const label = this._narrow ? new Date(tick).toLocaleTimeString(lang, { hour: "numeric" }) : time(tick);
        const mark = el("span", {}, label);
        mark.style.left = pct(tick);
        axis.append(mark);
      }
      tick += 3600000;
    }
    grid.append(axis);
    card.append(grid);
    return card;
  }

  async _loadDays() {
    try {
      const result = await this._hass.connection.sendMessagePromise({ type: "gaussolar/log/days" });
      this._days = result.days;
    } catch (err) {
      this._days = [];
    }
    if (!this._dragId && !this._picking) this._render();
  }

  _logCard(t) {
    if (this._days === undefined) {
      this._days = null;
      this._loadDays();
    }
    const days = this._days || [];
    const card = el(
      "section",
      { class: "card log", "aria-label": t.log },
      el("div", { class: "what" }, el("div", { class: "label" }, t.log), el("div", { class: "text" }, days.length ? t.logText : t.noLog))
    );
    if (days.length) {
      const select = el("select", { "aria-label": t.log });
      for (const day of days) select.append(el("option", { value: day }, day));
      if (this._day && days.includes(this._day)) select.value = this._day;
      select.addEventListener("change", () => (this._day = select.value));
      card.append(select, el("button", { type: "button", class: "pill filled", onclick: () => this._download(select.value) }, t.download));
    }
    return card;
  }

  async _download(day) {
    try {
      const result = await this._hass.connection.sendMessagePromise({ type: "gaussolar/log/day", day });
      // The BOM makes Excel read the accents right.
      const blob = new Blob(["\ufeff" + result.content], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = el("a", { href: url, download: result.filename });
      this.shadowRoot.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      this._error = err && err.message ? err.message : String(err);
      this._render();
    }
  }

  _navigate(path) {
    // Home Assistant's router listens for this event.
    history.pushState(null, "", path);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  _purposeSelect(c, t) {
    // Charge, or Templar with one of the three ranges of the internal probe.
    const select = el("select", { class: "purpose", "aria-label": t.purpose + " " + c.name });
    select.append(el("option", { value: "" }, t.charge));
    for (const range of (this._data && this._data.temper_ranges) || []) {
      // On a phone without "°C", so it fits next to the chip.
      const unit = window.matchMedia("(max-width: 640px)").matches ? "" : " °C";
      select.append(el("option", { value: range.id }, t.temper + " " + range.low + "–" + range.high + unit));
    }
    select.value = c.temper_range || "";
    const done = () => {
      this._picking = false;
      if (this._pending) {
        this._pending = false;
        this._render();
      }
    };
    select.addEventListener("focus", () => (this._picking = true));
    select.addEventListener("blur", done);
    select.addEventListener("change", async () => {
      try {
        await this._hass.connection.sendMessagePromise({
          type: "gaussolar/set_purpose",
          consumer_id: c.id,
          temper_range: select.value || null,
        });
        this._error = null;
      } catch (err) {
        this._error = t.purposeError + (err && err.message ? ": " + err.message : "");
        this._pending = true;
      }
      select.blur();
      done();
    });
    return select;
  }

  _acModeSelect(c, t) {
    // Heat or Cool: the mode GausSolar switches the air conditioner on in.
    const select = el("select", { class: "purpose", "aria-label": t.acMode + " " + c.name });
    for (const mode of c.ac_modes || []) select.append(el("option", { value: mode }, t.acModes[mode] || mode));
    select.value = c.ac_mode;
    const done = () => {
      this._picking = false;
      if (this._pending) {
        this._pending = false;
        this._render();
      }
    };
    select.addEventListener("focus", () => (this._picking = true));
    select.addEventListener("blur", done);
    select.addEventListener("change", async () => {
      try {
        await this._hass.connection.sendMessagePromise({ type: "gaussolar/set_ac_mode", consumer_id: c.id, ac_mode: select.value });
        this._error = null;
      } catch (err) {
        this._error = t.acModeError + (err && err.message ? ": " + err.message : "");
        this._pending = true;
      }
      select.blur();
      done();
    });
    return select;
  }

  _stateButton(c, t, getRow) {
    // The state chip; in Automatic it also opens the mode menu (Automatic,
    // Forced, Off), the same as the thermostat or the mode selector.
    // An air conditioner running says what it does: Heating or Cooling.
    const running = c.kind === "air_conditioner" && c.state === "charging" ? t.acRunning[c.ac_mode] : null;
    const badge = chip(c.state, t, running);
    if (!this._data || !this._data.automatic) return badge;
    badge.append(el("span", { class: "caret", "aria-hidden": "true" }, "▾"));
    const button = el("button", { type: "button", class: "chipbtn", "aria-haspopup": "menu", "aria-label": t.changeMode + " " + c.name }, badge);
    button.addEventListener("click", () => this._openModeMenu(c, t, button, getRow()));
    return button;
  }

  _openModeMenu(c, t, button, row) {
    if (this._closeMenu) this._closeMenu();
    this._picking = true; // no redraw while the menu is open
    const menu = el("div", { class: "modemenu", role: "menu" });
    const close = () => {
      menu.remove();
      this.shadowRoot.removeEventListener("pointerdown", outside, true);
      this.shadowRoot.removeEventListener("keydown", escape, true);
      this._closeMenu = null;
      this._picking = false;
      if (this._pending) {
        this._pending = false;
        this._render();
      }
    };
    const outside = (ev) => { if (!menu.contains(ev.composedPath()[0])) close(); };
    const escape = (ev) => { if (ev.key === "Escape") { close(); button.focus(); } };
    for (const mode of ["auto", "forced", "off"]) {
      const current = c.mode === mode;
      menu.append(
        el(
          "button",
          { type: "button", role: "menuitemradio", "aria-checked": String(current), onclick: async () => {
            close();
            if (current) return;
            try {
              await this._hass.connection.sendMessagePromise({ type: "gaussolar/set_mode", consumer_id: c.id, mode });
              this._error = null;
            } catch (err) {
              this._error = t.modeError + (err && err.message ? ": " + err.message : "");
              this._render();
            }
          } },
          el("span", { class: "tick" }, current ? "✓" : ""),
          t.modes[mode]
        )
      );
    }
    row.append(menu);
    // Under the chip, its right edge on the chip's right edge.
    const r = row.getBoundingClientRect();
    const b = button.getBoundingClientRect();
    menu.style.top = Math.round(b.bottom - r.top + 4) + "px";
    menu.style.right = Math.max(4, Math.round(r.right - b.right)) + "px";
    this._closeMenu = close;
    this.shadowRoot.addEventListener("pointerdown", outside, true);
    this.shadowRoot.addEventListener("keydown", escape, true);
    const first = menu.querySelector('[aria-checked="true"]') || menu.querySelector("button");
    first.focus();
  }

  _statValues(data, t) {
    let battery = t.noBattery;
    if (data.has_battery) {
      battery = data.battery_pct == null ? "—" : Math.round(data.battery_pct) + " %";
      if (data.battery_low) battery += " · " + t.low;
    }
    return {
      production: watts(data.production_w, t),
      committed: watts(data.committed_power_w, t),
      base: watts(data.base_load_w, t),
      battery,
      atOnce: data.battery_max_loads == null ? t.noLimit : String(data.battery_max_loads),
      // [reading, limit]: the limit is drawn smaller, so it fits on one line.
      grid: [
        data.grid_w == null ? "—" : watts(data.grid_w, t),
        (data.contracted_power_w ? " / " + watts(data.contracted_power_w, t) : "") +
          (data.over_contract ? " · " + t.overLimit : ""),
      ],
      ...Object.fromEntries(
        (data.circuits || []).map((c) => [
          "circuit:" + c.id,
          [
            c.current_a == null ? "—" : c.current_a.toFixed(1).replace(".", t === TEXT.es ? "," : "."),
            " / " + c.limit_a + " A" + (c.over ? " · " + t.overLimit : ""),
          ],
        ])
      ),
    };
  }

  _patch() {
    this._tickCountdown();
    // Same shape as drawn: write the new readings in place.
    const t = this._t;
    const root = this.shadowRoot;
    const values = this._statValues(this._data, t);
    for (const node of root.querySelectorAll("[data-stat]")) {
      const [main, limit] = statText(values[node.dataset.stat]);
      if (node.textContent !== main + limit) node.replaceChildren(...statParts(values[node.dataset.stat]));
    }
    for (const c of this._data.consumers) {
      const detail = root.querySelector('[data-detail="' + CSS.escape(c.id) + '"]');
      const text = this._detail(c, t);
      if (detail && detail.textContent !== text) {
        detail.textContent = text;
        detail.title = text;
      }
      const power = root.querySelector('[data-power="' + CSS.escape(c.id) + '"]');
      if (power && power.textContent !== watts(c.power_w, t)) power.textContent = watts(c.power_w, t);
    }
  }

  // Seconds left of the start wait, counted here between snapshots.
  _setCountdown(data) {
    const s = data && data.starting;
    this._countdown = s ? { id: s.id, at: Date.now() + s.in_s * 1000 } : null;
    if (this._countdown && !this._countdownTimer) {
      this._countdownTimer = setInterval(() => this._tickCountdown(), 1000);
    }
  }

  _countdownText(id) {
    const c = this._countdown;
    if (!c || c.id !== id) return "";
    const left = Math.ceil((c.at - Date.now()) / 1000);
    if (left <= 0) return "";
    return Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
  }

  _tickCountdown() {
    const root = this.shadowRoot;
    if (root) {
      for (const node of root.querySelectorAll("[data-countdown]")) {
        const text = this._countdownText(node.dataset.countdown);
        if (node.textContent !== text) node.textContent = text;
      }
    }
    if (!this._countdown || this._countdown.at <= Date.now()) {
      clearInterval(this._countdownTimer);
      this._countdownTimer = null;
    }
  }

  _detail(c, t) {
    // Only what the name, the chip and the select do not already say: the
    // temperatures of a storage heater or an air conditioner, the type of
    // anything else.
    const parts = c.kind === "storage_heater" || c.kind === "air_conditioner" ? [] : [t[c.kind] || c.kind];
    const room = degrees(c.room_temp_c);
    const internal = degrees(c.internal_temp_c);
    if (room) parts.push(room + " " + t.room);
    const setpoint = degrees(c.target_temp_c);
    if (c.kind === "air_conditioner" && setpoint) parts.push(t.setpoint + " " + setpoint);
    if (internal) parts.push(internal + " " + t.internal);
    if (!parts.length) parts.push(t[c.kind] || c.kind); // a heater without probes
    if (c.paused) parts.push(t.waitingRoom);
    if (this._data && !this._data.automatic) {
      parts.push(c.relay_on ? t.relayOn : t.relayOff);
      if (c.wanted_on !== c.relay_on) parts.push(c.wanted_on ? t.wouldOn : t.wouldOff);
    }
    return parts.join(" · ");
  }

  _row(c, index, count, t) {
    const detail = this._detail(c, t);
    const handle = el("button", {
      type: "button",
      class: "handle",
      html: ICON_DRAG,
      "data-focus": c.id + ":handle",
      "aria-label": t.drag + " " + c.name,
    });
    const row = el(
      "li",
      { class: "card", "data-id": c.id },
      handle,
      el("div", { class: "countdown", "aria-hidden": "true", "data-countdown": c.id }, this._countdownText(c.id)),
      el("div", { class: "pos" }, String(index + 1)),
      el("div", { class: "who" }, el("div", { class: "name" }, c.name), el("div", { class: "detail", title: detail, "data-detail": c.id }, detail)),
      el("div", { class: "meta" }, c.can_temper ? this._purposeSelect(c, t) : c.kind === "air_conditioner" ? this._acModeSelect(c, t) : null, this._stateButton(c, t, () => row), el("div", { class: "power", "data-power": c.id }, watts(c.power_w, t)))
    );
    handle.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowUp" || ev.key === "ArrowDown") {
        ev.preventDefault();
        this._move(index, ev.key === "ArrowUp" ? -1 : 1);
      }
    });
    // Dragging by the handle with pointer events: mouse, finger and pen alike
    // (the browser's own drag and drop does not work on phones).
    let over = null;
    const rowAt = (x, y) => {
      const hit = this.shadowRoot.elementFromPoint(x, y);
      const li = hit && hit.closest("li[data-id]");
      return li && li !== row ? li : null;
    };
    const clear = () => {
      if (over) over.classList.remove("over");
      over = null;
    };
    handle.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0) return;
      ev.preventDefault();
      try {
        handle.setPointerCapture(ev.pointerId);
      } catch (err) {
        // Not capturable (e.g. already released): moves still reach the handle.
      }
      this._dragId = c.id;
      row.classList.add("dragging");
    });
    handle.addEventListener("pointermove", (ev) => {
      if (this._dragId !== c.id) return;
      const target = rowAt(ev.clientX, ev.clientY);
      if (target !== over) {
        clear();
        over = target;
        if (over) over.classList.add("over");
      }
      // Near the top or bottom of the screen: scroll, for long lists on a phone.
      if (ev.clientY < 60) window.scrollBy(0, -12);
      else if (ev.clientY > window.innerHeight - 60) window.scrollBy(0, 12);
    });
    const finish = (drop) => {
      if (this._dragId !== c.id) return;
      const target = over && over.dataset.id;
      clear();
      row.classList.remove("dragging");
      this._dragId = null;
      if (drop && target && target !== c.id) {
        const ids = this._ids.filter((id) => id !== c.id);
        ids.splice(ids.indexOf(target) + (this._ids.indexOf(target) > index ? 1 : 0), 0, c.id);
        this._pending = false;
        this._setOrder(ids);
      } else if (this._pending) {
        this._pending = false;
        this._render();
      }
    };
    handle.addEventListener("pointerup", () => finish(true));
    handle.addEventListener("pointercancel", () => finish(false));
    return row;
  }
}

if (!customElements.get("gaussolar-panel")) {
  customElements.define("gaussolar-panel", GausSolarPanel);
}
