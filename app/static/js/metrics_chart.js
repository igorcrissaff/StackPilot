(function () {
    var CHARTS = [
        { key: "cpu", canvasId: "metrics-chart-cpu", color: "#1e5aae" },
        { key: "memory", canvasId: "metrics-chart-memory", color: "#2fbf9b" },
        { key: "disk", canvasId: "metrics-chart-disk", color: "#e8a317" },
        { key: "swap", canvasId: "metrics-chart-swap", color: "#7c3aed" }
    ];

    window.metricsCharts = window.metricsCharts || {};

    function parseData() {
        var el = document.getElementById("metrics-chart-data");
        if (!el) {
            return null;
        }
        try {
            return JSON.parse(el.textContent);
        } catch (error) {
            return null;
        }
    }

    function formatLabels(labels) {
        return (labels || []).map(function (timestamp) {
            if (!timestamp) return "";
            var date = new Date(timestamp * 1000);
            return date.toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
                second: "2-digit"
            });
        });
    }

    function buildOptions() {
        return {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            interaction: { mode: "index", intersect: false },
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: function (context) {
                            var val = context.parsed.y;
                            return val !== null && val !== undefined ? val.toFixed(1) + "%" : "—";
                        }
                    }
                }
            },
            scales: {
                x: {
                    ticks: { color: "#7c8397", maxTicksLimit: 6, font: { size: 9 } },
                    grid: { color: "#e9ecf3" }
                },
                y: {
                    min: 0,
                    max: 100,
                    ticks: {
                        color: "#7c8397",
                        font: { size: 9 },
                        callback: function (value) { return value + "%"; }
                    },
                    grid: { color: "#e9ecf3" }
                }
            }
        };
    }

    function renderChart(def, data, labels) {
        var canvas = document.getElementById(def.canvasId);
        if (!canvas) {
            return;
        }
        var values = data[def.key];
        if (!Array.isArray(values)) {
            values = [];
        }

        var hasData = values.some(function (value) { return value !== null && value !== undefined; });

        var datasets = [{
            data: values,
            borderColor: def.color,
            backgroundColor: def.color + "18",
            borderWidth: 2,
            pointRadius: hasData ? 2 : 0,
            pointHoverRadius: 5,
            tension: 0.3,
            spanGaps: true,
            fill: true
        }];

        var existing = window.metricsCharts[def.key];
        if (existing && existing.canvas === canvas) {
            existing.data.labels = labels;
            existing.data.datasets = datasets;
            existing.update("none");
            return;
        }

        if (existing) {
            existing.destroy();
        }

        window.metricsCharts[def.key] = new Chart(canvas, {
            type: "line",
            data: { labels: labels, datasets: datasets },
            options: buildOptions()
        });
    }

    function render() {
        var data = parseData();
        if (!data || typeof Chart === "undefined") {
            return;
        }
        var swapCard = document.getElementById("metrics-chart-swap-card");
        if (swapCard) {
            swapCard.style.display = (data.swap_total && data.swap_total > 0) ? "" : "none";
        }

        var labels = formatLabels(data.labels);
        CHARTS.forEach(function (def) {
            renderChart(def, data, labels);
        });
    }

    window.renderMetricsCharts = render;

    function init() {
        render();
        if (typeof Chart === "undefined") {
            var retries = 0;
            var timer = setInterval(function () {
                retries++;
                render();
                if (typeof Chart !== "undefined" || retries > 25) {
                    clearInterval(timer);
                }
            }, 150);
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }

    window.addEventListener("load", render);
    document.addEventListener("htmx:afterSwap", render);
    document.addEventListener("htmx:afterSettle", render);

    if (window.MutationObserver) {
        var obs = new MutationObserver(function () {
            render();
        });
        var attachObserver = function () {
            var target = document.getElementById("server-section") || document.getElementById("system-metrics");
            if (target) {
                obs.observe(target, { childList: true, subtree: true });
            }
        };
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", attachObserver);
        } else {
            attachObserver();
        }
    }
})();
