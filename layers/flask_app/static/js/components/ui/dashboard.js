export const bloc_meteo = (bloc) => {
    bloc.innerHTML = `
        <div class="flex flex-col h-full border border-gray-200 rounded-xl bg-gray-50 overflow-hidden font-sans">
            
            <div id="chatHistory" class="flex-1 p-4 overflow-y-auto flex flex-col gap-4 bg-white">
                
                <div class="flex gap-3 max-w-[85%] items-start self-start">
                    <div class="w-8 h-8 min-w-[32px] bg-gray-200 rounded-full flex items-center justify-center text-base">🤖</div>
                    <div class="p-2.5 px-3.5 rounded-lg text-sm leading-relaxed shadow-sm bg-amber-50 text-amber-800 border border-dashed border-amber-200 italic">
                        Bienvenue sur l'interface d'inférence DashMeteo. Posez vos questions climatiques ici.
                    </div>
                </div>

                <div class="flex gap-3 max-w-[85%] items-start self-end flex-row-reverse">
                    <div class="w-8 h-8 min-w-[32px] bg-blue-600 text-white rounded-full flex items-center justify-center text-base">👤</div>
                    <div class="p-2.5 px-3.5 rounded-lg text-sm leading-relaxed shadow-sm bg-blue-700 text-white rounded-br-none">
                        Exemple de prompt envoyé...
                    </div>
                </div>

                <div class="flex gap-3 max-w-[85%] items-start self-start">
                    <div class="w-8 h-8 min-w-[32px] bg-gray-200 rounded-full flex items-center justify-center text-base">🤖</div>
                    <div class="p-2.5 px-3.5 rounded-lg text-sm leading-relaxed shadow-sm bg-gray-100 text-gray-800 rounded-bl-none">
                        Exemple de réponse générée par le modèle...
                    </div>
                </div>

            </div>

            <div class="p-3 px-4 bg-gray-50 border-t border-gray-200">
                <div class="flex bg-white border border-gray-300 rounded-lg p-1.5 px-3 items-center shadow-sm focus-within:border-blue-500 focus-within:ring-2 focus-within:ring-blue-200 transition-all">
                    <textarea 
                        id="promptInput" 
                        class="flex-1 border-none resize-none outline-none text-sm text-gray-700 pr-2 placeholder-gray-400"
                        placeholder="Ex: Quel est le risque d'inondation à Matam cette semaine ?" 
                        rows="2"
                    ></textarea>
                    <button id="sendPromptBtn" class="bg-none border-none text-blue-600 hover:text-blue-800 cursor-pointer p-1 flex items-center justify-center transition-colors" title="Envoyer le prompt">
                        <svg viewBox="0 0 24 24" class="w-6 h-6">
                            <path fill="currentColor" d="M2,21L23,12L2,3V10L17,12L2,14V21Z" />
                        </svg>
                    </button>
                </div>
            </div>

        </div>
    `;
};

