(function () {
    "use strict";

    /* ------------------------------------------------------------------ */
    /* Painéis (compose / logs)                                             */
    /* ------------------------------------------------------------------ */

    function closePanel(panelId) {
        var panel = document.getElementById(panelId);
        if (panel) {
            panel.outerHTML = '<div id="' + panelId + '" class="mt-4"></div>';
        }
    }

    /* ------------------------------------------------------------------ */
    /* Filtro de tabelas                                                   */
    /* ------------------------------------------------------------------ */

    function filterRows(input) {
        var selector = input.getAttribute("data-filter-rows");
        if (!selector) {
            return;
        }
        var term = input.value.toLowerCase();
        document.querySelectorAll(selector).forEach(function (row) {
            var match = row.innerText.toLowerCase().indexOf(term) !== -1;
            row.style.display = match ? "" : "none";
        });
    }

    function reapplyActiveFilters() {
        document.querySelectorAll("[data-filter-rows]").forEach(function (input) {
            if (input.value) {
                filterRows(input);
            }
        });
    }

    /* ------------------------------------------------------------------ */
    /* Contagem progressiva dos KPIs (só em nodeValue)                     */
    /* ------------------------------------------------------------------ */

    var reduceMotion = window.matchMedia &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function countUp() {
        if (reduceMotion) {
            return;
        }
        document.querySelectorAll("[data-count]").forEach(function (node) {
            if (node.dataset.counted === "1") {
                return;
            }
            var textNode = node.firstChild;
            if (!textNode || textNode.nodeType !== 3) {
                return;
            }
            node.dataset.counted = "1";
            var target = parseInt(node.dataset.count, 10);
            if (isNaN(target) || target === 0) {
                return;
            }
            var duration = 650;
            var start = null;
            function step(ts) {
                if (!start) { start = ts; }
                var progress = Math.min((ts - start) / duration, 1);
                var current = Math.round(target * progress);
                textNode.nodeValue = String(current);
                if (progress < 1) {
                    requestAnimationFrame(step);
                } else {
                    textNode.nodeValue = String(target);
                }
            }
            requestAnimationFrame(step);
        });
    }

    /* ------------------------------------------------------------------ */
    /* Delegação de eventos                                                */
    /* ------------------------------------------------------------------ */

    document.addEventListener("click", function (event) {
        var target = event.target.closest("[data-action]");
        if (!target) {
            return;
        }
        var action = target.getAttribute("data-action");
        if (action === "close-panel") {
            event.preventDefault();
            closePanel(target.getAttribute("data-panel"));
        } else if (action === "copy") {
            event.preventDefault();
            var source = document.querySelector(target.getAttribute("data-copy-target"));
            if (source && navigator.clipboard) {
                navigator.clipboard.writeText(source.innerText || source.textContent || "");
            }
        }
    });

    document.addEventListener("input", function (event) {
        var input = event.target.closest("[data-filter-rows]");
        if (input) {
            filterRows(input);
        }
    });

    document.addEventListener("htmx:configRequest", function (event) {
        var meta = document.querySelector('meta[name="csrf-token"]');
        if (meta && meta.content) {
            event.detail.headers["X-CSRF-Token"] = meta.content;
        }
    });

    document.addEventListener("htmx:afterSwap", reapplyActiveFilters);
    document.addEventListener("DOMContentLoaded", countUp);
})();
