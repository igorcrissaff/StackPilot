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
