// Scanner QR / code-barres : API native BarcodeDetector, aucune bibliothèque tierce.
(function () {
  "use strict";
  const status = document.getElementById("scan-status");
  const video = document.getElementById("cam");
  if (!status || !video) return;
  const staff = status.dataset.target === "staff";

  if (!("BarcodeDetector" in window)) {
    document.getElementById("scan-native").classList.add("hidden");
    document.getElementById("scan-fallback").classList.remove("hidden");
    return;
  }
  const detector = new window.BarcodeDetector({ formats: ["qr_code", "ean_13", "ean_8", "code_128", "upc_a"] });

  // Seuls les liens internes /p/<jeton> sont suivis ; tout autre contenu est traité comme un code
  // recherché côté serveur : jamais de redirection vers un site externe.
  function go(text) {
    let code = (text || "").trim();
    try {
      const url = new URL(code);
      const match = url.pathname.match(/^\/p\/([A-Za-z0-9]{1,40})\/?$/);
      if (url.origin !== location.origin || !match) {
        status.textContent = "Ce QR code ne correspond pas à un produit Y-Thioune.";
        return false;
      }
      code = match[1];
    } catch (e) { /* pas une URL : code-barres ou référence */ }
    if (!/^[A-Za-z0-9-]{1,40}$/.test(code)) {
      status.textContent = "Code non reconnu.";
      return false;
    }
    status.textContent = "Code lu, recherche…";
    location.assign((staff ? "/gestion/scan" : "/scanner") + "?code=" + encodeURIComponent(code));
    return true;
  }

  async function read(source) {
    const codes = await detector.detect(source);
    return codes.length ? codes[0].rawValue : null;
  }

  document.getElementById("qr-file").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      const value = await read(await createImageBitmap(file));
      if (!value) status.textContent = "Aucun code détecté sur cette image.";
      else go(value);
    } catch (err) {
      status.textContent = "Image illisible.";
    }
  });

  document.getElementById("start-cam").addEventListener("click", async () => {
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
    } catch (e) {
      status.textContent = "Caméra indisponible : chargez plutôt une photo du code.";
      return;
    }
    video.srcObject = stream;
    video.classList.remove("hidden");
    await video.play();
    status.textContent = "Visez le code…";
    const stop = () => stream.getTracks().forEach((t) => t.stop());
    const loop = async () => {
      if (video.readyState >= video.HAVE_ENOUGH_DATA) {
        try {
          const value = await read(video);
          if (value && go(value)) { stop(); return; }
        } catch (e) { /* image suivante */ }
      }
      setTimeout(loop, 250);
    };
    loop();
  });
})();
