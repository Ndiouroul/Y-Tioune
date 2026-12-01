/**
 * Détecte automatiquement l'input file lié au paragraphe et met à jour son statut.
 * @param {string|jQuery} conteneur - L'ID ou sélecteur du bloc principal (ex: '#bloc_main')
 * @param {string} statusId - L'ID exact du paragraphe <p> (ex: '#status-text')
 */
export const gererStatutFichierUnique = (conteneur, statusId) => {
    const $zone = $(conteneur);
    const $inputFile = $zone.find('input[type="file"]');

    // On pose l'écouteur d'événement 'change'
    $inputFile.off('change').on('change', function() {
        const fichiers = this.files;
        const nombreFichiers = fichiers.length;

        // 🚀 LA CORRECTION : On récupère l'élément du DOM au moment précis du changement
        const $statusElement = $zone.find(statusId);

        if (nombreFichiers === 0) {
            $statusElement
                .text("Aucun fichier ajoute !!")
                .removeClass("text-green-600 font-bold")
                .addClass("font-medium");
        } else if (nombreFichiers === 1) {
            $statusElement
                .text("1 fichier ajoute")
                .addClass("text-green-600 font-bold");
        } else {
            $statusElement
                .text(`${nombreFichiers} fichiers ajoutes`)
                .addClass("text-green-600 font-bold");
        }
    });
};
