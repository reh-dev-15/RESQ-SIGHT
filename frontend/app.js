(function () {
  const state = {
    plan: null,
    detections: null,
    accuracy: null,
    selectedZoneId: null,
    map: null,
    layerGroup: null,
  };

  const els = {
    contrastBtn: document.getElementById("contrast-toggle"),
    teamsSlider: document.getElementById("teams-slider"),
    teamsValue: document.getElementById("teams-value"),
    edgeToggle: document.getElementById("edge-toggle"),
    langSelect: document.getElementById("lang-select"),
    runSimBtn: document.getElementById("run-sim-btn"),
    liveStatus: document.getElementById("live-status"),
    telemetryLine: document.getElementById("telemetry-line"),
    priorityList: document.getElementById("priority-list"),
    whyPanel: document.getElementById("why-panel"),
    dispatchList: document.getElementById("dispatch-list"),
    alertsList: document.getElementById("alerts-list"),
    frameBox: document.getElementById("annotated-frame-box"),
    auditList: document.getElementById("audit-list"),
    accSummary: document.getElementById("accuracy-summary"),
    accChart: document.getElementById("accuracy-chart"),
    detTbody: document.getElementById("detections-tbody"),
  };

  function announce(msg) {
    if (els.liveStatus) els.liveStatus.textContent = msg;
  }

  function initMap() {
    if (!window.L || state.map) return;
    state.map = window.L.map("leaflet-map").setView([13.0085, 80.2285], 15);
    window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(state.map);
    state.layerGroup = window.L.layerGroup().addTo(state.map);
  }

  function renderMap() {
    if (!state.map || !state.layerGroup || !state.plan || !state.detections) return;
    state.layerGroup.clearLayers();
    const features = state.detections.geojson.features || [];

    features.forEach((feat) => {
      const [lon, lat] = feat.geometry.coordinates;
      const p = feat.properties;
      const color = p.class === "flooded_area" ? "#0284c7" : p.class === "person" ? "#dc2626" : "#d97706";
      window.L.circle([lat, lon], {
        radius: p.confidence_radius_95_m || 8,
        color,
        fillOpacity: 0.14,
        weight: 1.5,
      })
        .bindPopup(`${p.class} (${p.detection_id}) · Conf ${p.confidence} · ±${p.confidence_radius_95_m}m`)
        .addTo(state.layerGroup);
    });

    (state.plan.assignments || []).forEach((a) => {
      if (a.baseline_coordinates && a.baseline_coordinates.length > 1) {
        window.L.polyline(a.baseline_coordinates, {
          color: "#64748b",
          weight: 2,
          dashArray: "6,6",
        }).addTo(state.layerGroup);
      }
      if (a.route_coordinates && a.route_coordinates.length > 1) {
        window.L.polyline(a.route_coordinates, {
          color: a.rerouted_around_blocks ? "#d97706" : "#16a34a",
          weight: 4,
        })
          .bindPopup(`${a.resource_name} -> ${a.target_zone_name} (ETA ${a.eta_minutes}m)`)
          .addTo(state.layerGroup);
      }
    });
  }

  function renderPriorities() {
    if (!state.plan) return;
    els.priorityList.innerHTML = "";
    const list = state.plan.priorities || [];
    if (!state.selectedZoneId && list.length > 0) {
      state.selectedZoneId = list[0].zone_id;
    }

    list.forEach((zp) => {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "priority-item";
      btn.setAttribute("role", "option");
      btn.setAttribute("aria-selected", String(zp.zone_id === state.selectedZoneId));
      btn.textContent = `#${zp.rank} ${zp.priority_icon} ${zp.priority_level} · ${zp.zone_name}`;
      const scoreSpan = document.createElement("strong");
      scoreSpan.textContent = `${zp.priority_score.toFixed(1)}/100`;
      btn.appendChild(scoreSpan);
      btn.addEventListener("click", () => {
        state.selectedZoneId = zp.zone_id;
        renderPriorities();
        announce(`Selected ${zp.zone_name}, priority ${zp.priority_level}`);
      });
      li.appendChild(btn);
      els.priorityList.appendChild(li);
    });

    const active = list.find((z) => z.zone_id === state.selectedZoneId) || list[0];
    if (active) {
      const b = active.breakdown;
      els.whyPanel.innerHTML = `
        <strong>Why ${active.zone_name}?</strong>
        <p>${active.explanation}</p>
        <p class="meta-line">
          Severity ${b.damage_severity_term} &times; Risk ${b.people_at_risk_term} &times;
          Vulnerability ${b.vulnerability_term} &times; Inaccessibility ${b.inaccessibility_term} =
          ${b.multiplicative_core_points} pts + Time ${b.time_factor_points} + Uncertainty ${b.uncertainty_caution_points}
        </p>
      `;
    }
  }

  async function sendCommanderAction(assignmentId, action) {
    const res = await fetch("/api/plan/decision", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ assignment_id: assignmentId, action, note: `Commander ${action.toLowerCase()} via console` }),
    });
    state.plan = await res.json();
    renderAll();
    announce(`Assignment ${assignmentId} marked ${action}`);
  }

  function renderDispatches() {
    els.dispatchList.innerHTML = "";
    (state.plan.assignments || []).forEach((a) => {
      const card = document.createElement("div");
      card.className = "dispatch-card";
      card.innerHTML = `
        <div><strong>${a.assignment_id}</strong> · ${a.resource_name} &rarr; ${a.target_zone_name}</div>
        <div class="meta-line">Status: ${a.status} · ETA ${a.eta_minutes} min · ${a.distance_m} m ${a.rerouted_around_blocks ? "(Rerouted around blocks)" : ""}</div>
        <div>${a.rationale}</div>
      `;
      const row = document.createElement("div");
      row.className = "btn-row";
      ["APPROVE", "REJECT"].forEach((act) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn-secondary";
        btn.textContent = act === "APPROVE" ? "Approve" : "Reject";
        btn.addEventListener("click", () => sendCommanderAction(a.assignment_id, act));
        row.appendChild(btn);
      });
      card.appendChild(row);
      els.dispatchList.appendChild(card);
    });
  }

  function renderAlertsAndFrames() {
    const lang = els.langSelect.value || "en";
    els.alertsList.innerHTML = "";
    const list = (state.plan.alerts && state.plan.alerts[lang]) || [];
    list.forEach((m) => {
      const card = document.createElement("div");
      card.className = "alert-card";
      card.textContent = `[${m.zone_id} · ${m.char_count}/160 chars] ${m.text}`;
      els.alertsList.appendChild(card);
    });

    const frames = (state.detections && state.detections.annotated_frames) || [];
    if (frames.length > 0) {
      els.frameBox.innerHTML = frames[0].svg;
    }
  }

  function renderAuditAndAccuracy() {
    els.auditList.innerHTML = "";
    (state.plan.audit_trail || []).forEach((e) => {
      const li = document.createElement("li");
      li.className = "audit-step";
      li.innerHTML = `<strong>${e.step_index}. ${e.agent_name}</strong> (${e.duration_ms} ms · ${e.mode})<br/><span>${e.reasoning}</span>`;
      els.auditList.appendChild(li);
    });

    if (state.accuracy) {
      const s = state.accuracy.summary;
      els.accSummary.textContent = `Mean error ${s.mean_error_m} m vs ${s.target_error_m} m target (${s.meets_target ? "PASS" : "FAIL"}) · RMSE ${s.rmse_m} m · 95% containment ${s.containment_95_pct}%`;
      els.accChart.innerHTML = "";
      (state.accuracy.points || []).forEach((pt) => {
        const row = document.createElement("div");
        row.className = "bar-row";
        const pct = Math.min(100, (pt.error_m / s.target_error_m) * 100);
        row.innerHTML = `
          <span>${pt.gcp_id}</span>
          <div class="bar-track" aria-hidden="true"><div class="bar-fill" style="width:${pct}%"></div></div>
          <span>${pt.error_m.toFixed(2)} m</span>
        `;
        els.accChart.appendChild(row);
      });
    }
  }

  function renderTable() {
    els.detTbody.innerHTML = "";
    const features = (state.detections && state.detections.geojson.features) || [];
    features.forEach((f) => {
      const p = f.properties;
      const [lon, lat] = f.geometry.coordinates;
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${p.detection_id}</td>
        <td>${p.class}</td>
        <td>${p.confidence}</td>
        <td>${lat.toFixed(6)}</td>
        <td>${lon.toFixed(6)}</td>
        <td>${p.confidence_radius_95_m}</td>
        <td>${p.source_type}</td>
      `;
      els.detTbody.appendChild(tr);
    });
  }

  function renderAll() {
    if (state.plan && state.plan.telemetry) {
      const t = state.plan.telemetry;
      els.telemetryLine.textContent = `${t.model_name} · Stride ${t.frame_stride} · ${t.fps} FPS · ${t.peak_memory_mb} MB`;
    }
    renderMap();
    renderPriorities();
    renderDispatches();
    renderAlertsAndFrames();
    renderAuditAndAccuracy();
    renderTable();
  }

  async function refreshSimulation() {
    const edgeMode = els.edgeToggle.checked;
    const teams = Number(els.teamsSlider.value);
    const [planRes, detRes, accRes] = await Promise.all([
      fetch("/api/plan/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ edge_mode: edgeMode, available_teams: teams }),
      }),
      fetch(`/api/detections/run?edge_mode=${edgeMode}`),
      fetch("/api/georef/accuracy"),
    ]);
    state.plan = await planRes.json();
    state.detections = await detRes.json();
    state.accuracy = await accRes.json();
    renderAll();
    announce("Simulation updated.");
  }

  els.contrastBtn.addEventListener("click", () => {
    const active = document.documentElement.classList.toggle("high-contrast");
    els.contrastBtn.setAttribute("aria-pressed", String(active));
  });
  els.teamsSlider.addEventListener("input", () => {
    els.teamsValue.textContent = els.teamsSlider.value;
  });
  els.langSelect.addEventListener("change", renderAlertsAndFrames);
  els.runSimBtn.addEventListener("click", refreshSimulation);

  initMap();
  refreshSimulation();
})();
