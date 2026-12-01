import {new_data_converse_form} from "../components/ui/add_data_converse.js";
import{notifManager, envoyerFormulaire} from "../components/features/features.js"
import {bloc_etat, bloc_data, bloc_entrainement, bloc_ingestion, bloc_meteo, bloc_model, bloc_processing} from "../components/ui/dashboard.js";
import {gererStatutFichierUnique} from "../components/features/dashboard.js";

const socket = io("http://localhost:5000", {
    transports: ["websocket", "polling"]
});
let index_action = 0

socket.on("connect", () => {
    console.log("🟢 Connected to server");
});

socket.on("disconnect", () => {
    console.log("🔴 Disconnected");
});

socket.on("back-working-events-tracking", (data) => {
    console.log("data:", JSON.stringify(data));
    if (data['source'] === 'geonames'){
        actionProgressBarGeonames(data)
    }else{
        console.log("Nada")
    }
});


function actionProgressBarGeonames(value) {
    const container = $('#ingestion-fieldset #geonames')
    const cdc = container.find("#count-downloaded-country")
    const tdc = container.find("#text-downloaded-country")
    const bdc = container.find("#body-geonames")
    if (value['counter'] > 1){
        cdc.text(value['counter'])
        tdc.text("pays téléchargés")
    }else{
        cdc.text(value['counter'])
        tdc.text("pays téléchargé")
    }
    let bloc = `
        <div class="flex flex-col w-full h-auto p-2">
            <p><span class="text-blue-600 font-bold">${value['done']}</span></p>
            
       </div>
    `
    bdc.prepend(bloc)
    index_action ++;
}



let option_ingestion = $('#ingestion')
let option_entrainement = $('#entrainement')
let option_models = $('#models')
let option_datas = $('#datas')
let option_meteo = $('#meteo')
let option_processing = $('#processing')
let option_etat = $('#etat')
let bloc_main = $('#bloc-main')

// main_converse.on('click', ()=>{
//     new_data_converse_form(bloc_dashboard[0])
//     const $form = $('#form-upload-converse');
//
//     $form.on('submit', function(e) {
//         e.preventDefault();
//         if (typeof envoyerFormulaire === "function") {
//             alert("teste")
//             envoyerFormulaire(
//                 "form-upload-converse",
//                 '/converse-model',
//                 'POST',
//                 $('#form-upload-converse #bloc-loader-converse #loader'),
//                 $('#form-upload-converse #bloc-loader-converse #alerte-converse')
//             );
//         }else{
//             alert("Formulaire non detecte")
//         }
//     });
// })

bloc_meteo(bloc_main[0])
option_ingestion.on('click',  ()=>{
    bloc_ingestion(bloc_main[0])
    gererStatutFichierUnique("#bloc-form-text", "#status-text")
    gererStatutFichierUnique("#bloc-form-pdf", "#status-pdf")
    gererStatutFichierUnique("#bloc-form-video", "#status-video")
    gererStatutFichierUnique("#bloc-form-youtube", "#status-youtube")
    gererStatutFichierUnique("#bloc-form-magnet", "#status-magnet")
    const form_text = $("#form-ingestion-text")
    const form_pdf = $("#form-ingestion-pdf")
    const form_video = $("#form-ingestion-video")
    const form_youtube = $("#form-ingestion-youtube")
    const form_magnet = $("#form-ingestion-magnet")
    const form_scraper = $("#form-ingestion-scraper")
    form_text.on('submit', (e)=>{
        e.preventDefault()
        envoyerFormulaire("form-ingestion-text", "/ingestion", "POST", $("#bloc-loader-text #loader"), $("#alerte-text"))
    })
    form_pdf.on('submit', (e)=>{
        e.preventDefault()
        envoyerFormulaire("form-ingestion-pdf", "/ingestion", "POST", $("#bloc-loader-pdf #loader"), $("#alerte-pdf"))
    })
    form_video.on('submit', (e)=>{
        e.preventDefault()
        envoyerFormulaire("form-ingestion-video", "/ingestion", "POST", $("#bloc-loader-video #loader"), $("#alerte-video"))
    })
    form_youtube.on('submit', (e)=>{
        e.preventDefault()
        envoyerFormulaire("form-ingestion-youtube", "/ingestion", "POST", $("#bloc-loader-youtube #loader"), $("#alerte-youtube"))
    })
    form_magnet.on('submit', (e)=>{
        e.preventDefault()
        envoyerFormulaire("form-ingestion-magnet", "/ingestion", "POST", $("#bloc-loader-magnet #loader"), $("#alerte-magnet"))
    })
    form_scraper.on('submit', (e)=>{
        e.preventDefault()
        envoyerFormulaire("form-ingestion-scraper", "/ingestion", "POST", $("#bloc-loader-scraper #loader"), $("#alerte-scraper"))
    })

})
option_entrainement.on('click',  ()=>{
    bloc_entrainement(bloc_main[0])
})
option_models.on('click',  ()=>{
    bloc_model(bloc_main[0])
})
option_datas.on('click',  ()=>{
    bloc_data(bloc_main[0])
})
option_meteo.on('click',  ()=>{
    bloc_meteo(bloc_main[0])
})
option_processing.on('click',  ()=>{
    bloc_processing(bloc_main[0])
})
option_etat.on('click',  ()=>{
    bloc_etat(bloc_main[0])
})


