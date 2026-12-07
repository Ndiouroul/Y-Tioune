/* Y-Shops — scripts d'interface (sans dépendance) */
(function () {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const csrf = () => (document.querySelector('meta[name="csrf-token"]') || {}).content || "";

  async function post(url, data, asJson = true) {
    const opts = { method: "POST", headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" } };
    if (data instanceof FormData) { opts.body = data; }
    else if (asJson) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(data || {}); }
    const res = await fetch(url, opts);
    const body = await res.json().catch(() => ({}));
    if (!res.ok || body.ok === false) throw new Error((body.error && body.error.message) || "Erreur réseau");
    return body.data !== undefined ? body.data : body;
  }
  window.YShops = { post };

  // Messages flash : fermeture manuelle + automatique
  $$(".alert[data-autoclose]").forEach((el) => setTimeout(() => el.remove(), 6000));
  document.addEventListener("click", (e) => {
    const close = e.target.closest(".alert .close");
    if (close) close.closest(".alert").remove();
  });

  // Menus mobiles
  // Menu unique (mobile) : bouton à droite de la barre, ouvre toutes les options.
  const navToggle = $("#nav-toggle");
  const mobileMenu = $("#mobile-menu");
  const setMenu = (open) => {
    $(".topbar").classList.toggle("open", open);
    document.body.classList.toggle("menu-open", open);
    if (mobileMenu) mobileMenu.hidden = !open;
    navToggle.setAttribute("aria-expanded", String(open));
    navToggle.setAttribute("aria-label", open ? "Fermer le menu" : "Ouvrir le menu");
    const icon = navToggle.querySelector("i");
    if (icon) icon.className = open ? "fa-solid fa-xmark" : "fa-solid fa-bars";
  };
  if (navToggle) {
    navToggle.addEventListener("click", () => setMenu(!$(".topbar").classList.contains("open")));
    if (mobileMenu) mobileMenu.addEventListener("click", (e) => { if (e.target.closest("a")) setMenu(false); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") setMenu(false); });
    window.addEventListener("resize", () => { if (window.innerWidth > 960) setMenu(false); });
  }

  // Confirmation des actions sensibles
  document.addEventListener("submit", (e) => {
    const msg = e.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) e.preventDefault();
    const btn = e.submitter;
    if (!e.defaultPrevented && btn && !btn.hasAttribute("data-keep")) {
      setTimeout(() => { btn.disabled = true; }, 0);
    }
  });

  // Clés d'idempotence : un formulaire soumis deux fois ne crée qu'une opération
  $$("input[data-idempotency]").forEach((input) => {
    input.value = (crypto.randomUUID && crypto.randomUUID()) || String(Date.now()) + Math.random();
  });

  // ------------------------------------------------------------------ vitrine : likes, abonnement, note
  $$("[data-reaction]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const data = await post(`/api/v1/shops/${btn.dataset.shop}/reaction`, { kind: btn.dataset.reaction });
        btn.classList.toggle("on", data.active);
        const likes = $("#likes-count"), fol = $("#followers-count");
        if (likes) likes.textContent = data.likes;
        if (fol) fol.textContent = data.followers;
        const label = btn.querySelector("[data-label]");
        if (label && btn.dataset.reaction === "follow") label.textContent = data.active ? "Abonné" : "S'abonner";
      } catch (err) { alert(err.message); }
    });
  });
  const stars = $(".sf-stars");
  if (stars) {
    const paint = (n) => $$("button", stars).forEach((b, i) => b.classList.toggle("on", i < n));
    $$("button", stars).forEach((b, i) => {
      b.addEventListener("mouseenter", () => paint(i + 1));
      b.addEventListener("click", async () => {
        try {
          const data = await post(`/api/v1/shops/${stars.dataset.shop}/rating`, { score: i + 1 });
          stars.dataset.score = data.score;
          $("#rating-avg").textContent = data.avg;
          $("#rating-count").textContent = data.count;
        } catch (err) { alert(err.message); }
      });
    });
    stars.addEventListener("mouseleave", () => paint(parseInt(stars.dataset.score || "0", 10)));
  }

  // Galerie produit
  $$(".sf-thumbs button").forEach((b) => b.addEventListener("click", () => {
    $(".sf-gallery .main-img img").src = b.dataset.src;
    $$(".sf-thumbs button").forEach((x) => x.classList.toggle("on", x === b));
  }));

  // Livraison : adresse obligatoire uniquement si livraison
  $$("[name=delivery_mode]").forEach((r) => r.addEventListener("change", () => {
    const box = $("#address-box");
    if (box) box.classList.toggle("hidden", r.value !== "delivery" || !r.checked);
  }));

  // ------------------------------------------------------------------ éditeur d'apparence
  const editor = $("#theme-form");
  if (editor) {
    const frame = $("#theme-preview");
    const primary = $("#primary"), accent = $("#accent");
    const sync = (picker, text) => {
      picker.addEventListener("input", () => { text.value = picker.value; schedule(); });
      text.addEventListener("input", () => { if (/^#[0-9a-f]{6}$/i.test(text.value)) { picker.value = text.value; schedule(); } });
    };
    sync(primary, $("#primary-text"));
    sync(accent, $("#accent-text"));
    let timer;
    const schedule = () => { clearTimeout(timer); timer = setTimeout(refresh, 120); };
    async function refresh() {
      const fd = new FormData(editor);
      try {
        const data = await post(editor.dataset.preview, fd);
        frame.setAttribute("style", data.css);
        const warn = $("#theme-error"); if (warn) warn.textContent = "";
      } catch (err) { const warn = $("#theme-error"); if (warn) warn.textContent = err.message; }
    }
    $$("input[type=radio]", editor).forEach((r) => r.addEventListener("change", schedule));
    $$(".preset").forEach((p) => p.addEventListener("click", () => {
      primary.value = $("#primary-text").value = p.dataset.primary;
      accent.value = $("#accent-text").value = p.dataset.accent;
      $$(".preset").forEach((x) => x.classList.toggle("active", x === p));
      schedule();
    }));
  }

  // ------------------------------------------------------------------ génération IA de description
  const aiBtn = $("#ai-generate");
  if (aiBtn) {
    aiBtn.addEventListener("click", async () => {
      const form = aiBtn.closest("form");
      const fd = new FormData();
      fd.append("name", form.querySelector("[name=name]").value);
      fd.append("brand", form.querySelector("[name=brand]").value);
      const cat = form.querySelector("[name=category_id]");
      fd.append("category", cat && cat.selectedIndex > 0 ? cat.options[cat.selectedIndex].text : "");
      fd.append("keywords", $("#ai-keywords").value);
      fd.append("request_id", (crypto.randomUUID && crypto.randomUUID()) || String(Date.now()));
      aiBtn.disabled = true;
      try {
        const data = await post(aiBtn.dataset.url, fd);
        form.querySelector("[name=description]").value = data.text;
        $("#ai-cost").textContent = `${data.words} mots générés — ${data.cost.replace(".", ",")} FCFA ajoutés à votre relevé IA.`;
      } catch (err) { $("#ai-cost").textContent = err.message; }
      aiBtn.disabled = false;
    });
  }

  // ------------------------------------------------------------------ caisse
  const pos = $("#pos");
  if (pos) {
    const cart = new Map();
    const fmt = (n) => new Intl.NumberFormat("fr-FR").format(Math.round(n)) + " FCFA";
    const render = () => {
      const list = $("#cart-lines");
      list.innerHTML = "";
      let total = 0;
      cart.forEach((line, id) => {
        total += line.price * line.qty;
        const row = document.createElement("div");
        row.className = "cart-line";
        row.innerHTML = `<div><strong></strong><div class="muted small"></div></div>
          <input type="number" min="1" aria-label="Quantité">
          <button type="button" class="icon-btn" aria-label="Retirer"><i class="fa-solid fa-xmark"></i></button>`;
        row.querySelector("strong").textContent = line.name;
        row.querySelector("input").value = String(line.qty);
        row.querySelector(".muted").textContent = fmt(line.price) + " × " + line.qty;
        row.querySelector("input").addEventListener("change", (e) => {
          const q = Math.max(1, parseInt(e.target.value || "1", 10));
          line.qty = line.stock !== null ? Math.min(q, line.stock) : q; render();
        });
        row.querySelector("button").addEventListener("click", () => { cart.delete(id); render(); });
        list.appendChild(row);
      });
      const discount = parseFloat($("#discount").value || "0") || 0;
      $("#cart-total").textContent = fmt(Math.max(0, total - discount));
      $("#cart-empty").classList.toggle("hidden", cart.size > 0);
      $("#pos-submit").disabled = cart.size === 0;
      $("#items-json").value = JSON.stringify(Array.from(cart.entries()).map(([id, l]) => ({ product_id: id, quantity: l.qty })));
    };
    $$(".pos-item", pos).forEach((b) => b.addEventListener("click", () => {
      const id = b.dataset.id;
      const stock = b.dataset.stock === "" ? null : parseInt(b.dataset.stock, 10);
      const line = cart.get(id) || { name: b.dataset.name, price: parseFloat(b.dataset.price), qty: 0, stock };
      if (stock !== null && line.qty >= stock) return;
      line.qty += 1; cart.set(id, line); render();
    }));
    $("#discount").addEventListener("input", render);
    const filter = $("#pos-filter");
    if (filter) filter.addEventListener("input", () => {
      const q = filter.value.toLowerCase();
      $$(".pos-item", pos).forEach((b) => b.classList.toggle("hidden", !b.dataset.name.toLowerCase().includes(q)));
    });
    $("#payment_method").addEventListener("change", (e) => $("#paid-box").classList.toggle("hidden", e.target.value === "credit"));
    render();
  }

  // Lignes d'achat dynamiques
  const addLine = $("#add-purchase-line");
  if (addLine) addLine.addEventListener("click", () => {
    const tpl = $("#purchase-line-tpl");
    $("#purchase-lines").appendChild(tpl.content.cloneNode(true));
  });

  // Remplacent les gestionnaires inline (interdits par la politique CSP)
  $$("[data-autosubmit]").forEach((el) => el.addEventListener("change", () => el.form && el.form.submit()));
  $$("[data-print]").forEach((el) => el.addEventListener("click", () => window.print()));
})();

/* Y-Thioune — animations de la page d'accueil (aucune dépendance, respecte « mouvements réduits ») */
(function () {
  "use strict";
  if (!document.body.classList.contains("landing")) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  // Compteurs : de 0 à la valeur réelle quand ils deviennent visibles
  function countUp(el) {
    const target = parseInt(el.dataset.count, 10);
    if (!Number.isFinite(target) || target <= 0) return;
    const duration = 1400, start = performance.now();
    el.textContent = "0";
    const tick = (now) => {
      const t = Math.min(1, (now - start) / duration);
      el.textContent = Math.round(target * (1 - Math.pow(1 - t, 3))).toLocaleString("fr-FR");
      if (t < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  if (reduce || !("IntersectionObserver" in window)) return;

  // Apparition au défilement
  document.documentElement.classList.add("js-reveal");
  const revealIO = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (!e.isIntersecting) return;
      const el = e.target;
      el.classList.add("is-visible");
      revealIO.unobserve(el);
      // Une fois apparu, l'élément retrouve ses transitions de survol (sans délai)
      const d = parseInt(getComputedStyle(el).getPropertyValue("--d"), 10) || 0;
      setTimeout(() => { el.removeAttribute("data-reveal"); el.classList.remove("is-visible"); }, 800 + d * 90);
    });
  }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
  $$("[data-reveal]").forEach((el) => revealIO.observe(el));

  const countIO = new IntersectionObserver((entries) => {
    entries.forEach((e) => { if (e.isIntersecting) { countUp(e.target); countIO.unobserve(e.target); } });
  }, { threshold: 0.6 });
  $$("[data-count]").forEach((el) => countIO.observe(el));

  // Mots qui défilent dans le titre
  $$("[data-rotator]").forEach((rot) => {
    const words = Array.from(rot.querySelectorAll(".lp-word"));
    if (words.length < 2) return;
    let i = 0;
    setInterval(() => {
      const cur = words[i], next = words[(i + 1) % words.length];
      cur.classList.remove("is-on"); cur.classList.add("is-out");
      next.classList.remove("is-out"); next.classList.add("is-on");
      setTimeout(() => cur.classList.remove("is-out"), 650);
      i = (i + 1) % words.length;
    }, 2800);
  });

  // Légère inclinaison 3D de la maquette qui suit la souris
  const vis = document.querySelector("[data-parallax]");
  const mock = vis && vis.querySelector(".lp-mock");
  if (mock && window.matchMedia("(pointer: fine)").matches) {
    let raf = 0;
    vis.addEventListener("pointermove", (e) => {
      const r = vis.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        mock.style.setProperty("--ry", (x * 14).toFixed(2) + "deg");
        mock.style.setProperty("--rx", (-y * 10).toFixed(2) + "deg");
      });
    });
    vis.addEventListener("pointerleave", () => { mock.style.removeProperty("--ry"); mock.style.removeProperty("--rx"); });
  }
})();

