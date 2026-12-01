import {notifManager} from "./components/features/features.js"

(function($) {
    $(document).ready(function() {
    function envoyerFormulaire(formId, route, methode, loader, alerte) {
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

            success: function(response) {
                if (response.success) {
                    notifManager(response.message, true)
                    alerte.html(response.message)
                    alerte.removeClass('hidden')
                    loader.addClass('hidden')
                    alerte.addClass('text-green-700 shadow-green-700 bg-green-200');
                    setTimeout(function () {
                        window.location.href = "/login"
                    }, 2500)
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

    $(document).on('submit', '#form-signup', function(event) {
        event.preventDefault();
        sessionStorage.clear()
        envoyerFormulaire('form-signup', '/inscription/submit', "POST", $('#form-signup #bloc-loader-signup #loader'), $('#form-signup #alerte-signup'));
    });

});
})(jQuery);

$('#spwd').change(function() {
    if ($(this).is(':checked')) {
        $('#pwd1').attr('type', 'text');
        $('#pwd2').attr('type', 'text');
    } else {
        $('#pwd1').attr('type', 'password');
        $('#pwd2').attr('type', 'password');
    }
});