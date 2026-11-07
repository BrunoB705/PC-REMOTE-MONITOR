async function updateDashboard() {
    try {
        const res = await apiFetch("/api/metrics");
        if (res.status === 401) {
            clearApiKey();
            location.reload();
            return;
        }
        if (!res.ok) return;
        const data = await res.json();

        // CPU
        if (data.cpu) {
            if (data.cpu.usage !== null && data.cpu.usage !== undefined) {
                const cpuUsageEl = document.getElementById("cpu-usage");
                if (cpuUsageEl) {
                    cpuUsageEl.textContent = `${Math.round(data.cpu.usage)} %`;
                }
            }
            if (data.cpu.temperature !== null && data.cpu.temperature !== undefined) {
                const cpuTempEl = document.getElementById("cpu-temp");
                if (cpuTempEl) {
                    cpuTempEl.textContent = `${Math.round(data.cpu.temperature)} °C`;
                }
            }
        }

        // RAM
        if (data.memory) {
            const ramInfoEl = document.getElementById("ram-info");
            if (ramInfoEl) {
                const used = data.memory.used;
                const total = Math.round(data.memory.total);
                const pct = Math.round(data.memory.percentage);
                ramInfoEl.textContent = `${used} / ${total} GB (${pct}%)`;
            }
        }

        // GPU (if supported in future responses)
        if (data.gpu) {
            if (data.gpu.name) {
                const gpuNameEl = document.getElementById("gpu-name");
                if (gpuNameEl) gpuNameEl.textContent = data.gpu.name;
            }
            if (data.gpu.temperature !== null && data.gpu.temperature !== undefined) {
                const gpuTempEl = document.getElementById("gpu-temp");
                if (gpuTempEl) gpuTempEl.textContent = `${Math.round(data.gpu.temperature)} °C`;
            }
            if (data.gpu.usage !== null && data.gpu.usage !== undefined) {
                const gpuUsageEl = document.getElementById("gpu-usage");
                if (gpuUsageEl) gpuUsageEl.textContent = `${Math.round(data.gpu.usage)} %`;
            }
        }

        // Motherboard
        if (data.motherboard &&
            data.motherboard.temperature !== null &&
            data.motherboard.temperature !== undefined) {
            const moboTempEl = document.getElementById("mobo-temp");
            if (moboTempEl) moboTempEl.textContent = `${Math.round(data.motherboard.temperature)} °C`;
        }
    } catch (err) {
        console.error("Error fetching metrics:", err);
    }
}

// System actions (Fase 2): todas pasan por el modal de confirmación
const SYSTEM_ACTIONS = {
    reiniciar: "Reiniciar la PC",
    apagar: "Apagar la PC",
    suspender: "Suspender la PC",
    bloquear: "Bloquear la PC",
    apagar_pantalla: "Apagar la pantalla",
    cancelar: "Cancelar el apagado programado",
};

let pendingConfirm = null;
let toastTimer = null;

function showToast(message) {
    const toast = document.getElementById("toast");
    if (!toast) return;
    toast.textContent = message;
    toast.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.add("hidden"), 4000);
}

function openConfirm(text, onOk) {
    pendingConfirm = onOk;
    document.getElementById("confirm-text").textContent = text;
    document.getElementById("confirm-overlay").classList.remove("hidden");
}

function closeConfirm() {
    pendingConfirm = null;
    document.getElementById("confirm-overlay").classList.add("hidden");
}

