const PARAMETER_STYLES = {
    "Mercurio": { base: "#0077ff", glow: "rgba(0, 119, 255, 0.38)", solid: "rgba(0, 119, 255, 0.92)" },
    "Arsénico": { base: "#9ecb00", glow: "rgba(158, 203, 0, 0.42)", solid: "rgba(158, 203, 0, 0.94)" },
    "Plomo": { base: "#84cc16", glow: "rgba(132, 204, 22, 0.38)", solid: "rgba(132, 204, 22, 0.92)" },
    "Cadmio": { base: "#a8d400", glow: "rgba(168, 212, 0, 0.38)", solid: "rgba(168, 212, 0, 0.92)" },
    "Cromo": { base: "#00ff9d", glow: "rgba(0, 255, 157, 0.4)", solid: "rgba(0, 255, 157, 0.94)" },
    "Níquel": { base: "#1d4ed8", glow: "rgba(29, 78, 216, 0.36)", solid: "rgba(29, 78, 216, 0.9)" },
    "Manganeso": { base: "#00e0b8", glow: "rgba(0, 224, 184, 0.38)", solid: "rgba(0, 224, 184, 0.92)" },
    "Aluminio": { base: "#0698b8", glow: "rgba(6, 152, 184, 0.34)", solid: "rgba(6, 152, 184, 0.9)" }
};

const DEFAULT_PARAMETER = "Mercurio";

const map = L.map("map", {
    center: [20.73, -103.27],
    zoom: 9,
    zoomControl: false
});

L.control.zoom({ position: "topright" }).addTo(map);

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap",
    maxZoom: 18
}).addTo(map);

map.createPane("repdaPointsPane");
map.getPane("repdaPointsPane").style.zIndex = 520;

map.createPane("monitoringPane");
map.getPane("monitoringPane").style.zIndex = 510;

const monitoringLayer = L.layerGroup().addTo(map);

const repdaClusterLayer = L.markerClusterGroup({
    maxClusterRadius: 55,
    disableClusteringAtZoom: 11,
    clusterPane: "repdaPointsPane",
    iconCreateFunction(cluster) {
        const count = cluster.getChildCount();
        return L.divIcon({
            html: `<div><span>${count}</span></div>`,
            className: "repda-cluster",
            iconSize: L.point(42, 42)
        });
    }
});

const repdaPointsLayer = L.layerGroup();

const state = {
    qualityRows: [],
    repdaRows: [],
    annualIndex: {},
    parameters: [],
    years: [],
    selectedParameter: DEFAULT_PARAMETER,
    selectedYear: null,
    showRepda: true,
    repdaMode: "clusters",
    repdaUse: "ALL",
    repdaUses: []
};

const yearSlider = document.getElementById("year-slider");
const yearValue = document.getElementById("year-value");
const parameterSelect = document.getElementById("parameter-select");
const toggleRepda = document.getElementById("toggle-repda");
const repdaModeSelect = document.getElementById("repda-mode-select");
const repdaUseSelect = document.getElementById("repda-use-select");
const mapTitle = document.getElementById("map-title");
const mapSubtitle = document.getElementById("map-subtitle");
const metricSummary = document.getElementById("metric-summary");
const monitoringLegend = document.getElementById("monitoring-legend");
const FACTORY_ICON_PATH = "../data/icono-fabricas.png";

function parseCsv(path) {
    return new Promise((resolve, reject) => {
        Papa.parse(path, {
            download: true,
            header: true,
            dynamicTyping: false,
            skipEmptyLines: true,
            complete(results) {
                resolve(results.data);
            },
            error(error) {
                reject(error);
            }
        });
    });
}

function toNumber(value) {
    if (value === null || value === undefined || value === "") {
        return null;
    }
    const normalized = String(value).replace(/,/g, "").trim();
    const parsed = Number(normalized);
    return Number.isFinite(parsed) ? parsed : null;
}

