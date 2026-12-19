const state = {
  waypoints: [
    { x: 35, y: 28, actionType: "INSPECT" },
    { x: 72, y: 60, actionType: "CAPTURE" },
  ],
  latestData: null,
};

const STATUS_COLOR = {
  IDLE: "#059669",
  WORKING: "#2563eb",
  CHARGING: "#ca8a04",
  FAULT: "#ea580c",
  EMERGENCY_STOP: "#dc2626",
  OFFLINE: "#64748b",
};

const STATUS_BADGE = {
  IDLE: "green",
  WORKING: "blue",
  CHARGING: "amber",
  FAULT: "red",
  EMERGENCY_STOP: "red",
  OFFLINE: "slate",
  PENDING: "amber",
  ASSIGNED: "blue",
  RUNNING: "blue",
  PAUSED: "amber",
  COMPLETED: "green",
  FAILED: "red",
  CANCELLED: "slate",
};

function esc(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderWaypoints() {
  const box = document.getElementById("wp-list");
  if (!state.waypoints.length) {
    box.innerHTML = `<span class="hint">请点击左侧地图或“添加随机航点”</span>`;
    return;
  }
  box.innerHTML = state.waypoints
    .map((w, i) => `<span class="wp-chip">#${i + 1} (${w.x}, ${w.y})</span>`)
    .join("");
}

function drawMap(data) {
  const canvas = document.getElementById("fleet-map");
  const ctx = canvas.getContext("2d");
  const W = canvas.width;
  const H = canvas.height;
  const px = (x) => 28 + (x / 100) * (W - 56);
  const py = (y) => 24 + (y / 100) * (H - 48);

  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#f8fafc";
  ctx.fillRect(0, 0, W, H);

  // Grid
  ctx.strokeStyle = "#e2e8f0";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 10; i++) {
    const gx = px(i * 10);
    const gy = py(i * 10);
    ctx.beginPath(); ctx.moveTo(gx, py(0)); ctx.lineTo(gx, py(100)); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(px(0), gy); ctx.lineTo(px(100), gy); ctx.stroke();
  }

  // Charge stations
  (data.robots || []).forEach((r) => {
    const sx = px(r.chargeStation.x), sy = py(r.chargeStation.y);
    ctx.fillStyle = "#fef3c7";
    ctx.strokeStyle = "#d97706";
    ctx.lineWidth = 1.5;
    ctx.fillRect(sx - 8, sy - 8, 16, 16);
    ctx.strokeRect(sx - 8, sy - 8, 16, 16);
  });

  // Draft waypoints
  if (state.waypoints.length) {
    ctx.strokeStyle = "#93c5fd";
    ctx.setLineDash([5, 4]);
    ctx.lineWidth = 2;
    ctx.beginPath();
    state.waypoints.forEach((wp, i) => {
      if (i === 0) ctx.moveTo(px(wp.x), py(wp.y));
      else ctx.lineTo(px(wp.x), py(wp.y));
    });
    ctx.stroke();
    ctx.setLineDash([]);
    state.waypoints.forEach((wp, i) => {
      ctx.fillStyle = "#eff6ff";
      ctx.strokeStyle = "#2563eb";
      ctx.beginPath(); ctx.arc(px(wp.x), py(wp.y), 9, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#1e3a8a"; ctx.font = "bold 10px sans-serif"; ctx.textAlign = "center";
      ctx.fillText(String(i + 1), px(wp.x), py(wp.y) + 3.5);
    });
  }

  // Active task waypoints
  (data.tasks || [])
    .filter((t) => t.status === "RUNNING" || t.status === "PAUSED")
    .forEach((t) => {
      t.waypoints.forEach((wp) => {
        ctx.fillStyle = wp.reached ? "#d1fae5" : "#fef9c3";
        ctx.strokeStyle = wp.reached ? "#059669" : "#ca8a04";
        ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.arc(px(wp.targetX), py(wp.targetY), 6, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      });
    });

  // Robots & trails
  (data.robots || []).forEach((r) => {
    if (r.trail && r.trail.length > 1) {
      ctx.strokeStyle = STATUS_COLOR[r.status] || "#475569";
      ctx.globalAlpha = 0.35;
      ctx.lineWidth = 2;
      ctx.beginPath();
      r.trail.forEach((pt, idx) => {
        if (idx === 0) ctx.moveTo(px(pt.x), py(pt.y));
        else ctx.lineTo(px(pt.x), py(pt.y));
      });
      ctx.stroke();
      ctx.globalAlpha = 1.0;
    }
    const rx = px(r.posX), ry = py(r.posY);
    const col = STATUS_COLOR[r.status] || "#475569";
    ctx.fillStyle = col;
    ctx.beginPath(); ctx.arc(rx, ry, 11, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; ctx.stroke();

    ctx.fillStyle = "#0f172a";
    ctx.font = "bold 11px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`${r.robotId} (${r.batteryLevel}%)`, rx, ry - 16);
  });
}

function renderDashboard(data) {
  state.latestData = data;
  const s = data.stats;
  document.getElementById("stats-grid").innerHTML = [
    ["在线机器人总数", s.totalRobots, "#0f172a"],
    ["空闲可调度 (IDLE)", s.idleRobots, "#059669"],
    ["作业中 (WORKING)", s.workingRobots, "#2563eb"],
    ["充电中 (CHARGING)", s.chargingRobots, "#d97706"],
    ["异常 / 急停", s.faultOrStopRobots, "#dc2626"],
    ["活跃任务 / 排队", `${s.activeTasks} / ${s.pendingTasks}`, "#2563eb"],
    ["未关闭告警", s.openAlerts, s.openAlerts > 0 ? "#dc2626" : "#059669"],
  ]
    .map(
      ([lbl, val, col]) =>
        `<div class="stat-card"><div class="label">${lbl}</div><div class="value" style="color:${col}">${val}</div></div>`
    )
    .join("");

  document.getElementById("robots-tbody").innerHTML = data.robots
    .map(
      (r) => `
      <tr>
        <td><b>${esc(r.robotId)}</b></td>
        <td>${esc(r.name)}<br><span class="hint">${esc(r.model)}</span></td>
        <td><span class="badge ${STATUS_BADGE[r.status] || "slate"}">${esc(r.status)}</span></td>
        <td>${r.batteryLevel}%</td>
        <td>${r.temperature}℃</td>
        <td>(${r.posX}, ${r.posY})</td>
        <td>${esc(r.currentTaskId || "—")}</td>
        <td>
          ${
            r.status === "EMERGENCY_STOP"
              ? `<button class="btn success sm" onclick="robotAction('${r.robotId}','release')">解除急停</button>`
              : `<button class="btn danger sm" onclick="robotAction('${r.robotId}','estop')">紧急急停</button>`
          }
          <button class="btn warn sm" onclick="robotAction('${r.robotId}','charge')">回充</button>
          <button class="btn ghost sm" onclick="simulateFault('${r.robotId}','LOW_BATTERY')">模拟低电</button>
          <button class="btn ghost sm" onclick="simulateFault('${r.robotId}','SENSOR_FAULT')">模拟故障</button>
        </td>
      </tr>`
    )
    .join("");

  document.getElementById("tasks-tbody").innerHTML = data.tasks.length
    ? data.tasks
        .map(
          (t) => `
        <tr>
          <td>${esc(t.taskId)}</td>
          <td>${esc(t.title)}</td>
          <td><span class="badge ${STATUS_BADGE[t.status] || "slate"}">${esc(t.status)}</span></td>
          <td>${esc(t.assignedRobotId || "排队中")}</td>
          <td>${t.progress}%</td>
          <td>
            ${t.status === "RUNNING" ? `<button class="btn warn sm" onclick="taskAction('${t.taskId}','pause')">暂停</button>` : ""}
            ${t.status === "PAUSED" ? `<button class="btn success sm" onclick="taskAction('${t.taskId}','resume')">恢复</button>` : ""}
            ${["PENDING", "ASSIGNED", "PAUSED"].includes(t.status) ? `<button class="btn ghost sm" onclick="taskAction('${t.taskId}','cancel')">取消</button>` : ""}
          </td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="hint">暂无任务，请在右上角创建并下发新任务</td></tr>`;

  document.getElementById("alerts-tbody").innerHTML = data.alerts.length
    ? data.alerts
        .slice(0, 20)
        .map(
          (a) => `
        <tr>
          <td><span class="badge ${a.severity === "CRITICAL" ? "red" : "amber"}">${esc(a.severity)}</span></td>
          <td>${esc(a.robotId)}</td>
          <td style="white-space:normal">${esc(a.message)}</td>
          <td>
            ${
              a.resolved
                ? `<span class="badge green">已解除</span>`
                : `<button class="btn success sm" onclick="resolveAlert('${a.alertId}')">确认复位</button>`
            }
          </td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="hint">当前系统无告警记录</td></tr>`;

  document.getElementById("logs-tbody").innerHTML = data.logs
    .map(
      (l) => `
      <tr>
        <td>${esc(l.createdAt.replace("T", " ").slice(0, 19))}</td>
        <td>${esc(l.operatorId)}</td>
        <td><span class="badge slate">${esc(l.action)}</span></td>
        <td>${esc(l.targetId)}</td>
        <td style="white-space:normal">${esc(l.detail)}</td>
      </tr>`
    )
    .join("");

  drawMap(data);
}

async function fetchDashboard() {
  try {
    const res = await fetch("/api/dashboard");
    const data = await res.json();
    renderDashboard(data);
  } catch (e) {
    console.error(e);
  }
}

async function robotAction(rid, action) {
  if (action === "estop" && !confirm(`确认对机器人 ${rid} 下发最高优先级紧急急停指令？`)) return;
  await fetch(`/api/robots/${rid}/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  fetchDashboard();
}

async function simulateFault(rid, type) {
  await fetch(`/api/robots/${rid}/fault`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ type }),
  });
  fetchDashboard();
}

async function taskAction(tid, action) {
  await fetch(`/api/tasks/${tid}/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  fetchDashboard();
}

async function resolveAlert(aid) {
  await fetch(`/api/alerts/${aid}/resolve`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  fetchDashboard();
}

document.getElementById("fleet-map").addEventListener("click", (ev) => {
  const rect = ev.target.getBoundingClientRect();
  const sx = ((ev.clientX - rect.left) / rect.width) * ev.target.width;
  const sy = ((ev.clientY - rect.top) / rect.height) * ev.target.height;
  const x = Math.max(0, Math.min(100, Math.round(((sx - 28) / (ev.target.width - 56)) * 100)));
  const y = Math.max(0, Math.min(100, Math.round(((sy - 24) / (ev.target.height - 48)) * 100)));
  state.waypoints.push({ x, y, actionType: "INSPECT" });
  renderWaypoints();
  if (state.latestData) drawMap(state.latestData);
});

document.getElementById("btn-add-wp").addEventListener("click", () => {
  state.waypoints.push({
    x: 15 + Math.floor(Math.random() * 75),
    y: 15 + Math.floor(Math.random() * 70),
    actionType: "INSPECT",
  });
  renderWaypoints();
  if (state.latestData) drawMap(state.latestData);
});

document.getElementById("btn-clear-wp").addEventListener("click", () => {
  state.waypoints = [];
  renderWaypoints();
  if (state.latestData) drawMap(state.latestData);
});

document.getElementById("task-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const fb = document.getElementById("task-feedback");
  const payload = {
    title: document.getElementById("task-title").value.trim(),
    taskType: document.getElementById("task-type").value,
    priority: Number(document.getElementById("task-priority").value),
    waypoints: state.waypoints,
  };
  const res = await fetch("/api/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (data.ok) {
    fb.className = "feedback ok";
    fb.textContent = data.queued
      ? `任务 ${data.task.taskId} 已加入待调度队列，等待空闲机器人释放。`
      : `任务 ${data.task.taskId} 已由最近策略调度至 ${data.assignedRobot.robotId}！`;
    document.getElementById("task-title").value = "";
    fetchDashboard();
  } else {
    fb.className = "feedback err";
    fb.textContent = data.error || "下发失败";
  }
});

renderWaypoints();
fetchDashboard();
setInterval(fetchDashboard, 1000);