async function runSystemAction(action) {
    try {
        const res = await apiFetch(`/api/system/${action}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ confirm: true }),
        });
        if (res.status === 401) {
            clearApiKey();
            location.reload();
            return;
        }
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.delay && COUNTDOWN_ACTIONS[action]) {
            startCountdown(action, data.delay);
            return;
        }
        showToast(res.ok ? (data.message || "Acción enviada") : (data.detail || "No se pudo ejecutar la acción"));
    } catch (e) {
        showToast("Sin conexión con el servidor");
    }
}

async function runMediaAction(action) {
    try {
        const res = await apiFetch(`/api/media/${action}`, { method: "POST" });
        if (res.status === 401) {
            clearApiKey();
            location.reload();
            return;
        }
        const data = await res.json().catch(() => ({}));
        showToast(res.ok ? (data.message || "Acción ejecutada") : (data.detail || data.message || "No se pudo ejecutar la acción"));
    } catch (e) {
        showToast("Sin conexión con el servidor");
    }
}

// Ventana con contador para apagar/reiniciar
const COUNTDOWN_ACTIONS = {
    apagar: "Apagando la PC",
    reiniciar: "Reiniciando la PC",
};

let countdownTimer = null;

function stopCountdown() {
    clearInterval(countdownTimer);
    countdownTimer = null;
    document.getElementById("countdown-overlay").classList.add("hidden");
}

function startCountdown(action, seconds) {
    stopCountdown();
    document.getElementById("countdown-text").textContent = COUNTDOWN_ACTIONS[action];
    document.getElementById("countdown-number").textContent = seconds;
    document.getElementById("countdown-overlay").classList.remove("hidden");

    let left = seconds;
    countdownTimer = setInterval(() => {
        left -= 1;
        if (left <= 0) {
            stopCountdown();
            return;
        }
        document.getElementById("countdown-number").textContent = left;
    }, 1000);
}

document.getElementById("countdown-cancel").addEventListener("click", () => {
    stopCountdown();
    runSystemAction("cancelar");
});

document.querySelectorAll(".btn").forEach(btn => {
    btn.addEventListener("click", () => {
        const action = btn.dataset.action;
        if (!action) return;

        if (SYSTEM_ACTIONS[action]) {
            openConfirm(`¿${SYSTEM_ACTIONS[action]}?`, () => runSystemAction(action));
            return;
        }

        // Media (Fase 3): feedback de éxito/error en el toast
        runMediaAction(action);
    });
});

document.getElementById("confirm-ok").addEventListener("click", () => {
    const onOk = pendingConfirm;
    closeConfirm();
    if (onOk) onOk();
});

document.getElementById("confirm-cancel").addEventListener("click", closeConfirm);

// Lista de procesos (Fase 4): polling junto a las métricas y cierre con confirmación
let processesInFlight = false;

async function refreshProcesses() {
    if (processesInFlight) return;
    processesInFlight = true;
    try {
        const res = await apiFetch("/api/processes");
        if (res.status === 401) {
            clearApiKey();
            location.reload();
            return;
        }
        if (!res.ok) return;

        const data = await res.json();
        renderProcesses(data.processes || []);

        const countEl = document.getElementById("process-count");
        if (countEl) countEl.textContent = `${data.count ?? 0}`;
    } catch (err) {
        console.error("Error fetching processes:", err);
    } finally {
        processesInFlight = false;
    }
}

function renderProcesses(processes) {
    const list = document.getElementById("process-list");
    if (!list) return;

    list.replaceChildren();
    for (const proc of processes) {
        const row = document.createElement("li");
        row.className = "process-row";

        const name = document.createElement("span");
        name.className = "process-name";
        name.textContent = proc.name;
        name.title = proc.name;

        const metrics = document.createElement("span");
        metrics.className = "process-metrics";
        metrics.textContent = `${Math.round(proc.memory_mb)} MB · ${Math.round(proc.cpu_percent)}%`;

        const kill = document.createElement("button");
        kill.className = "btn btn-kill";
        kill.type = "button";
        kill.dataset.kill = String(proc.pid);
        kill.dataset.name = proc.name;
        kill.textContent = "Cerrar";

        row.append(name, metrics, kill);
        list.appendChild(row);
    }
}

async function killProcess(pid) {
    try {
        const res = await apiFetch(`/api/processes/${pid}/kill`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ confirm: true }),
        });
        if (res.status === 401) {
            clearApiKey();
            location.reload();
            return;
        }

        const data = await res.json().catch(() => ({}));
        if (res.status === 403) {
            showToast("Ese proceso está protegido");
        } else if (res.ok) {
            showToast(data.message || "Proceso terminado");
            refreshProcesses();
        } else {
            showToast(data.detail || "No se pudo terminar el proceso");
        }
    } catch (err) {
        showToast("Sin conexión con el servidor");
    }
}

// Delegación: un solo listener sobrevive a cada re-render de la lista.
const processListEl = document.getElementById("process-list");
if (processListEl) {
    processListEl.addEventListener("click", (event) => {
        const button = event.target.closest("button[data-kill]");
        if (!button) return;
        const name = button.dataset.name || "este proceso";
        openConfirm(`¿Cerrar ${name}?`, () => killProcess(button.dataset.kill));
    });
}

// Lanzador de programas (Fase 4): el catálogo se pide una sola vez tras autenticar
async function refreshPrograms() {
    try {
        const res = await apiFetch("/api/programs");
        if (res.status === 401) {
            clearApiKey();
            location.reload();
            return;
        }
        if (!res.ok) {
            const data = await res.json().catch(() => ({}));
            showToast(data.detail || "No se pudo cargar la lista de programas");
            return;
        }

        const data = await res.json();
        renderPrograms(data.programs || []);
    } catch (err) {
        console.error("Error fetching programs:", err);
    }
}

function renderPrograms(programs) {
    const grid = document.getElementById("programs-grid");
    if (!grid) return;

    grid.replaceChildren();
    for (const prog of programs) {
        const button = document.createElement("button");
        button.className = "btn";
        button.type = "button";
        button.dataset.alias = prog.alias;
        button.textContent = prog.name;
        button.disabled = !prog.available;
        if (!prog.available) button.title = "El programa no está disponible";
        grid.appendChild(button);
    }
}

async function launchProgram(alias) {
    try {
        const res = await apiFetch(`/api/programs/${encodeURIComponent(alias)}/launch`, {
            method: "POST",
        });
        if (res.status === 401) {
            clearApiKey();
            location.reload();
            return;
        }

        const data = await res.json().catch(() => ({}));
        showToast(res.ok
            ? (data.message || "Programa iniciado")
            : (data.detail || "No se pudo iniciar el programa"));
    } catch (err) {
        showToast("Sin conexión con el servidor");
    }
}

// Delegación: los botones se crean después de autenticar, así que el listener va en la grilla.
const programsGridEl = document.getElementById("programs-grid");
if (programsGridEl) {
    programsGridEl.addEventListener("click", (event) => {
        const button = event.target.closest("button[data-alias]");
        if (!button || button.disabled) return;
        launchProgram(button.dataset.alias);
    });
}

initAuth(() => {
    updateDashboard();
    setInterval(updateDashboard, 2000);

    refreshProcesses();
    setInterval(refreshProcesses, 2000);

    refreshPrograms();
});
