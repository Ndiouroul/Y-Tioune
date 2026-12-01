export const new_data_converse_form = (bloc, count = 0) => {
    bloc.innerHTML = "";

    const formId = "form-upload-converse";

    // Ajout d'une bannière d'info stylée au-dessus du formulaire
    let formu = `
        <div class="flex flex-col gap-4 p-10">
            <div class="flex items-center justify-between bg-blue-600/10 border border-blue-600/20 p-4 rounded-xl">
                <div class="flex items-center gap-3">
                    <i class="fa-solid fa-folder-open text-blue-400"></i>
                    <span class="text-slate-300 font-medium">Fichiers déjà disponibles</span>
                </div>
                <span class="bg-blue-600 text-white px-3 py-1 rounded-full text-sm font-bold shadow-lg shadow-blue-900/20">
                    ${count}
                </span>
            </div>

            <div class="p-6 bg-slate-900 rounded-2xl border border-slate-800 shadow-xl">
                <h3 class="text-white font-bold mb-4 flex items-center gap-2">
                    <i class="fa-solid fa-plus-circle text-xs text-blue-500"></i>
                    Nouvel import
                </h3>
                <form id="form-upload-converse" class="flex flex-col gap-4">
                    <label class="flex flex-col items-center justify-center w-full h-32 border-2 border-dashed border-slate-700 rounded-xl cursor-pointer hover:bg-slate-800 transition-all group">
                        <div class="flex flex-col items-center justify-center pt-5 pb-6">
                            <i class="fa-solid fa-file-pdf text-slate-500 group-hover:text-blue-400 text-2xl mb-2 transition-colors"></i>
                            <p class="text-sm text-slate-400">Cliquez pour ajouter un PDF, TXT ou PNG</p>
                        </div>
                        <input type="file" multiple id="file-input" name="file-converse" class="hidden" accept=".pdf,.txt" />
                    </label>
                    <div id="bloc-loader-converse" class="top-3 flex w-full h-0 flex items-center justify-center relative">
                        <span id="loader" class="hidden absolute inset-0 flex items-center justify-center transition-all duration-300">
                            <span class="w-8 h-8 border-4 border-white border-dashed rounded-full animate-spin"></span>
                        </span>

                        <p id="alerte-converse" class="hidden text-[13px] text-sm text-center font-bold italic px-7 py-1 rounded-full shadow-sm animate-pulse border border-red-100">
                        </p>
                    </div>

                    <button type="submit" class="bg-blue-600 hover:bg-blue-500 text-white font-bold py-2 rounded-lg transition-all active:scale-95 flex items-center justify-center gap-2">
                        <i class="fa-solid fa-paper-plane text-xs"></i> Envoyer
                    </button>
                </form>
            </div>
        </div>
    `;

    bloc.innerHTML = formu;

}
