document.addEventListener('DOMContentLoaded', () => {
    const btnPdf = document.getElementById('btn-pdf');

    if (btnPdf) {
        btnPdf.addEventListener('click', () => {
            window.print();
        });
    }
});

document.addEventListener('DOMContentLoaded', () => {
    const btnPdf2 = document.getElementById('btn-salade-pdf');

    if (btnPdf2) {
        btnPdf2.addEventListener('click', () => {
            window.print();
        });
    }
});

document.addEventListener('DOMContentLoaded', () => {
    const btnPdf2 = document.getElementById('btn-amuse-pdf');

    if (btnPdf2) {
        btnPdf2.addEventListener('click', () => {
            window.print();
        });
    }
});