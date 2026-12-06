/* Caffe Bella Vista — site client. JavaScript pur, aucune librairie (≈ 15 Ko). */
(function () {
  "use strict";
  var $ = function (s, el) { return (el || document).querySelector(s); };
  var S = { settings: {}, menu: [], categories: [], zones: [], cart: {}, form: load("bv_client") || {} };
  var medalVisible = true;
  var voiceData = null, recorder = null, recTimer = null, trackTimer = null;

  // ---------------------------------------------------------------- utilitaires
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function F(n) { return (n || 0).toLocaleString("fr-FR").replace(/ | /g, " ") + " F"; }
  function load(k) { try { return JSON.parse(localStorage.getItem(k)); } catch (e) { return null; } }
  function save(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function api(path, body) {
    return fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {})
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Erreur"); return j; }); });
  }
  function itemById(id) { return S.menu.find(function (m) { return m.id === id; }); }
  function phClass(id) { var h = 0; for (var i = 0; i < id.length; i++) h += id.charCodeAt(i); return "c" + (h % 5 + 1); }
  function visual(m) {
    return '<div class="ph ' + phClass(m.id) + '">' + (m.image ? '<img loading="lazy" src="' + esc(m.image) + '" alt="">' : '<span class="emo">' + esc(m.emoji || "🍽️") + "</span>") + "</div>";
  }
  function cartCount() { return Object.keys(S.cart).reduce(function (a, k) { return a + S.cart[k]; }, 0); }
  function cartSubtotal() { return Object.keys(S.cart).reduce(function (a, k) { var m = itemById(k); return a + (m ? m.price * S.cart[k] : 0); }, 0); }
  function waLink(text) { return "https://wa.me/" + String(S.settings.whatsapp || "").replace(/\D/g, "") + "?text=" + encodeURIComponent(text); }

  // ---------------------------------------------------------------- rendu boutique
  function control(m, big) { return '<span class="ctl" data-ctl="' + m.id + '"' + (big ? ' data-big="1"' : "") + ">" + controlInner(m, big) + "</span>"; }
  function controlInner(m, big) {
    var q = S.cart[m.id] || 0;
    if (big) {
      if (!q) return '<button class="btn feature-cta" data-add="' + m.id + '">Ajouter au panier · ' + F(m.price) + "</button>";
      return '<div class="feature-row"><div class="stepper"><button data-sub="' + m.id + '" aria-label="Retirer">−</button><span>' + q +
        '</span><button data-add="' + m.id + '" aria-label="Ajouter">+</button></div><button class="btn feature-go" id="open-checkout2">Commander</button></div>';
    }
    if (!q) return '<button class="add" data-add="' + m.id + '" aria-label="Ajouter ' + esc(m.name) + '">+</button>';
    return '<div class="stepper"><button data-sub="' + m.id + '" aria-label="Retirer">−</button><span>' + q + '</span><button data-add="' + m.id + '" aria-label="Ajouter">+</button></div>';
  }
  function plate(m) {
    return '<div class="plate">' + (m.image ? '<img src="' + esc(m.image) + '" alt="' + esc(m.name) + '">' : '<span class="emo">' + esc(m.emoji || "🍽️") + "</span>") + "</div>";
  }

  // Accueil : le ciel et le message suivent l'heure de Dakar
  function renderWelcome() {
    var s = S.settings, h = new Date().getHours();
    // une photo d'accueil choisie par le gérant remplace la photo par défaut
    $("#vista").style.backgroundImage = s.heroImage ? "url('" + s.heroImage.replace(/'/g, "") + "')" : "";
    var greet = h < 11 && h >= 5 ? "Bonjour Dakar." : h < 15 && h >= 11 ? "C'est l'heure du déjeuner." : h < 18 && h >= 15 ? "Une petite faim ?" : "Bonsoir Dakar.";
    $("#greet").textContent = s.isOpen ? greet : "On se retrouve bientôt.";
    var eta = s.deliveryTime || "35 à 45 min";
    $("#lede").textContent = s.isOpen
      ? "Le menu du jour est prêt. On vous le livre en " + eta + "."
      : "Le restaurant est fermé pour le moment. " + (s.hours ? "Horaires : " + s.hours + "." : "");

    var today = S.menu.filter(function (m) { return m.today; });
    var star = today[0];
    $("#feature").innerHTML = star ? plate(star) +
      '<div class="feature-body"><p class="feature-tag">Le plat du jour</p><h2>' + esc(star.name) + "</h2><p>" + esc(star.desc) + "</p>" +
      (s.isOpen ? control(star, true) : '<p class="price">' + F(star.price) + "</p>") + "</div>" : "";
    $("#feature").classList.toggle("hidden", !star);

    var fees = S.zones.map(function (z) { return z.fee; }), minFee = fees.length ? Math.min.apply(null, fees) : 0;
    var P = [
      ["pay", "Wave, Orange Money ou espèces à la livraison"],
      ["user", "Aucun compte à créer : votre prénom et votre numéro suffisent"],
      ["moto", "Livraison dans " + S.zones.length + " quartiers de Dakar, à partir de " + F(minFee)]
    ];
    if (S.todayCount >= 3) P.unshift(["heart", S.todayCount + " commandes servies aujourd'hui"]);
    var ICON = {
      pay: '<path d="M3 7h18v10H3z M3 10h18 M7 14h3"/>',
      user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/>',
      moto: '<circle cx="6" cy="17" r="3"/><circle cx="18" cy="17" r="3"/><path d="M9 17h6l2-6h-4l-2-3H8 M17 11l1 6"/>',
      heart: '<path d="M12 20s-7-4.5-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.5-7 10-7 10z"/>'
    };
    $("#promises").innerHTML = P.map(function (x) {
      return '<li><svg viewBox="0 0 24 24" aria-hidden="true">' + ICON[x[0]] + "</svg><span>" + esc(x[1]) + "</span></li>";
    }).join("");

    var others = today.slice(1);
    $("#also-wrap").classList.toggle("hidden", !others.length);
    $("#today").innerHTML = others.map(function (m) {
      return '<article class="today-card">' + visual(m) + '<div class="body"><h3>' + esc(m.name) + "</h3><p>" + esc(m.desc) + "</p>" +
        '<div class="row"><span class="price">' + F(m.price) + "</span>" + control(m) + "</div></div></article>";
    }).join("");
  }

  function renderShop() {
    var s = S.settings;
    $("#r-name").textContent = s.name;
    $("#r-open").innerHTML = s.isOpen ? '<span class="dot"></span>Ouvert maintenant' : '<span class="dot off"></span>Fermé pour le moment';
    $("#r-call").href = "tel:" + String(s.phone || "").replace(/\s/g, "");
    $("#r-wa").href = waLink("Bonjour " + s.name + " 👋");
    $("#foot").innerHTML = esc(s.name) + "<br>" + esc(s.address || "") + "<br>" + esc(s.hours || "");
    renderWelcome();

    var cats = S.categories.filter(function (c) { return S.menu.some(function (m) { return m.category === c; }); });
    $("#cats").innerHTML = cats.map(function (c, i) { return '<button data-cat="' + esc(c) + '"' + (i ? "" : ' class="on"') + ">" + esc(c) + "</button>"; }).join("");
    $("#list").innerHTML = cats.map(function (c) {
      return '<section class="section" id="cat-' + esc(c) + '"><h2>' + esc(c) + "</h2>" + S.menu.filter(function (m) { return m.category === c; }).map(function (m) {
        return '<div class="item">' + visual(m) + '<div class="info"><h3>' + esc(m.name) + "</h3><p>" + esc(m.desc) + '</p><span class="price">' + F(m.price) + "</span></div>" + control(m) + "</div>";
      }).join("") + "</section>";
    }).join("");
    renderCartbar();
    renderBanners();
  }

  function renderCartbar() {
    var n = cartCount();
    $("#cartbar").classList.toggle("hidden", !n || !S.settings.isOpen);
    $("#cart-count").textContent = n;
    $("#cart-total").textContent = F(cartSubtotal());
  }

  function renderBanners() {
    var mine = (load("bv_orders") || []).filter(function (o) { return Date.now() - o.at < 6 * 3600e3; });
    var last = mine[mine.length - 1];
    $("#live-banner").innerHTML = last ? '<div class="banner live"><span style="font-size:26px">🛵</span><div class="txt"><b>Commande ' + esc(last.code) + "</b>Suivez-la en direct</div>" +
      '<a class="btn small" href="#suivi/' + last.id + "/" + last.t + '">Suivre</a></div>' : "";
    var prev = load("bv_last_cart");
    var valid = prev && Object.keys(prev).filter(function (k) { return itemById(k); });
    $("#again-banner").innerHTML = valid && valid.length && !cartCount() ? '<div class="banner"><span style="font-size:26px">⚡</span><div class="txt"><b>Comme la dernière fois ?</b>' +
      esc(valid.map(function (k) { return prev[k] + "× " + itemById(k).name; }).join(", ")) + '</div><button class="btn small" id="again">Reprendre</button></div>' : "";
  }

  function change(id, d) {
    var q = (S.cart[id] || 0) + d;
    if (q <= 0) delete S.cart[id]; else S.cart[id] = Math.min(50, q);
    if (navigator.vibrate) navigator.vibrate(12);
    var m = itemById(id);
    document.querySelectorAll('[data-ctl="' + id + '"]').forEach(function (el) { el.innerHTML = controlInner(m, el.dataset.big === "1"); });
    renderCartbar(); renderBanners();
    if (!$("#sheet").classList.contains("hidden")) { if (cartCount()) { readForm(); renderCheckout(); } else closeCheckout(); }
  }

  // ---------------------------------------------------------------- commande (une seule page)
  function renderCheckout(error) {
    var f = S.form, s = S.settings, z = S.zones.find(function (x) { return x.id === f.zoneId; });
    var fee = f.pickup ? 0 : (z ? z.fee : 0), sub = cartSubtotal();
    var pays = [["cash", "💵", "#1f8a4c", "Paiement à la livraison", "Espèces ou Wave au livreur"]];
    if (s.acceptPrepay) {
      pays.unshift(["om", "OM", "var(--om)", "Orange Money", "Payer maintenant"]);
      pays.unshift(["wave", "W", "var(--wave)", "Wave", "Payer maintenant, sans frais"]);
    }
    if (!pays.some(function (p) { return p[0] === f.payment; })) f.payment = "cash";

    $("#panel").innerHTML = '<div class="grab"></div><h2>Ma commande <button class="close" data-close aria-label="Fermer">×</button></h2>' +
      (error ? '<div class="err">' + esc(error) + "</div>" : "") +
      // panier
      '<div class="step">' + Object.keys(S.cart).map(function (k) {
        var m = itemById(k);
        return '<div class="cartline"><span class="nm">' + esc(m.name) + '<br><small class="muted">' + F(m.price) + "</small></span>" + control(m) + "</div>";
      }).join("") + "</div>" +
      // 1. livraison
      '<div class="step"><div class="lbl"><span class="n">1</span>Où vous livrer ?</div>' +
      '<div class="seg"><button data-mode="0" class="' + (f.pickup ? "" : "on") + '">🛵 Livraison</button><button data-mode="1" class="' + (f.pickup ? "on" : "") + '">🥡 À emporter</button></div>' +
      (f.pickup ? '<p class="muted" style="margin:0">Récupérez votre commande au restaurant : ' + esc(s.address) + "</p>" :
        '<div class="zones">' + S.zones.map(function (x) {
          return '<button data-zone="' + x.id + '" class="' + (x.id === f.zoneId ? "on" : "") + '">' + esc(x.name).split(" / ").map(function (p) { return '<span class="nw">' + p + "</span>"; }).join(" / ") + "<small>Livraison " + F(x.fee) + "</small></button>";
        }).join("") + "</div>" +
        '<div style="margin-top:12px"><input class="field" id="f-landmark" placeholder="Repère : ex. derrière la pharmacie, portail vert" value="' + esc(f.landmark || "") + '">' +
        '<div class="helpers">' +
        '<button class="helper ' + (f.gps ? "on" : "") + '" id="gps"><span class="ic">📍</span><span>' + (f.gps ? "Position envoyée ✓" : "Ma position") + "<small>" + (f.gps ? "Précision ±" + f.gps.acc + " m" : "Le livreur vous trouve direct") + "</small></span></button>" +
        '<button class="helper ' + (voiceData ? "on" : "") + '" id="voice"><span class="ic">🎤</span><span>' + (voiceData ? "Vocal enregistré ✓" : "Expliquer en vocal") + "<small>" + (voiceData ? "Appuyez pour refaire" : "Comme sur WhatsApp") + "</small></span></button>" +
        "</div>" + (voiceData ? '<audio controls src="' + voiceData + '" style="width:100%;margin-top:8px;height:36px"></audio>' : "") + "</div>") +
      "</div>" +
      // 2. contact
      '<div class="step"><div class="lbl"><span class="n">2</span>Vos coordonnées</div>' +
      '<input class="field" id="f-name" autocomplete="name" placeholder="Votre prénom" value="' + esc(f.name || "") + '">' +
      '<input class="field" id="f-phone" type="tel" inputmode="tel" autocomplete="tel" placeholder="Téléphone : 77 123 45 67" value="' + esc(f.phone || "") + '">' +
      '<input class="field" id="f-note" placeholder="Une précision ? (sans piment, sonner 2 fois…)" value="' + esc(f.note || "") + '" style="margin:0">' +
      "</div>" +
      // 3. paiement
      '<div class="step"><div class="lbl"><span class="n">3</span>Paiement</div><div class="pay">' + pays.map(function (p) {
        return '<button data-pay="' + p[0] + '" class="' + (f.payment === p[0] ? "on" : "") + '"><span class="logo-pay" style="background:' + p[2] + '">' + p[1] + "</span><span>" + p[3] + "<small>" + p[4] + "</small></span></button>";
      }).join("") + "</div></div>" +
      // total
      '<div class="step lines"><div><span>Plats</span><span class="price">' + F(sub) + "</span></div>" +
      (f.pickup ? "" : "<div><span>Livraison" + (z ? " · " + esc(z.name) : "") + '</span><span class="price">' + (z ? F(fee) : "—") + "</span></div>") +
      '<div class="tot"><span>Total</span><span class="price">' + F(sub + fee) + "</span></div></div>" +
      '<button class="btn block" id="submit" style="font-size:18px;min-height:56px">Valider · ' + F(sub + fee) + "</button>" +
      '<p class="muted" style="text-align:center;font-size:13px">Le restaurant vous appelle si besoin. Aucun compte à créer.</p>';
  }

  function readForm() {
    ["name", "phone", "landmark", "note"].forEach(function (k) { var el = $("#f-" + k); if (el) S.form[k] = el.value.trim(); });
  }

  function openCheckout() { $("#sheet").classList.remove("hidden"); document.body.style.overflow = "hidden"; renderCheckout(); }
  function closeCheckout() { readForm(); $("#sheet").classList.add("hidden"); document.body.style.overflow = ""; }

  function askGps() {
    if (!navigator.geolocation) return alert("La localisation n'est pas disponible sur ce téléphone.");
    var b = $("#gps"); b.querySelector("small").textContent = "Recherche…";
    navigator.geolocation.getCurrentPosition(function (p) {
      readForm();
      S.form.gps = { lat: +p.coords.latitude.toFixed(6), lng: +p.coords.longitude.toFixed(6), acc: Math.round(p.coords.accuracy) };
      renderCheckout();
    }, function () { b.querySelector("small").textContent = "Autorisez la localisation"; }, { enableHighAccuracy: true, timeout: 15000 });
  }

  function toggleVoice() {
    var b = $("#voice");
    if (recorder && recorder.state === "recording") { recorder.stop(); return; }
    if (!navigator.mediaDevices || !window.MediaRecorder) return alert("L'enregistrement vocal n'est pas disponible sur ce téléphone. Écrivez un repère.");
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      var types = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg", "audio/webm"];
      var type = types.find(function (t) { return MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(t); });
      recorder = new MediaRecorder(stream, type ? { mimeType: type, audioBitsPerSecond: 24000 } : undefined);
      var chunks = [], sec = 0;
      recorder.ondataavailable = function (e) { chunks.push(e.data); };
      recorder.onstop = function () {
        clearInterval(recTimer); stream.getTracks().forEach(function (t) { t.stop(); });
        var blob = new Blob(chunks, { type: (recorder.mimeType || "audio/webm").split(";")[0] });
        var r = new FileReader(); r.onload = function () { voiceData = r.result; readForm(); renderCheckout(); }; r.readAsDataURL(blob);
      };
      recorder.start();
      b.classList.add("rec"); b.querySelector("span:last-child").innerHTML = "Je vous écoute… 0 s<small>Appuyez pour terminer</small>";
      recTimer = setInterval(function () {
        sec++; b.querySelector("span:last-child").innerHTML = "Je vous écoute… " + sec + " s<small>Appuyez pour terminer</small>";
        if (sec >= 60) recorder.stop();
      }, 1000);
    }).catch(function () { alert("Autorisez le micro pour enregistrer un vocal."); });
  }

  function submit() {
    readForm();
    var f = S.form, btn = $("#submit");
    if (!f.pickup && !f.zoneId) return renderCheckout("Choisissez votre quartier 👆");
    if (!f.name) return renderCheckout("Indiquez votre prénom.");
    if (String(f.phone || "").replace(/\D/g, "").length < 9) return renderCheckout("Numéro de téléphone incomplet.");
    btn.disabled = true; btn.textContent = "Envoi en cours…";
    var payload = {
      name: f.name, phone: f.phone, pickup: !!f.pickup, zoneId: f.zoneId, landmark: f.landmark, note: f.note,
      gps: f.pickup ? null : f.gps, voice: f.pickup ? null : voiceData, payment: f.payment,
      items: Object.keys(S.cart).map(function (k) { return { id: k, qty: S.cart[k] }; })
    };
    api("/api/orders", payload).then(function (r) {
      var keep = { name: f.name, phone: f.phone, zoneId: f.zoneId, landmark: f.landmark, pickup: f.pickup, payment: f.payment };
      save("bv_client", keep); save("bv_last_cart", S.cart);
      var list = load("bv_orders") || []; list.push({ id: r.id, t: r.t, code: r.code, at: Date.now() }); save("bv_orders", list.slice(-10));
      S.cart = {}; S.form = keep; S.form.gps = null; voiceData = null;
      closeCheckout();
      location.hash = "#suivi/" + r.id + "/" + r.t;
    }).catch(function (e) { renderCheckout(e.message === "Failed to fetch" ? "Pas de connexion. Réessayez." : e.message); });
  }

  // ---------------------------------------------------------------- suivi (façon "tracker")
  var STEPS = [["nouvelle", "📝", "Reçue"], ["preparation", "👨🏾‍🍳", "En cuisine"], ["prete", "🛍️", "Prête"], ["livraison", "🛵", "En route"], ["livree", "🏠", "Livrée"]];
  var TITLES = { nouvelle: "Votre commande est arrivée en cuisine.", preparation: "Le chef prépare votre commande.", prete: "C'est prêt ! Le livreur arrive au restaurant.",
    livraison: "Votre livreur est en route.", livree: "Bon appétit ! 🎉", annulee: "Commande annulée." };

  function renderTrack(o) {
    var s = S.settings, idx = STEPS.findIndex(function (x) { return x[0] === o.status; });
    if (o.pickup) TITLES.prete = "C'est prêt ! Venez la récupérer.";
    var pct = Math.max(4, idx / (STEPS.length - 1) * 100);
    var payBlock = "";
    if ((o.payment === "wave" || o.payment === "om") && o.paymentState !== "payee" && o.status !== "annulee") {
      if (o.paymentState === "declaree") {
        payBlock = '<div class="card"><h3>Paiement</h3><p style="margin:0">✅ Merci ! Le restaurant vérifie votre paiement.</p></div>';
      } else if (o.payment === "wave") {
        var link = s.waveLink ? s.waveLink + (s.waveLink.indexOf("?") > -1 ? "&" : "?") + "amount=" + o.total : "";
        payBlock = '<div class="card"><h3>Payer avec Wave</h3><p style="margin:0 0 10px">Montant : <b class="price">' + F(o.total) + "</b>" +
          (s.waveNumber ? "<br>Numéro marchand : <b>" + esc(s.waveNumber) + "</b>" : "") + "</p>" +
          (link ? '<a class="btn block" style="background:var(--wave);color:#04243a" href="' + esc(link) + '" target="_blank" rel="noopener">Ouvrir Wave et payer</a>' : "") +
          '<button class="btn ghost block" style="margin-top:8px" id="paid">J\'ai payé</button></div>';
      } else {
        payBlock = '<div class="card"><h3>Payer avec Orange Money</h3><p style="margin:0 0 10px">Montant : <b class="price">' + F(o.total) + "</b><br>Numéro : <b>" + esc(s.omNumber) + "</b></p>" +
          '<a class="btn block" style="background:var(--om)" href="tel:' + encodeURIComponent(s.omUssd || "#144#") + '">Composer ' + esc(s.omUssd || "#144#") + "</a>" +
          '<button class="btn ghost block" style="margin-top:8px" id="paid">J\'ai payé</button></div>';
      }
    }
    var summary = "Commande " + o.code + "\n" + o.items.map(function (i) { return i.qty + "× " + i.name; }).join("\n") + "\nTotal : " + F(o.total);
    $("#trackview").innerHTML = '<div class="wrap track">' +
      '<a href="#" class="muted" style="text-decoration:none">← Retour au menu</a>' +
      '<p class="code">Commande ' + esc(o.code) + "</p><h1>" + esc(TITLES[o.status] || "") + "</h1>" +
      (o.status === "annulee" ? "" : '<div class="road"><div class="bar"><div class="fill" style="width:' + pct + '%"></div><span class="moto" style="left:' + pct + '%">🛵</span></div><ol>' +
        STEPS.map(function (x, i) { return '<li class="' + (i <= idx ? "done" : "") + '"><span class="e">' + x[1] + "</span>" + (o.pickup && x[0] === "livraison" ? "Retrait" : x[2]) + "</li>"; }).join("") + "</ol></div>") +
      (o.driver ? '<div class="card"><h3>Votre livreur</h3><div style="display:flex;align-items:center;gap:12px"><span style="font-size:34px">🧑🏾‍🦱</span><b style="flex:1">' + esc(o.driver.name) +
        '</b><a class="btn ok small" href="tel:' + esc(String(o.driver.phone).replace(/\s/g, "")) + '">Appeler</a></div></div>' : "") +
      payBlock +
      '<div class="card"><h3>Récapitulatif</h3><div class="lines">' + o.items.map(function (i) { return "<div><span>" + i.qty + "× " + esc(i.name) + '</span><span class="price">' + F(i.qty * i.price) + "</span></div>"; }).join("") +
      (o.pickup ? "" : "<div><span>Livraison · " + esc(o.zone) + '</span><span class="price">' + F(o.fee) + "</span></div>") +
      '<div class="tot"><span>Total</span><span class="price">' + F(o.total) + "</span></div></div>" +
      '<p class="muted" style="margin:8px 0 0;font-size:14px">' + ({ cash: "💵 À payer au livreur", wave: "Wave", om: "Orange Money" })[o.payment] + "</p></div>" +
      '<div class="card"><h3>Historique</h3><ul class="timeline">' + o.history.slice().reverse().map(function (h) {
        return "<li><b>" + new Date(h.at).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) + "</b> · " + esc(h.label) + "</li>";
      }).join("") + "</ul></div>" +
      '<a class="btn block" style="background:#25d366;margin-top:14px" target="_blank" rel="noopener" href="' + esc(waLink(summary)) + '">Une question ? Écrire sur WhatsApp</a>' +
      "</div>";
  }

  function showTrack(id, t) {
    $("#shop").classList.add("hidden"); $("#cartbar").classList.add("hidden"); $("#trackview").classList.remove("hidden");
    window.scrollTo(0, 0);
    var tick = function () {
      api("/api/orders/" + id + "?t=" + encodeURIComponent(t)).then(function (o) {
        renderTrack(o);
        if (o.status === "livree" || o.status === "annulee") clearInterval(trackTimer);
      }).catch(function () { if (!$("#trackview").innerHTML) $("#trackview").innerHTML = '<div class="track">Commande introuvable. <a href="#">Retour</a></div>'; });
    };
    $("#trackview").innerHTML = '<div class="track muted">Chargement…</div>';
    clearInterval(trackTimer); tick(); trackTimer = setInterval(tick, 8000);
    $("#trackview").onclick = function (e) {
      if (e.target.id !== "paid") return;
      var ref = prompt("Merci ! Référence de la transaction (facultatif) :", "") || "";
      api("/api/orders/" + id + "/paid?t=" + encodeURIComponent(t), { ref: ref }).then(renderTrack);
    };
  }

  function route() {
    var m = location.hash.match(/^#suivi\/(\w+)\/([\w-]+)/);
    document.body.classList.toggle("home", !m);
    $("#top").classList.toggle("over", !m && medalVisible);
    if (m) { $("#top").classList.remove("over"); return showTrack(m[1], m[2]); }
    clearInterval(trackTimer);
    $("#trackview").classList.add("hidden"); $("#shop").classList.remove("hidden");
    renderShop();
  }

  // ---------------------------------------------------------------- événements
  document.addEventListener("click", function (e) {
    var t = e.target.closest("button,a"); if (!t) return;
    var d = t.dataset;
    if (d.add) change(d.add, 1);
    else if (d.sub) change(d.sub, -1);
    else if (d.cat !== undefined) {
      document.querySelectorAll(".cats button").forEach(function (b) { b.classList.toggle("on", b === t); });
      var sec = document.getElementById("cat-" + d.cat); if (sec) window.scrollTo({ top: sec.offsetTop - 120, behavior: "smooth" });
    }
    else if (d.close !== undefined) closeCheckout();
    else if (d.mode !== undefined) { readForm(); S.form.pickup = d.mode === "1"; renderCheckout(); }
    else if (d.zone) { readForm(); S.form.zoneId = d.zone; renderCheckout(); }
    else if (d.pay) { readForm(); S.form.payment = d.pay; renderCheckout(); }
    else if (t.id === "gps") askGps();
    else if (t.id === "voice") toggleVoice();
    else if (t.id === "submit") submit();
    else if (t.id === "open-checkout" || t.id === "open-checkout2") openCheckout();
    else if (t.id === "again") { var p = load("bv_last_cart") || {}; Object.keys(p).forEach(function (k) { if (itemById(k)) S.cart[k] = p[k]; }); renderShop(); openCheckout(); }
  });
  $("#sheet").addEventListener("click", function (e) { if (e.target.id === "sheet") closeCheckout(); });
  window.addEventListener("hashchange", route);
  // barre du haut transparente tant que la grande médaille du logo est visible
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (e) {
      medalVisible = e[0].isIntersecting;
      $("#top").classList.toggle("over", medalVisible && document.body.classList.contains("home"));
    }, { rootMargin: "-60px 0px 0px 0px" }).observe($(".medal"));
  }

  // ---------------------------------------------------------------- application installable
  var installEvt = null;
  var ua = navigator.userAgent;
  var isIOS = /iphone|ipad|ipod/i.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  var isAndroid = /android/i.test(ua);
  function installed() { return matchMedia("(display-mode: standalone)").matches || navigator.standalone === true; }
  function canOffer() { return !installed() && (installEvt || isIOS || isAndroid); }
  function renderInstall() {
    var hidden = (load("bv_install_later") || 0) > Date.now();
    $("#install-card").innerHTML = canOffer() && !hidden ? '<div class="install"><img src="/img/apple-touch-icon.png" alt="">' +
      '<div class="txt"><b>Installez l\'application</b>Commandez en un geste depuis l\'écran d\'accueil de votre téléphone.</div>' +
      '<button class="btn" data-install>Installer</button><button class="x" data-install-later aria-label="Plus tard">×</button></div>' : "";
    $("#install-link").classList.toggle("hidden", !canOffer());
  }
  function showInstallHelp() {
    var share = '<svg viewBox="0 0 24 24"><path d="M12 3v12M8 7l4-4 4 4M5 11v9h14v-9"/></svg>';
    var plus = '<svg viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16" rx="4"/><path d="M12 8v8M8 12h8"/></svg>';
    var body = isIOS
      ? '<ol class="ios-steps"><li><span class="n">1</span>' + share + '<span>Touchez le bouton <b>Partager</b> en bas de Safari (ou en haut sur iPad).</span></li>' +
        '<li><span class="n">2</span>' + plus + '<span>Faites défiler puis touchez <b>Sur l\'écran d\'accueil</b>.</span></li>' +
        '<li><span class="n">3</span><img src="/img/apple-touch-icon.png" width="26" height="26" style="border-radius:7px" alt=""><span>Touchez <b>Ajouter</b> : l\'icône Bella Vista apparaît avec vos applications.</span></li></ol>' +
        '<p class="ios-arrow">Sur iPhone, utilisez Safari pour installer l\'application.</p>'
      : '<ol class="ios-steps"><li><span class="n">1</span><span>Ouvrez le menu <b>⋮</b> du navigateur (en haut à droite).</span></li>' +
        '<li><span class="n">2</span><span>Touchez <b>Installer l\'application</b> ou <b>Ajouter à l\'écran d\'accueil</b>.</span></li>' +
        '<li><span class="n">3</span><span>Confirmez : l\'icône Bella Vista apparaît avec vos applications.</span></li></ol>';
    $("#panel").innerHTML = '<div class="grab"></div><h2>Installer l\'application <button class="close" data-close aria-label="Fermer">×</button></h2>' + body +
      '<button class="btn block dark" data-close>J\'ai compris</button>';
    $("#sheet").classList.remove("hidden");
  }
  function doInstall() {
    if (installEvt) {
      installEvt.prompt();
      installEvt.userChoice.then(function () { installEvt = null; renderInstall(); });
    } else showInstallHelp();
  }
  window.addEventListener("beforeinstallprompt", function (e) { e.preventDefault(); installEvt = e; renderInstall(); });
  window.addEventListener("appinstalled", function () { installEvt = null; renderInstall(); });
  document.addEventListener("click", function (e) {
    var t = e.target.closest("button"); if (!t) return;
    if (t.dataset.install !== undefined || t.id === "install-link") doInstall();
    if (t.dataset.installLater !== undefined) { save("bv_install_later", Date.now() + 7 * 864e5); renderInstall(); }
  });
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js").catch(function () {}); });
  }
  renderInstall();

  api("/api/public").then(function (d) {
    S.settings = d.settings; S.menu = d.menu; S.categories = d.categories; S.zones = d.zones; S.todayCount = d.todayCount || 0;
    document.title = d.settings.name + " — Commander en ligne";
    if (S.form.zoneId && !S.zones.some(function (z) { return z.id === S.form.zoneId; })) S.form.zoneId = null;
    route();
  }).catch(function (e) {
    var msg = /fetch|network|load/i.test(e.message) ? "Connexion impossible. Vérifiez votre internet et rechargez la page." : e.message;
    $("#list").innerHTML = '<p class="section">' + esc(msg) + "</p>";
  });
})();
