import os
import fitz  # PyMuPDF pour les fichiers PDF
from docx import Document


class WorkerProcessingFile:
    def __init__(self, producer):
        self.producer = producer

    def worker_processing_file(self, payload):
        """
        Reçoit le payload de téléchargement de SeaweedFS, détecte le type de fichier,
        extrait et convertit le contenu en texte brut pour l'entraînement.
        """
        # 1. Vérification du statut de téléchargement précédent
        if payload.get("status") == "Failed":
            print(f"⚠️ [Worker] Abandon du traitement, le téléchargement a échoué pour {payload.get('name')}")
            return payload

        file_path = payload.get("path")
        file_name = payload.get("name", "")

        if not file_path or not os.path.exists(file_path):
            payload["status"] = "Failed"
            payload["error"] = "Le fichier local n'existe pas ou le chemin est vide."
            return payload

        # On récupère l'extension en minuscules (ex: '.pdf', '.docx', '.txt')
        _, file_extension = os.path.splitext(file_name.lower())

        extracted_text = ""
        print(f"⚙️ [Worker] Traitement de '{file_name}' (Format détecté : {file_extension})...")

        try:
            # ==================== FORMAT 1 : TEXTE BRUT (.txt, .md, etc.) ====================
            if file_extension in [".txt", ".md", ".json", ".csv"]:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    extracted_text = f.read()

            # ==================== FORMAT 2 : PORTABLE DOCUMENT (.pdf) ====================
            elif file_extension == ".pdf":
                # On ouvre le PDF de manière optimisée avec PyMuPDF
                doc = fitz.open(file_path)
                text_pages = []
                for page in doc:
                    text_pages.append(page.get_text())
                extracted_text = "\n".join(text_pages)
                doc.close()

            # ==================== FORMAT 3 : MICROSOFT WORD (.docx) ====================
            elif file_extension == ".docx":
                doc = Document(file_path)
                # On extrait le texte de chaque paragraphe
                text_paragraphs = [paragraph.text for paragraph in doc.paragraphs]
                extracted_text = "\n".join(text_paragraphs)

            # ==================== FORMAT NON SUPPORTÉ ====================
            else:
                raise ValueError(f"Extension '{file_extension}' non supportée par l'extracteur.")

            # Nettoyage minimal du texte (retirer les espaces superflus)
            extracted_text = extracted_text.strip()

            if not extracted_text:
                raise ValueError(
                    "L'extraction s'est terminée avec succès mais aucun texte n'a été trouvé (fichier vide ou uniquement image/scanné).")

            print(f"✅ [Worker] Extraction réussie pour {file_name} ({len(extracted_text)} caractères extraits).")

            payload["status"] = "finished"
            payload["extracted_text"] = extracted_text
            self.producer.send_event_kafka("file_processed-to-text",payload)

        except Exception as e:
            print(f"❌ [Worker] Erreur d'extraction sur '{file_name}': {e}")
            payload["status"] = "Failed"
            payload["error"] = f"Erreur d'extraction: {str(e)}"
            payload["extracted_text"] = None