export const bloc_ingestion = (bloc) => {
    // Gestion de la compatibilité objet jQuery / élément DOM natif
    const target = bloc.jquery ? bloc[0] : bloc;

    // language=HTML
    target.innerHTML = `
        <div class="w-full h-full flex flex-col bg-slate-50 text-slate-800 font-sans">
            <div class="p-4 bg-blue-600 w-full h-14 flex items-center justify-between shadow-sm rounded-tl-lg">
                <p class="text-white font-bold uppercase tracking-wider flex items-center gap-2">
                    <i class="fa-solid fa-download"></i> Ingestion des Flux
                </p>
                <span class="text-xs bg-blue-500 text-white px-2 py-1 rounded-full font-semibold">Pipeline Actif</span>
            </div>
            
            <div class="w-full h-[calc(100%-3.5rem)] overflow-y-auto p-6 bg-slate-100/70 flex flex-col gap-6">
                
                <div class="w-full flex flex-wrap md:flex-nowrap gap-6">
                    
                    <div id="bloc-form-text" class="w-full md:w-1/2 bg-white border border-slate-200 rounded-xl p-5 shadow-sm flex flex-col gap-3 hover:border-blue-400 transition-colors duration-200 min-h-[240px] h-[240px]">
                        <div class="flex items-center gap-3">
                            <div class="w-9 h-9 rounded-lg bg-blue-50 flex items-center justify-center text-blue-600 text-base">
                                <i class="fa-solid fa-file-code"></i>
                            </div>
                            <div class="w-full flex justify-between items-center">
                                <div>
                                    <h3 class="font-bold text-sm text-slate-900">Textes</h3>
                                    <p class="text-[11px] text-slate-500">TXT</p>
                                </div>
                                <div>
                                    <p id="status-text" class="text-blue-600 text-xs font-medium">Aucun fichier ajoute !</p>
                                </div>
                            </div>
                        </div>
                        <p class="text-xs text-slate-600 leading-relaxed truncate">
                            Injectez fichiers text directement dans la queue d'événements.
                        </p>
                        <form id="form-ingestion-text" class="flex flex-col gap-3 mt-1 flex-1">
                            <label class="w-full h-12 border-2 border-dashed border-slate-200 hover:border-blue-400 rounded-lg flex flex-col items-center justify-center cursor-pointer bg-slate-50/50 transition-colors">
                                <i class="fa-solid fa-cloud-arrow-up text-slate-400 mb-0.5 text-base"></i>
                                <span class="text-xs text-slate-500">Déposer ou Choisir un fichier</span>
                                <input type="file" accept=".txt," multiple class="hidden" name="file_text">
                            </label>
                            <input type="hidden" name="file-type" value="text">
                            <div id="bloc-loader-text" class="top-3 flex w-full h-0 flex items-center justify-center relative">
                                <span id="loader" class="hidden absolute h-4 top-[.8rem] left-[35%] flex items-center justify-center transition-all duration-300">
                                    <span class="w-7 h-7 border-5 border-white border-dashed rounded-full animate-spin"></span>
                                </span>
        
                                <p id="alerte-text" class="hidden text-[13px] text-sm text-center font-bold italic px-7 py-1 rounded-full shadow-sm animate-pulse border border-red-100">
                                </p>
                            </div>
                            <button type="submit" class="uppercase cursor-pointer w-full py-3 bg-blue-500 hover:bg-blue-600 active:scale-[0.99] transition-all text-white rounded-lg text-xs font-bold shadow-sm mt-auto">
                                Soumettre
                            </button>
                        </form>
                    </div>

                    <div id="bloc-form-pdf" class="w-full md:w-1/2 bg-white border border-slate-200 rounded-xl p-5 shadow-sm flex flex-col gap-3 hover:border-red-400 transition-colors duration-200 min-h-[240px] h-[240px]">
                        <div class="flex items-center gap-3">
                            <div class="w-9 h-9 rounded-lg bg-red-50 flex items-center justify-center text-red-600 text-base">
                                <i class="fa-solid fa-file-pdf"></i>
                            </div>
                            <div class="w-full flex justify-between items-center">
                                <div>
                                    <h3 class="font-bold text-sm text-slate-900">Rapports PDF</h3>
                                    <p class="text-[11px] text-slate-500">PDF</p>
                                </div>
                                <div>
                                    <p id="status-pdf" class="text-red-600 text-xs font-medium">Aucun fichier ajoute !</p>
                                </div>
                            </div>
                        </div>
                        <p class="text-xs text-slate-600 leading-relaxed truncate">
                            Analyse et extraction via OCR pour enrichir le Vector Store et alimenter vos modèles décisionnels.
                        </p>
                        <form id="form-ingestion-pdf" class="flex flex-col gap-3 mt-1 flex-1">
                            <label class="w-full h-12 border-2 border-dashed border-slate-200 hover:border-red-400 rounded-lg flex flex-col items-center justify-center cursor-pointer bg-slate-50/50 transition-colors">
                                <i class="fa-solid fa-file-import text-slate-400 mb-0.5 text-base"></i>
                                <span class="text-xs text-slate-500">Déposer votre rapport PDF</span>
                                <input type="file" accept=".pdf" multiple class="hidden" name="file_pdf">
                            </label>
                            <input type="hidden" name="file-type" value="pdf">
                            <div id="bloc-loader-pdf" class="top-3 flex w-full h-0 flex items-center justify-center relative">
                                <span id="loader" class="hidden absolute h-4 top-[.8rem] left-[35%] flex items-center justify-center transition-all duration-300">
                                    <span class="w-7 h-7 border-5 border-white border-dashed rounded-full animate-spin"></span>
                                </span>
        
                                <p id="alerte-pdf" class="hidden text-[13px] text-sm text-center font-bold italic px-7 py-1 rounded-full shadow-sm animate-pulse border border-red-100">
                                </p>
                            </div>
                            <button type="submit" class="uppercase cursor-pointer w-full py-3 bg-red-500 hover:bg-red-600 active:scale-[0.99] transition-all text-white rounded-lg text-xs font-bold shadow-sm mt-auto">
                                Soumettre
                            </button>
                        </form>
                    </div>

                </div>

                <div class="w-full flex flex-wrap md:flex-nowrap gap-6">
                    <div id="bloc-form-video" class="w-full md:w-1/2 bg-white border border-slate-200 rounded-xl p-5 shadow-sm flex flex-col gap-3 hover:border-purple-400 transition-colors duration-200 min-h-[240px] h-[240px]">
                        <div class="flex items-center gap-3">
                            <div class="w-9 h-9 rounded-lg bg-purple-50 flex items-center justify-center text-purple-600 text-base">
                                <i class="fa-solid fa-film"></i>
                            </div>
                            <div class="w-full flex justify-between items-center">
                                <div>
                                    <h3 class="font-bold text-sm text-slate-900">Flux Vidéos & Médias</h3>
                                    <p class="text-[11px] text-slate-500">MP4, AVI</p>
                                </div>
                                <div>
                                    <p id="status-video" class="text-purple-600 text-xs font-medium">Aucun fichier ajoute !</p>
                                </div>
                            </div>
                        </div>
                        <p class="text-xs text-slate-600 leading-relaxed truncate">
                            Ingestion de fichiers vidéos locaux d'évolution météo ou environnementale pour vos modèles de vision.
                        </p>
                        <form id="form-ingestion-video" class="flex flex-col gap-3 mt-1 flex-1">
                            <label class="w-full h-12 border-2 border-dashed border-slate-200 hover:border-purple-400 rounded-lg flex flex-col items-center justify-center cursor-pointer bg-slate-50/50 transition-colors">
                                <i class="fa-solid fa-video text-slate-400 mb-0.5 text-base"></i>
                                <span class="text-xs text-slate-500">Déposer un fichier vidéo</span>
                                <input type="file" accept=".mp4,.avi" multiple class="hidden" name="file_video">
                            </label>
                            <input type="hidden" name="file-type" value="video">
                            <div id="bloc-loader-video" class="top-3 flex w-full h-0 flex items-center justify-center relative">
                                <span id="loader" class="hidden absolute h-4 top-[.8rem] left-[35%] flex items-center justify-center transition-all duration-300">
                                    <span class="w-7 h-7 border-5 border-white border-dashed rounded-full animate-spin"></span>
                                </span>
        
                                <p id="alerte-video" class="hidden text-[13px] text-sm text-center font-bold italic px-7 py-1 rounded-full shadow-sm animate-pulse border border-red-100">
                                </p>
                            </div>
                            <button type="submit" class="uppercase cursor-pointer w-full py-3 bg-purple-500 hover:bg-purple-600 active:scale-[0.99] transition-all text-white rounded-lg text-xs font-bold shadow-sm mt-auto">
                                Soumettre
                            </button>
                        </form>
                    </div>

                    <div id="bloc-form-youtube" class="w-full md:w-1/2 bg-white border border-slate-200 rounded-xl p-5 shadow-sm flex flex-col gap-3 hover:border-rose-400 transition-colors duration-200 min-h-[240px] h-[240px]">
                        <div class="flex items-center gap-3">
                            <div class="w-9 h-9 rounded-lg bg-rose-50 flex items-center justify-center text-rose-600 text-base">
                                <i class="fa-brands fa-youtube text-lg"></i>
                            </div>
                            <div class="w-full flex justify-between items-center">
                                <div>
                                    <h3 class="font-bold text-sm text-slate-900">Streaming & YouTube</h3>
                                    <p class="text-[11px] text-slate-500">URL</p>
                                </div>
                                <div>
                                    <p id="status-youtube" class="text-rose-600 text-xs font-medium">Aucun lien fourni !</p>
                                </div>
                            </div>
                        </div>
                        <p class="text-xs text-slate-600 leading-relaxed truncate">
                            Récupérez une vidéo ou un live via son lien pour en extraire l'audio, les sous-titres ou analyser le flux d'images.
                        </p>
                        <form id="form-ingestion-youtube" class="flex flex-col gap-3 mt-1 flex-1">
                            <div class="w-full">
                                <div class="relative mt-1 rounded-md shadow-sm">
                                    <div class="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3">
                                        <i class="fa-solid fa-link text-slate-400 text-xs"></i>
                                    </div>
                                    <input type="url" name="url_youtube" id="url_youtube" 
                                           placeholder="https://www.youtube.com/watch?v=..." 
                                           class="block w-full rounded-lg border border-slate-200 bg-slate-50/50 py-2.5 pl-9 pr-3 text-xs text-slate-800 placeholder-slate-400 focus:border-rose-400 focus:bg-white focus:outline-none transition-all">
                                </div>
                            </div>
                            <input type="hidden" name="file-type" value="youtube">
                            <div id="bloc-loader-youtube" class="top-3 flex w-full h-0 flex items-center justify-center relative">
                                <span id="loader" class="hidden absolute h-4 top-[.8rem] left-[35%] flex items-center justify-center transition-all duration-300">
                                    <span class="w-7 h-7 border-5 border-white border-dashed rounded-full animate-spin"></span>
                                </span>
        
                                <p id="alerte-youtube" class="hidden text-[13px] text-sm text-center font-bold italic px-7 py-1 rounded-full shadow-sm animate-pulse border border-red-100">
                                </p>
                            </div>
                            <button type="submit" class="uppercase cursor-pointer w-full py-3 bg-rose-500 hover:bg-rose-600 active:scale-[0.99] transition-all text-white rounded-lg text-xs font-bold shadow-sm mt-auto">
                                Soumettre
                            </button>
                        </form>
                    </div>

                </div>
                
                <div class="w-full flex flex-wrap md:flex-nowrap gap-6">
                    
                    <div id="bloc-form-magnet" class="w-full md:w-1/2 bg-white border border-slate-200 rounded-xl p-5 shadow-sm flex flex-col gap-3 hover:border-green-400 transition-colors duration-200 min-h-[240px] h-[240px]">
                        <div class="flex items-center gap-3">
                            <div class="w-9 h-9 rounded-lg bg-green-50 flex items-center justify-center text-green-600 text-base">
                                <i class="fa-solid fa-magnet text-lg"></i>
                            </div>
                            <div class="w-full flex justify-between items-center">
                                <div>
                                    <h3 class="font-bold text-sm text-slate-900">Magnet Unique</h3>
                                    <p class="text-[11px] text-slate-500">URI MAGNET</p>
                                </div>
                                <div>
                                    <p id="status-magnet" class="text-green-600 text-xs font-medium">Aucun magnet fourni !</p>
                                </div>
                            </div>
                        </div>
                        <p class="text-xs text-slate-600 leading-relaxed truncate">
                            Récupérez directement un fichier ou une ressource via sa clé brute d'identification.
                        </p>
                        <form id="form-ingestion-magnet" class="flex flex-col gap-3 mt-1 flex-1">
                            <div class="w-full">
                                <div class="relative mt-1 rounded-md shadow-sm">
                                    <div class="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3">
                                        <i class="fa-solid fa-link text-slate-400 text-xs"></i>
                                    </div>
                                    <input type="text" name="magnet" id="magnet" 
                                           placeholder="magnet:?xt=urn:btih:..." 
                                           class="block w-full rounded-lg border border-slate-200 bg-slate-50/50 py-2.5 pl-9 pr-3 text-xs text-slate-800 placeholder-slate-400 focus:border-green-400 focus:bg-white focus:outline-none transition-all">
                                </div>
                            </div>
                            <input type="hidden" name="file-type" value="magnet">
                            <div id="bloc-loader-magnet" class="top-3 flex w-full h-0 flex items-center justify-center relative">
                                <span id="loader" class="hidden absolute h-4 top-[.8rem] left-[35%] flex items-center justify-center transition-all duration-300">
                                    <span class="w-7 h-7 border-5 border-white border-dashed rounded-full animate-spin"></span>
                                </span>
                                <p id="alerte-magnet" class="hidden text-[13px] text-sm text-center font-bold italic px-7 py-1 rounded-full shadow-sm animate-pulse border border-red-100"></p>
                            </div>
                            <button type="submit" class="uppercase cursor-pointer w-full py-3 bg-green-500 hover:bg-green-600 active:scale-[0.99] transition-all text-white rounded-lg text-xs font-bold shadow-sm mt-auto">
                                Soumettre
                            </button>
                        </form>
                    </div>

                    <div id="bloc-form-scraper" class="w-full md:w-1/2 bg-white border border-slate-200 rounded-xl p-5 shadow-sm flex flex-col gap-3 hover:border-emerald-400 transition-colors duration-200 min-h-[240px] h-[240px]">
                        <div class="flex items-center gap-3">
                            <div class="w-9 h-9 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-600 text-base">
                                <i class="fa-solid fa-spider"></i>
                            </div>
                            <div class="w-full flex justify-between items-center">
                                <div>
                                    <h3 class="font-bold text-sm text-slate-900">Scraper & Indexation</h3>
                                    <p class="text-[11px] text-slate-500">URL PAGINATION</p>
                                </div>
                                <div>
                                    <p id="status-scraper" class="text-emerald-600 text-xs font-medium">Aucun site ciblé !</p>
                                </div>
                            </div>
                        </div>
                        <p class="text-xs text-slate-600 leading-relaxed truncate">
                            Extraction itérative, collecte automatisée de liens et parsing des listes paginées du web.
                        </p>
                        <form id="form-ingestion-scraper" class="flex flex-col gap-3 mt-1 flex-1">
                            <div class="w-full flex gap-2">
                                <div class="relative mt-1 rounded-md shadow-sm flex-1">
                                    <div class="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3">
                                        <i class="fa-solid fa-globe text-slate-400 text-xs"></i>
                                    </div>
                                    <div class="w-full flex gap-2">
                                        <input type="url" name="torrent_url" id="torrent_url" 
                                               placeholder="https://example.com/page/1" 
                                               class="flex-4 w-full rounded-lg border border-slate-200 bg-slate-50/50 py-2.5 pl-9 pr-3 text-xs text-slate-800 placeholder-slate-400 focus:border-emerald-400 focus:bg-white focus:outline-none transition-all">
                                        <input type="text" name="source" placeholder="Nom du site" class="flex-1 w-full rounded-lg border border-slate-200 bg-slate-50/50 py-2.5 pl-9 pr-3 text-xs text-slate-800 placeholder-slate-400 focus:border-emerald-400 focus:bg-white focus:outline-none transition-all">
                                        <input type="text" name="type" placeholder="Type fichier" class="flex-1 w-full rounded-lg border border-slate-200 bg-slate-50/50 py-2.5 pl-9 pr-3 text-xs text-slate-800 placeholder-slate-400 focus:border-emerald-400 focus:bg-white focus:outline-none transition-all">
                                    </div>    
                                </div>

                            </div>
                            <input type="hidden" name="file-type" value="scraper_pipeline">
                            <div id="bloc-loader-scraper" class="top-3 flex w-full h-0 flex items-center justify-center relative">
                                <span id="loader" class="hidden absolute h-4 top-[.8rem] left-[35%] flex items-center justify-center transition-all duration-300">
                                    <span class="w-7 h-7 border-5 border-white border-dashed rounded-full animate-spin"></span>
                                </span>
                                <p id="alerte-scraper" class="hidden text-[13px] text-sm text-center font-bold italic px-7 py-1 rounded-full shadow-sm animate-pulse border border-red-100"></p>
                            </div>
                            <button type="submit" class="uppercase cursor-pointer w-full py-3 bg-emerald-500 hover:bg-emerald-600 active:scale-[0.99] transition-all text-white rounded-lg text-xs font-bold shadow-sm mt-auto">
                                SOUMETTRE
                            </button>
                        </form>
                    </div>

                </div>

            </div>
        </div>
    `;
};