function dmsToDecimal(value, directionHint) {
    if (!value) {
        return null;
    }

    const text = String(value).trim();
    const match = text.match(/(\d+)[°º]\s*(\d+)'?\s*(\d+(?:\.\d+)?)"?/);
    if (!match) {
        return toNumber(text);
    }

    const degrees = Number(match[1]);
    const minutes = Number(match[2]);
    const seconds = Number(match[3]);
    let decimal = degrees + minutes / 60 + seconds / 3600;

    if (/[WSO-]/i.test(text) || directionHint === "lon") {
        decimal *= -1;
    }

    return decimal;
}

function annualAverageIndex(rows) {
    const grouped = {};

    rows.forEach((row) => {
        const year = String(row["año"] || "").trim();
        const parameter = String(row.parametro || "").trim();
        const point = String(row.punto || "").trim();
        const value = toNumber(row.valor);
        const lat = toNumber(row.latitud);
        const lon = toNumber(row.longitud);

        if (!year || !parameter || !point || value === null || lat === null || lon === null) {
            return;
        }

        if (!grouped[year]) {
            grouped[year] = {};
        }
        if (!grouped[year][parameter]) {
            grouped[year][parameter] = {};
        }
        if (!grouped[year][parameter][point]) {
            grouped[year][parameter][point] = {
                point,
                abbreviation: row.abreviatura || "",
                lat,
                lon,
                unit: row.unidad || "",
                values: []
            };
        }

        grouped[year][parameter][point].values.push(value);
    });

    Object.values(grouped).forEach((parameterMap) => {
        Object.values(parameterMap).forEach((pointsMap) => {
            Object.values(pointsMap).forEach((entry) => {
                const total = entry.values.reduce((sum, value) => sum + value, 0);
                entry.sampleCount = entry.values.length;
                entry.average = total / entry.values.length;
            });
        });
    });

    return grouped;
}

function prepareRepdaRows(rows) {
    const unique = new Map();

    rows.forEach((row) => {
        const key = row.record_key || row.registro;
        if (!key || unique.has(key)) {
            return;
        }

        const lat = dmsToDecimal(row.latitud, "lat");
        const lon = dmsToDecimal(row.longitud, "lon");
        const volumeDay = toNumber(row.volumen_descarga_m3_dia_resultado) ?? toNumber(row.volumen_descarga_m3_dia_detalle);

        if (lat === null || lon === null) {
            return;
        }

        unique.set(key, {
            key,
            registro: row.registro || "",
            titular: row.titular || "",
            uso: (row.uso || "").trim(),
            fechaRegistro: row.fecha_registro || "",
            municipio: row.municipio_descarga || "",
            estado: row.estado_descarga || "",
            cuerpoReceptor: row.cuerpo_receptor || "",
            lat,
            lon,
            volumeDay
        });
    });

    return Array.from(unique.values());
}

function populateControls() {
    state.parameters.forEach((parameter) => {
        const option = document.createElement("option");
        option.value = parameter;
        option.textContent = parameter;
        parameterSelect.appendChild(option);
    });

    parameterSelect.value = state.selectedParameter;
    yearSlider.min = 0;
    yearSlider.max = Math.max(0, state.years.length - 1);
    yearSlider.step = 1;
    yearSlider.value = 0;
    yearValue.textContent = state.selectedYear;
    toggleRepda.checked = state.showRepda;
    repdaModeSelect.value = state.repdaMode;

    state.repdaUses.forEach((use) => {
        const option = document.createElement("option");
        option.value = use;
        option.textContent = use;
        repdaUseSelect.appendChild(option);
    });

    repdaUseSelect.value = state.repdaUse;
}

function monitorRadius(value, maxValue) {
    if (!maxValue || maxValue <= 0) {
        return 10;
    }
    const normalized = Math.sqrt(value / maxValue);
    return 8 + normalized * 32;
}

function repdaRadius(volume) {
    if (!volume || volume <= 0) {
        return 5;
    }
    return Math.max(5, Math.min(18, Math.log10(volume + 1) * 5.5));
}

function repdaIconSize(volume) {
    if (!volume || volume <= 0) {
        return 18;
    }
    return Math.max(18, Math.min(44, 16 + Math.log10(volume + 1) * 8));
}

function createFactoryIcon(size) {
    return L.divIcon({
        className: "",
        html: `<img class="factory-icon" src="${FACTORY_ICON_PATH}" alt="Fabrica">`,
        iconSize: [size, size],
        iconAnchor: [size / 2, size],
        popupAnchor: [0, -size * 0.75],
        tooltipAnchor: [0, -size * 0.65]
    });
}

function formatNumber(value, digits = 3) {
    return new Intl.NumberFormat("es-MX", {
        maximumFractionDigits: digits,
        minimumFractionDigits: digits
    }).format(value);
}

function updateLegend(entries, parameter) {
    const style = PARAMETER_STYLES[parameter] || PARAMETER_STYLES[DEFAULT_PARAMETER];
    const averages = entries.map((entry) => entry.average).sort((a, b) => a - b);

    if (!averages.length) {
        metricSummary.textContent = "No hay datos disponibles para esta combinación.";
        monitoringLegend.innerHTML = "";
        return;
    }

    const values = [
        averages[0],
        averages[Math.floor(averages.length / 2)],
        averages[averages.length - 1]
    ];

    metricSummary.innerHTML = `
        <strong>${parameter}</strong><br>
        Promedio anual calculado con las mediciones disponibles por sitio.
    `;

    monitoringLegend.innerHTML = "";
    values.forEach((value) => {
        const step = document.createElement("div");
        step.className = "scale-step";

        const bubble = document.createElement("div");
        bubble.className = "scale-bubble";
        const size = monitorRadius(value, values[2]);
        bubble.style.width = `${size}px`;
        bubble.style.height = `${size}px`;
        bubble.style.background = `radial-gradient(circle at 50% 45%, ${style.base} 0%, ${style.solid} 42%, ${style.glow} 74%, rgba(0,0,0,0) 100%)`;

        const label = document.createElement("div");
        label.className = "scale-label";
        label.textContent = `${formatNumber(value, 4)} mg/l`;

        step.appendChild(bubble);
        step.appendChild(label);
        monitoringLegend.appendChild(step);
    });
}

function updateTitles(parameter, year) {
    mapTitle.textContent = `${parameter}: promedio anual por sitio en ${year}`;
    mapSubtitle.textContent = "Activa la capa REPDA para explorar cómo los puntos de monitoreo conviven con descargas registradas en el territorio.";
}

function clearMonitoring() {
    monitoringLayer.clearLayers();
}

function renderMonitoring() {
    clearMonitoring();

    const yearEntries = state.annualIndex[state.selectedYear] || {};
    const entriesMap = yearEntries[state.selectedParameter] || {};
    const entries = Object.values(entriesMap);
    const style = PARAMETER_STYLES[state.selectedParameter] || PARAMETER_STYLES[DEFAULT_PARAMETER];
    const maxValue = entries.reduce((max, entry) => Math.max(max, entry.average), 0);

    updateTitles(state.selectedParameter, state.selectedYear);
    updateLegend(entries, state.selectedParameter);

    entries
        .sort((a, b) => b.average - a.average)
        .forEach((entry) => {
            const radius = monitorRadius(entry.average, maxValue);
            const position = [entry.lat, entry.lon];

            const outer = L.circleMarker(position, {
                pane: "monitoringPane",
                radius: radius * 1.45,
                stroke: false,
                fillColor: style.base,
                fillOpacity: 0.14
            });

            const mid = L.circleMarker(position, {
                pane: "monitoringPane",
                radius: radius * 1.05,
                stroke: false,
                fillColor: style.base,
                fillOpacity: 0.28
            });

            const core = L.circleMarker(position, {
                pane: "monitoringPane",
                radius,
                stroke: false,
                fillColor: style.base,
                fillOpacity: 0.72
            });

            const popupHtml = `
                <div class="popup-card">
                    <h3>${entry.point}</h3>
                    <p><strong>${state.selectedParameter}</strong> en ${state.selectedYear}</p>
                    <div class="popup-grid">
                        <div>
                            <strong>Promedio anual</strong>
                            ${formatNumber(entry.average, 4)} ${entry.unit}
                        </div>
                        <div>
                            <strong>Muestras usadas</strong>
                            ${entry.sampleCount}
                        </div>
                        <div>
                            <strong>Sitio</strong>
                            ${entry.abbreviation || "Sin abreviatura"}
                        </div>
                        <div>
                            <strong>Coordenadas</strong>
                            ${entry.lat.toFixed(4)}, ${entry.lon.toFixed(4)}
                        </div>
                    </div>
                </div>
            `;

            [outer, mid, core].forEach((layer) => {
                layer.bindPopup(popupHtml);
                layer.addTo(monitoringLayer);
            });

            core.bindTooltip(
                `${entry.point}: ${formatNumber(entry.average, 4)} ${entry.unit}`,
                {
                    direction: "top",
                    className: "monitor-label",
                    offset: [0, -10]
                }
            );
        });
}

function renderRepda() {
    repdaClusterLayer.clearLayers();
    repdaPointsLayer.clearLayers();

    state.repdaRows.forEach((row) => {
        if (state.repdaUse !== "ALL" && row.uso !== state.repdaUse) {
            return;
        }

        const size = repdaIconSize(row.volumeDay);
        const popupHtml = `
            <div class="popup-card">
                <h3>${row.titular}</h3>
                <p><strong>Registro REPDA:</strong> ${row.registro}</p>
                <div class="popup-grid">
                    <div>
                        <strong>Uso</strong>
                        ${row.uso || "Sin dato"}
                    </div>
                    <div>
                        <strong>Volumen registrado</strong>
                        ${row.volumeDay !== null ? `${new Intl.NumberFormat("es-MX", { maximumFractionDigits: 2 }).format(row.volumeDay)} m³/día` : "Sin dato"}
                    </div>
                    <div>
                        <strong>Municipio</strong>
                        ${row.municipio || "Sin dato"}
                    </div>
                    <div>
                        <strong>Cuerpo receptor</strong>
                        ${row.cuerpoReceptor || "Sin dato"}
                    </div>
                </div>
            </div>
        `;

        const marker = L.marker([row.lat, row.lon], {
            pane: "repdaPointsPane",
            icon: createFactoryIcon(size)
        }).bindPopup(popupHtml);

        marker.bindTooltip(
            `${row.titular}<br>${row.registro}`,
            {
                direction: "top",
                className: "monitor-label",
                offset: [0, -8]
            }
        );

        marker.on("mouseover", function () {
            this.openPopup();
        });
        marker.on("mouseout", function () {
            this.closePopup();
        });

        repdaPointsLayer.addLayer(marker);
        const clusterMarker = L.marker([row.lat, row.lon], {
            pane: "repdaPointsPane",
            icon: createFactoryIcon(size)
        }).bindPopup(popupHtml);

        clusterMarker.bindTooltip(
            `${row.titular}<br>${row.registro}`,
            {
                direction: "top",
                className: "monitor-label",
                offset: [0, -8]
            }
        );
        clusterMarker.on("mouseover", function () {
            this.openPopup();
        });
        clusterMarker.on("mouseout", function () {
            this.closePopup();
        });

        repdaClusterLayer.addLayer(clusterMarker);
    });
}

function syncRepdaVisibility() {
    if (map.hasLayer(repdaClusterLayer)) {
        map.removeLayer(repdaClusterLayer);
    }
    if (map.hasLayer(repdaPointsLayer)) {
        map.removeLayer(repdaPointsLayer);
    }

    if (!state.showRepda) {
        return;
    }

    if (state.repdaMode === "clusters") {
        repdaClusterLayer.addTo(map);
    } else {
        repdaPointsLayer.addTo(map);
    }
}

function attachEvents() {
    yearSlider.addEventListener("input", () => {
        const yearIndex = Number(yearSlider.value);
        state.selectedYear = state.years[yearIndex];
        yearValue.textContent = state.selectedYear;
        renderMonitoring();
    });

    parameterSelect.addEventListener("change", () => {
        state.selectedParameter = parameterSelect.value;
        renderMonitoring();
    });

    toggleRepda.addEventListener("change", () => {
        state.showRepda = toggleRepda.checked;
        syncRepdaVisibility();
    });

    repdaModeSelect.addEventListener("change", () => {
        state.repdaMode = repdaModeSelect.value;
        syncRepdaVisibility();
    });

    repdaUseSelect.addEventListener("change", () => {
        state.repdaUse = repdaUseSelect.value;
        renderRepda();
        syncRepdaVisibility();
    });
}

async function init() {
    const [qualityRows, repdaRows] = await Promise.all([
        parseCsv("../data/raw/Calidad_agua_quimicos.csv"),
        parseCsv("../data/raw/coordenadas_repda_completo.csv")
    ]);

    state.qualityRows = qualityRows;
    state.repdaRows = prepareRepdaRows(repdaRows);
    state.repdaUses = Array.from(new Set(state.repdaRows.map((row) => row.uso).filter(Boolean))).sort((a, b) => a.localeCompare(b, "es"));
    state.annualIndex = annualAverageIndex(qualityRows);
    state.parameters = Object.keys(
        Object.values(state.annualIndex)[0] || {}
    ).sort((a, b) => a.localeCompare(b, "es"));
    state.years = Object.keys(state.annualIndex).sort((a, b) => Number(b) - Number(a));
    state.selectedParameter = state.parameters.includes(DEFAULT_PARAMETER)
        ? DEFAULT_PARAMETER
        : state.parameters[0];
    state.selectedYear = state.years[0];

    populateControls();
    renderMonitoring();
    renderRepda();
    syncRepdaVisibility();
    attachEvents();
}

init().catch((error) => {
    console.error("No fue posible cargar el prototipo del mapa principal:", error);
});
