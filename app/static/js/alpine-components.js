(function () {
    "use strict";

    document.addEventListener("alpine:init", function () {
        /* -------------------------------------------------------------- */
        /* Shell principal do painel (TailAdmin layout + Docker status)   */
        /* -------------------------------------------------------------- */

        Alpine.data("panelShell", function (initialDockerOnline) {
            return {
                sidebarMobile: false,
                sidebarCollapsed: false,
                dockerOnline: Boolean(initialDockerOnline),

                setDockerOnline(value) {
                    this.dockerOnline = Boolean(value);
                },

                toggleMobileSidebar() {
                    this.sidebarMobile = !this.sidebarMobile;
                },

                closeMobileSidebar() {
                    this.sidebarMobile = false;
                },

                toggleSidebarCollapse() {
                    this.sidebarCollapsed = !this.sidebarCollapsed;
                },
            };
        });

        /* -------------------------------------------------------------- */
        /* Tabela de containers (filtros, seleção e ações em lote)        */
        /* -------------------------------------------------------------- */

        Alpine.data("containerTable", function () {
            return {
                statusFilter: "all",
                stackFilter: "all",
                search: "",
                selected: [],
                visibleCount: 0,

                init() {
                    this.applyFilters();
                },

                setStatus(status) {
                    this.statusFilter = status;
                    this.applyFilters();
                },

                getRows() {
                    return Array.from(this.$el.querySelectorAll("[data-container-row]"));
                },

                applyFilters() {
                    var term = (this.search || "").trim().toLowerCase();
                    var count = 0;
                    this.getRows().forEach((row) => {
                        var group = row.getAttribute("data-status-group") || "";
                        var stack = row.getAttribute("data-stack") || "__none__";
                        var haystack = row.getAttribute("data-search") || "";
                        var matchStatus = this.statusFilter === "all" || group === this.statusFilter;
                        var matchStack = this.stackFilter === "all" || stack === this.stackFilter;
                        var matchSearch = !term || haystack.indexOf(term) !== -1;
                        var visible = matchStatus && matchStack && matchSearch;
                        row.style.display = visible ? "" : "none";
                        if (visible) {
                            count += 1;
                        }
                    });
                    this.visibleCount = count;
                },

                visibleIds() {
                    return this.getRows()
                        .filter((row) => row.style.display !== "none")
                        .map((row) => {
                            var cb = row.querySelector('input[type="checkbox"][name="container_ids"]');
                            return cb ? cb.value : "";
                        })
                        .filter(Boolean);
                },

                allVisibleSelected() {
                    var ids = this.visibleIds();
                    return ids.length > 0 && ids.every((id) => this.selected.indexOf(id) !== -1);
                },

                toggleAllVisible(checked) {
                    var ids = this.visibleIds();
                    if (checked) {
                        var set = new Set(this.selected.concat(ids));
                        this.selected = Array.from(set);
                    } else {
                        this.selected = this.selected.filter((id) => ids.indexOf(id) === -1);
                    }
                },

                clearSelection() {
                    this.selected = [];
                },
            };
        });

        /* -------------------------------------------------------------- */
        /* Painel de inspeção do container                                */
        /* -------------------------------------------------------------- */

        Alpine.data("containerInspect", function () {
            return {
                tab: "overview",
                showSecrets: false,
                envFilter: "",
            };
        });

        /* -------------------------------------------------------------- */
        /* Visualizador de logs refinado                                  */
        /* -------------------------------------------------------------- */

        Alpine.data("logViewer", function (containerId, initialTail, initialTimestamps) {
            return {
                containerId: containerId,
                tail: String(initialTail || 100),
                timestamps: Boolean(initialTimestamps),
                query: "",
                rawText: "",
                matchText: "",

                init() {
                    if (this.$refs.logPre) {
                        this.rawText = this.$refs.logPre.textContent || "";
                    }
                },

                reload() {
                    if (typeof htmx === "undefined") {
                        return;
                    }
                    var url =
                        "/containers/" +
                        encodeURIComponent(this.containerId) +
                        "/logs?tail=" +
                        encodeURIComponent(this.tail) +
                        "&timestamps=" +
                        (this.timestamps ? "true" : "false");
                    htmx.ajax("GET", url, { target: "#container-logs", swap: "outerHTML" });
                },

                filterLines() {
                    if (!this.$refs.logPre) {
                        return;
                    }
                    var term = (this.query || "").trim().toLowerCase();
                    if (!term) {
                        this.$refs.logPre.textContent = this.rawText;
                        this.matchText = "";
                        return;
                    }
                    var lines = this.rawText.split(/\r?\n/);
                    var matched = lines.filter((line) => line.toLowerCase().indexOf(term) !== -1);
                    this.$refs.logPre.textContent = matched.length
                        ? matched.join("\n")
                        : "Nenhuma linha encontrada para o filtro informado.";
                    this.matchText = matched.length + " de " + lines.length + " linha(s)";
                },

                downloadLogs() {
                    var content = this.rawText || "";
                    var blob = new Blob([content], { type: "text/plain;charset=utf-8" });
                    var url = URL.createObjectURL(blob);
                    var a = document.createElement("a");
                    a.href = url;
                    a.download = "container-" + String(this.containerId).slice(0, 12) + ".log";
                    document.body.appendChild(a);
                    a.click();
                    document.body.removeChild(a);
                    URL.revokeObjectURL(url);
                },
            };
        });

        /* -------------------------------------------------------------- */
        /* Abas da página Docker (Images / Containers)                    */
        /* -------------------------------------------------------------- */

        Alpine.data("dockerTabs", function (initialTab) {
            return {
                tab: initialTab || "images",

                setTab(nextTab) {
                    this.tab = nextTab;
                },
            };
        });

        /* -------------------------------------------------------------- */
        /* Editor de Compose com modos Simples / Avançado / .env         */
        /* -------------------------------------------------------------- */

        Alpine.data("composeForm", function (initialTab) {
            return {
                tab: initialTab === "advanced" ? "advanced" : "simple",

                setTab(nextTab) {
                    this.tab = nextTab;
                },

                addRow(kind) {
                    var template = document.querySelector('#compose-form [data-row-template="' + kind + '"]');
                    var container = document.querySelector('#compose-form [data-rows="' + kind + '"]');
                    if (!template || !container) {
                        return;
                    }
                    container.appendChild(template.content.cloneNode(true));
                    var rows = container.querySelectorAll("[data-row]");
                    var last = rows[rows.length - 1];
                    var input = last && last.querySelector("input");
                    if (input) {
                        input.focus();
                    }
                },

                indent(event) {
                    if (!event || event.key !== "Tab") {
                        return;
                    }
                    event.preventDefault();
                    var element = event.target;
                    var start = element.selectionStart;
                    var end = element.selectionEnd;
                    element.value =
                        element.value.substring(0, start) +
                        "  " +
                        element.value.substring(end);
                    element.selectionStart = start + 2;
                    element.selectionEnd = start + 2;
                },
            };
        });

        /* -------------------------------------------------------------- */
        /* Editor de Docker Compose (abas YAML / .env)                   */
        /* -------------------------------------------------------------- */

        Alpine.data("composeEditor", function () {
            return {
                tab: "yaml",

                setTab(nextTab) {
                    this.tab = nextTab;
                },

                indent(event) {
                    if (!event || event.key !== "Tab") {
                        return;
                    }
                    event.preventDefault();
                    var element = event.target;
                    var start = element.selectionStart;
                    var end = element.selectionEnd;
                    element.value =
                        element.value.substring(0, start) +
                        "  " +
                        element.value.substring(end);
                    element.selectionStart = start + 2;
                    element.selectionEnd = start + 2;
                },
            };
        });

        /* -------------------------------------------------------------- */
        /* Confirmação de remoção de imagem (modal)                      */
        /* -------------------------------------------------------------- */

        Alpine.data("imageList", function () {
            return {
                confirmOpen: false,
                target: "",

                ask(identifier) {
                    this.target = identifier;
                    this.confirmOpen = true;
                },

                cancel() {
                    this.confirmOpen = false;
                },
            };
        });

        /* -------------------------------------------------------------- */
        /* Toasts de tarefas em segundo plano                            */
        /* -------------------------------------------------------------- */

        Alpine.data("taskNotifications", function () {
            return {
                toasts: [],
                seen: {},
                started: {},
                initialized: false,
                seq: 0,
                timer: null,

                init() {
                    this.poll();
                    this.timer = setInterval(() => this.poll(), 2500);
                },

                destroy() {
                    if (this.timer) {
                        clearInterval(this.timer);
                        this.timer = null;
                    }
                },

                onTaskStarted(detail) {
                    if (!detail || !detail.id) {
                        return;
                    }
                    if (this.seen[detail.id] === "completed" || this.seen[detail.id] === "failed") {
                        return;
                    }
                    this.seen[detail.id] = detail.status || "running";
                    if (this.started[detail.id]) {
                        return;
                    }
                    this.started[detail.id] = true;
                    this.push(
                        "info",
                        detail.title || "Tarefa iniciada",
                        "Executando em segundo plano…"
                    );
                },

                push(type, title, message) {
                    var key = ++this.seq;
                    this.toasts.push({ key: key, type: type, title: title, message: message });
                    if (type !== "error") {
                        setTimeout(() => this.dismiss(key), 5000);
                    }
                },

                dismiss(key) {
                    this.toasts = this.toasts.filter((t) => t.key !== key);
                },

                notifyFinished(task) {
                    window.dispatchEvent(
                        new CustomEvent("task-finished", {
                            detail: { id: task.id, status: task.status },
                        })
                    );
                },

                async poll() {
                    try {
                        var res = await fetch("/tasks/state", {
                            headers: { Accept: "application/json" },
                        });
                        if (!res.ok) {
                            return;
                        }
                        var data = await res.json();
                        var tasks = data.tasks || [];
                        if (!this.initialized) {
                            tasks.forEach((t) => {
                                this.seen[t.id] = t.status;
                            });
                            this.initialized = true;
                            return;
                        }
                        tasks.forEach((t) => {
                            var prev = this.seen[t.id];
                            if (prev === undefined) {
                                if (t.status === "running") {
                                    if (!this.started[t.id]) {
                                        this.started[t.id] = true;
                                        this.push("info", t.title, "Executando em segundo plano…");
                                    }
                                } else if (t.status === "completed" || t.status === "failed") {
                                    if (t.status === "completed") {
                                        this.push("success", t.title, "Concluída com sucesso.");
                                    } else {
                                        this.push("error", t.title, "A tarefa falhou.");
                                    }
                                    this.notifyFinished(t);
                                }
                            } else if (prev === "running" && t.status === "completed") {
                                this.push("success", t.title, "Concluída com sucesso.");
                                this.notifyFinished(t);
                            } else if (prev === "running" && t.status === "failed") {
                                this.push("error", t.title, "A tarefa falhou.");
                                this.notifyFinished(t);
                            }
                            this.seen[t.id] = t.status;
                        });
                    } catch (err) {
                        /* polling silencioso */
                    }
                },
            };
        });
    });
})();