export const bloc_data = (bloc)=>{
    bloc.innerHTML = `
        <div>Datas's bloc </div>
    `
}

export const bloc_model = (bloc) =>{
    bloc.innerHTML = `
        <div>Models bloac informations </div>
    `
}

export const bloc_entrainement = (bloc)=>{
    bloc.innerHTML = `
        <div>Le bloc entrainement historic / en cours !!! </div>
    `
}

export const bloc_processing = (bloc) =>{
    bloc.innerHTML = `
        <div>Et enfin le bloc processing </div>
    `
}

export const bloc_etat = (bloc) => {
    bloc.innerHTML = `
        <div id="bloc-all-work-state" class="w-full h-full max-h-full p-3 flex flex-col gap-3 overflow-hidden">
            <div id="bloc-main-dashboard" class="w-full h-full rounded-[.7rem] p-2 flex flex-col gap-2">
                
                <div id="ingestion" class="flex p-2 w-full flex-1 max-h-[33%] justify-around">
                    <fieldset id="ingestion-fieldset" class="w-full h-full flex gap-3">
                        <legend class="font-bold text-blue-600 pb-1">Ingestion ...</legend>
                        <div id="torrent" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                        
                        <div id="geonames" class="flex flex-col rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer overflow-hidden">
                            <p id="header-geonames" class="w-full h-8 min-h-[2rem] flex items-center justify-center gap-1 bg-slate-300 p-1">
                                <span id="count-downloaded-country" class="text-blue-500 font-bold"></span>
                                <span id="text-downloaded-country" class="text-blue-500 font-bold"></span>
                            </p>
                            <div id="body-geonames" class="w-full flex-1 overflow-y-auto text-[12px] p-1">
                                
                            </div>
                        </div>
                        
                        <div id="scrapping" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                        <div id="flask" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                    </fieldset>
                </div>
                
                <div id="processing" class="flex p-2 gap-3 w-full flex-1 max-h-[33%] justify-around">
                    <fieldset id="processing-fieldset" class="w-full h-full flex gap-3">
                        <legend class="font-bold text-blue-600 pb-1">Processing ... </legend>
                        <div id="seaweed" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                        <div id="arango" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                        <div id="trained-with" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                        <div id="new" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                    </fieldset>
                </div>
                
                <div id="training" class="flex p-2 gap-3 w-full flex-1 max-h-[33%] justify-around">
                    <fieldset id="training-fieldset" class="w-full h-full flex gap-3">
                        <legend class="font-bold text-blue-600 pb-1">Training ...</legend>
                        <div id="model-convers" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                        <div id="model-meteo" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                        <div id="train" class="rounded-2xl shadow-md bg-white w-full h-full transform-all duration-300 hover:scale-102 hover:shadow-lg cursor-pointer"></div>
                    </fieldset>
                </div>
            </div>
            <div id="bloc-main-prediction" class="w-full h-full shadow-[1rem] rounded-[.7rem] p-2 hidden">
                <p>Prediction</p>
            </div>
        </div>
    `
}