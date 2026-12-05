(() => {
  const STORAGE_KEYS = {
    store: "esselunga_opt_store",
    rawList: "esselunga_opt_raw_list",
    checked: "esselunga_opt_checked"
  };

  const EXAMPLE_LIST = [
    "2x Latte scremato B",
    "Banane 1kg L",
    "Miele L (2)",
    "biscotti TL x2",
    "grana LB 2x",
    "Petto di pollo T",
    "Fette wasa",
    "Piselli surgelati TB"
  ].join("\n");

  const storeSelect = document.getElementById("storeSelect");
  const rawListEl = document.getElementById("rawList");
  const fileInput = document.getElementById("fileInput");
  const exampleBtn = document.getElementById("exampleBtn");
  const optimizeBtn = document.getElementById("optimizeBtn");
  const btnText = optimizeBtn.querySelector(".btn-text");
  const spinner = optimizeBtn.querySelector(".spinner");
  const errorBanner = document.getElementById("errorBanner");

  const inputSection = document.getElementById("inputSection");
  const resultsSection = document.getElementById("resultsSection");
  const routeContainer = document.getElementById("routeContainer");
  const progressCount = document.getElementById("progressCount");
  const progressFill = document.getElementById("progressFill");
  const storeBadge = document.getElementById("storeBadge");
  const clearCheckedBtn = document.getElementById("clearCheckedBtn");
  const toggleInputBtn = document.getElementById("toggleInputBtn");

  const overrideModal = document.getElementById("overrideModal");
  const closeModalBtn = document.getElementById("closeModalBtn");
  const cancelModalBtn = document.getElementById("cancelModalBtn");
  const overrideForm = document.getElementById("overrideForm");
  const modalProductName = document.getElementById("modalProductName");
  const overrideQuery = document.getElementById("overrideQuery");
  const overrideDepartment = document.getElementById("overrideDepartment");
  const overrideAisle = document.getElementById("overrideAisle");

  let lastResult = null;
  let checkedMap = loadCheckedMap();

  function loadCheckedMap() {
    try {
      return JSON.parse(localStorage.getItem(STORAGE_KEYS.checked) || "{}");
    } catch {
      return {};
    }
  }

  function saveCheckedMap() {
    localStorage.setItem(STORAGE_KEYS.checked, JSON.stringify(checkedMap));
  }

  function getItemKey(storeId, item, idx) {
    return `${storeId}::${item.raw_line}::${idx}`;
  }

  function setError(msg) {
    if (!msg) {
      errorBanner.textContent = "";
      errorBanner.classList.add("hidden");
    } else {
      errorBanner.textContent = msg;
      errorBanner.classList.remove("hidden");
    }
  }

  function setLoading(loading) {
    optimizeBtn.disabled = loading;
    spinner.classList.toggle("hidden", !loading);
    btnText.textContent = loading ? "Ottimizzazione in corso..." : "Ottimizza Percorso";
  }

  async function loadStores() {
    try {
      const res = await fetch("/api/stores");
      if (!res.ok) return;
      const data = await res.json();
      const stores = data.stores || [];
      if (stores.length > 0) {
        storeSelect.innerHTML = "";
        stores.forEach((s) => {
          const opt = document.createElement("option");
          opt.value = s.store_id || s.id;
          opt.textContent = s.name || s.store_id || s.id;
          storeSelect.appendChild(opt);
        });
      }
      const savedStore = localStorage.getItem(STORAGE_KEYS.store);
      if (savedStore && [...storeSelect.options].some((o) => o.value === savedStore)) {
        storeSelect.value = savedStore;
      }
    } catch {
      // Fallback to static options in HTML
    }
  }

  function updateProgress() {
    if (!lastResult) return;
    const allItems = [];
    (lastResult.sections || []).forEach((sec) => {
      (sec.items || []).forEach((item, idx) => {
        allItems.push(getItemKey(lastResult.store_id, item, item._globalIdx ?? idx));
      });
    });
    const total = allItems.length;
    const done = allItems.filter((k) => checkedMap[k]).length;
    progressCount.textContent = `${done} / ${total}`;
    const pct = total > 0 ? Math.round((done / total) * 100) : 0;
    progressFill.style.width = `${pct}%`;
  }

  function getOwnerClass(tag) {
    if (!tag) return "owner-default";
    const known = ["L", "T", "B", "LT", "TL", "LB", "BL", "TB", "BT"];
    return known.includes(tag) ? `owner-${tag}` : "owner-default";
  }

  function renderRoute(data) {
    lastResult = data;
    routeContainer.innerHTML = "";
    const sections = data.sections || [];

    const selectedOpt = storeSelect.options[storeSelect.selectedIndex];
    storeBadge.textContent = selectedOpt ? selectedOpt.textContent : data.store_id;

    let globalIdx = 0;

    if (sections.length === 0) {
      routeContainer.innerHTML = `<div class="card"><p>Nessun prodotto trovato nella lista.</p></div>`;
      resultsSection.classList.remove("hidden");
      updateProgress();
      return;
    }

    sections.forEach((section) => {
      const card = document.createElement("article");
      card.className = "aisle-card";

      const header = document.createElement("div");
      header.className = "aisle-header";

      const titleGroup = document.createElement("div");
      titleGroup.className = "aisle-title-group";

      const title = document.createElement("h3");
      title.className = "aisle-title";
      title.textContent = section.label || section.aisle || section.department || "Reparto";
      titleGroup.appendChild(title);

      if (section.department && section.aisle && section.label !== section.department) {
        const sub = document.createElement("span");
        sub.className = "aisle-subtitle";
        sub.textContent = section.department;
        titleGroup.appendChild(sub);
      }

      header.appendChild(titleGroup);

      if (section.direction) {
        const dirBadge = document.createElement("span");
        const isReverse = section.direction.toLowerCase().includes("fondo -> ingresso");
        dirBadge.className = `direction-badge ${isReverse ? "reverse" : ""}`;
        dirBadge.textContent = isReverse ? `↑ ${section.direction}` : `↓ ${section.direction}`;
        header.appendChild(dirBadge);
      }

      card.appendChild(header);

      const ul = document.createElement("ul");
      ul.className = "items-list";

      let sectionCheckedCount = 0;
      const secItems = section.items || [];

      secItems.forEach((item) => {
        item._globalIdx = globalIdx++;
        const key = getItemKey(data.store_id, item, item._globalIdx);
        const isChecked = Boolean(checkedMap[key]);
        if (isChecked) sectionCheckedCount++;

        const li = document.createElement("li");
        li.className = `item-row ${isChecked ? "checked" : ""}`;

        const label = document.createElement("label");
        label.className = "item-checkbox-wrap";

        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.className = "item-checkbox";
        cb.checked = isChecked;
        cb.addEventListener("change", () => {
          if (cb.checked) {
            checkedMap[key] = true;
          } else {
            delete checkedMap[key];
          }
          saveCheckedMap();
          li.classList.toggle("checked", cb.checked);
          updateSectionState(card, ul);
          updateProgress();
        });

        const main = document.createElement("div");
        main.className = "item-main";

        const topLine = document.createElement("div");
        topLine.className = "item-top-line";

        const nameSpan = document.createElement("span");
        nameSpan.className = "item-name";
        nameSpan.textContent = item.clean_query || item.raw_line;
        topLine.appendChild(nameSpan);

        if (item.quantity) {
          const qtyPill = document.createElement("span");
          qtyPill.className = "qty-pill";
          qtyPill.textContent = item.quantity;
          topLine.appendChild(qtyPill);
        }

        if (item.owner_tag) {
          const ownerBadge = document.createElement("span");
          ownerBadge.className = `owner-badge ${getOwnerClass(item.owner_tag)}`;
          ownerBadge.textContent = item.owner_tag;
          topLine.appendChild(ownerBadge);
        }

        main.appendChild(topLine);

        const meta = document.createElement("div");
        meta.className = "item-meta";
        const srcTag = document.createElement("span");
        srcTag.className = `source-tag ${item.source === "manual" ? "manual" : ""}`;
        srcTag.textContent = item.source || "cache";
        meta.appendChild(srcTag);

        if (item.aisle) {
          const aisleSpan = document.createElement("span");
          aisleSpan.textContent = item.aisle;
          meta.appendChild(aisleSpan);
        }

        main.appendChild(meta);
        label.appendChild(cb);
        label.appendChild(main);
        li.appendChild(label);

        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "edit-btn";
        editBtn.title = "Correggi corsia";
        editBtn.setAttribute("aria-label", `Correggi corsia per ${item.clean_query}`);
        editBtn.textContent = "✏️";
        editBtn.addEventListener("click", () => openOverrideModal(item));
        li.appendChild(editBtn);

        ul.appendChild(li);
      });

      if (secItems.length > 0 && sectionCheckedCount === secItems.length) {
        card.classList.add("all-checked");
      }

      card.appendChild(ul);
      routeContainer.appendChild(card);
    });

    resultsSection.classList.remove("hidden");
    updateProgress();
  }

  function updateSectionState(card, ul) {
    const boxes = [...ul.querySelectorAll(".item-checkbox")];
    const allDone = boxes.length > 0 && boxes.every((b) => b.checked);
    card.classList.toggle("all-checked", allDone);
  }

  async function optimizeList() {
    const rawList = rawListEl.value.trim();
    if (!rawList) {
      setError("Inserisci almeno un prodotto prima di ottimizzare.");
      return;
    }

    setError("");
    setLoading(true);
    localStorage.setItem(STORAGE_KEYS.rawList, rawListEl.value);
    localStorage.setItem(STORAGE_KEYS.store, storeSelect.value);

    try {
      const res = await fetch("/api/optimize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          store_id: storeSelect.value,
          raw_list: rawList
        })
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Errore server (${res.status})`);
      }

      const data = await res.json();
      renderRoute(data);
    } catch (err) {
      setError(err.message || "Impossibile ottimizzare la lista.");
    } finally {
      setLoading(false);
    }
  }

  function openOverrideModal(item) {
    modalProductName.textContent = item.clean_query || item.raw_line;
    overrideQuery.value = item.clean_query || item.raw_line;
    overrideDepartment.value = item.department || "Corsie";
    overrideAisle.value = item.aisle || "";
    overrideModal.classList.remove("hidden");
  }

  function closeOverrideModal() {
    overrideModal.classList.add("hidden");
  }

  overrideForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const cleanQuery = overrideQuery.value.trim();
    const department = overrideDepartment.value.trim();
    const aisle = overrideAisle.value.trim() || null;

    try {
      const res = await fetch("/api/cache/override", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          store_id: storeSelect.value,
          clean_query: cleanQuery,
          department,
          aisle
        })
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Errore durante il salvataggio.");
      }

      closeOverrideModal();
      await optimizeList();
    } catch (err) {
      setError(err.message);
      closeOverrideModal();
    }
  });

  // Event Listeners
  optimizeBtn.addEventListener("click", optimizeList);

  exampleBtn.addEventListener("click", () => {
    rawListEl.value = EXAMPLE_LIST;
    localStorage.setItem(STORAGE_KEYS.rawList, EXAMPLE_LIST);
  });

  fileInput.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      rawListEl.value = String(reader.result || "");
      localStorage.setItem(STORAGE_KEYS.rawList, rawListEl.value);
    };
    reader.readAsText(file, "UTF-8");
    fileInput.value = "";
  });

  storeSelect.addEventListener("change", () => {
    localStorage.setItem(STORAGE_KEYS.store, storeSelect.value);
  });

  rawListEl.addEventListener("input", () => {
    localStorage.setItem(STORAGE_KEYS.rawList, rawListEl.value);
  });

  clearCheckedBtn.addEventListener("click", () => {
    checkedMap = {};
    saveCheckedMap();
    if (lastResult) renderRoute(lastResult);
  });

  toggleInputBtn.addEventListener("click", () => {
    inputSection.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  closeModalBtn.addEventListener("click", closeOverrideModal);
  cancelModalBtn.addEventListener("click", closeOverrideModal);
  overrideModal.addEventListener("click", (e) => {
    if (e.target === overrideModal) closeOverrideModal();
  });

  // Init
  const savedList = localStorage.getItem(STORAGE_KEYS.rawList);
  if (savedList) rawListEl.value = savedList;
  loadStores();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/static/sw.js").catch(() => {});
  }
})();
