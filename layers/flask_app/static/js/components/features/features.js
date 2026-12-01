
export const GettingEveryThing = (route) => {
    fetch(route, {
        method: "GET",
        headers: {
            "Accept": "application/json"
        }
    })
    .then(res => {
        if (!res.ok) throw new Error("Erreur réseau");
        return res.json();
    })
    .then(data => {
        if (data.success) {
            // --- LOGIQUE CHIRURGICALE ---

            // 1. On vérifie si 'groupe' existe pour éviter les erreurs
            if (data.groupe) {
                // On crée le nom de la clé dynamiquement (ex: "sellersData")
                const storageKey = data.groupe + "sData";

                // 2. Sécurité : si data.data n'existe pas, on enregistre "[]"
                const valueToStore = (data.data && Array.isArray(data.data))
                                     ? data.data
                                     : [];

                sessionStorage.setItem(storageKey, JSON.stringify(valueToStore));
                if (data.groupe === 'seller') {
                    console.log(JSON.stringify(data.message))
                     // alert(JSON.stringify(data.data))
                     // alert(JSON.stringify(data))
                    // const currentUrl = window.location.href;
                    // const pathSegment = currentUrl.split("/")
                    // if(pathSegment.at(-1) === ""){
                    //     window.location.reload();
                    // }else if(pathSegment.at(-1).startsWith("product-")){
                    //     window.location.reload();
                    // }
                }
            }

            // 3. Mise à jour de l'interface
            const currentUrl = window.location.href;
            const pathSegment = currentUrl.split("/")
            if(pathSegment.at(-1) === "dashboard"){
                renderDashboard();
            }

            console.log(`Données stockées pour le groupe : ${data.groupe}`, data.data);
        } else {
            console.log("Erreur: " + data.message);
            alert(data.message)
        }
    })
    .catch(err => {
        console.error("❌ ÉCHEC DE LA REQUÊTE :");
        console.error("Message :", err);
        if (err.response) {
            // L'erreur vient du serveur (ex: 404, 500)
            console.error("Code Status :", err.response.status);
            console.error("Détails :", err.response.data);
        } else if (err.request) {
            // La requête a été envoyée mais aucune réponse n'a été reçue (ex: problème réseau)
            console.error("Erreur Réseau : Aucune réponse du serveur");
        }
    });
}

export const updateDataSession = (incomingData, sessionKey) => {
    try {
        // Extraction du tableau de produits (gère l'objet de réponse complet ou le tableau seul)
        let itemsToProcess = incomingData.products ? incomingData.products : incomingData;

        // Sécurité : conversion en tableau si un seul produit est envoyé hors tableau
        if (!Array.isArray(itemsToProcess)) {
            itemsToProcess = [itemsToProcess];
        }

        const rawData = sessionStorage.getItem(sessionKey);
        if (!rawData) return false;

        const currentData = JSON.parse(rawData);

        // Transformation des données locales
        const newData = currentData.map(localItem => {
            // On cherche si le produit local est présent dans la liste des produits vendus
            const match = itemsToProcess.find(newItem => newItem._key === localItem.id);

            if (match && match.details) {
                return {
                    ...localItem,
                    detail: {
                        ...localItem.detail,
                        quantite: match.details.quantite // Mise à jour de la nouvelle quantité
                    }
                };
            }
            // Si pas de match, on garde le produit tel quel
            return localItem;
        });

        // Mise à jour physique du storage
        sessionStorage.setItem(sessionKey, JSON.stringify(newData));
        console.log("Mis a jour effectue")
        return true;

    } catch (error) {
        console.error("Erreur lors de la mise à jour du sessionStorage:", error);
        return false;
    }
};


export const notifManager = (message, isSuccess = true) => {
    console.log("Toast demandé :", message, isSuccess); // Pour debugger

    // 1. Création de l'élément
    const toast = document.createElement('div');

    // Style Tailwind + Styles Inline de secours pour être SÛR que ça s'affiche
    const bgColor = isSuccess ? '#16a34a' : '#dc2626'; // Vert ou Rouge
    const icon = isSuccess ? 'fa-circle-check' : 'fa-circle-exclamation';

    toast.className = `fixed top-10 right-10 z-[10000] flex items-center gap-3 px-6 py-4 rounded-2xl shadow-2xl text-white transform transition-all duration-500 translate-x-full opacity-0`;

    // Style inline pour contourner d'éventuels soucis de compilation Tailwind
    toast.style.backgroundColor = bgColor;
    toast.style.position = 'fixed';
    toast.style.minWidth = '250px';

    toast.innerHTML = `
        <i class="fa-solid ${icon} text-lg"></i>
        <div class="flex flex-col">
            <p class="font-black text-[12px] uppercase tracking-widest leading-none">${isSuccess ? 'Succès' : 'Erreur'}</p>
            <p class="font-bold text-xs mt-1 text-[16px]">${message}</p>
        </div>
    `;

    // 2. Ajout au document
    document.body.appendChild(toast);

    // 3. Animation d'entrée
    setTimeout(() => {
        toast.classList.remove('translate-x-full', 'opacity-0');
        toast.classList.add('translate-x-0', 'opacity-100');
    }, 100);

    // 4. Disparition automatique
    setTimeout(() => {
        toast.classList.remove('translate-x-0', 'opacity-100');
        toast.classList.add('translate-x-full', 'opacity-0');

        setTimeout(() => toast.remove(), 500);
    }, 5000);
}

export const envoyerFormulaire = (formId, route, methode, loader, alerte) => {
        let formData = new FormData($('#' + formId)[0]);

        if (loader) loader.removeClass('hidden')
        if (!alerte.hasClass('hidden')) alerte.addClass('hidden').text("")
        if(alerte.hasClass('shadow-green-700')) alerte.removeClass("text-green-700 shadow-green-700 bg-green-200")
        if(alerte.hasClass("shadow-red-700")) alerte.removeClass("text-red-700 shadow-red-700 bg-red-200")

        $.ajax({
            type: methode,
            url: route,
            data: formData,
            processData: false,
            contentType: false,
            dataType: 'json',
            headers: {
            "X-CSRFToken": $('meta[name="csrf-token"]').attr('content')
            },

            success: function(response) {//D@shN@gi72!
                if (response.success) {
                    notifManager(response.message, true)
                    alerte.html(response.message)
                    alerte.removeClass('hidden')
                    loader.addClass('hidden')
                    alerte.addClass('text-green-700 shadow-green-700 bg-green-200');
                    // setTimeout(function () {
                    //     window.location.href = "dashboard"
                    // }, 2500)
                }
                else{
                    alerte.html(response.message)
                    alerte.removeClass('hidden')
                    loader.addClass('hidden')
                    alerte.addClass('text-red-700 shadow-md shadow-red-700 bg-red-200');
                }
            },
            error: function(xhr) {
                alerte.html("Erreur " + xhr.status + ": " + xhr.statusText)
                alerte.addClass('text-red-700 shadow-md shadow-red-700 bg-red-200')
                console.log(xhr.responseText);
            }
        });
}
