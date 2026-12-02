import os
import re
import unicodedata
import fitz  # PyMuPDF (à ajouter dans requirements.txt)


class WorkerProcessing_text_file_text_pdf:
    def __init__(self, producer):
        self.producer = producer
        self.dir_processed_file = "/app/processed_files"

    def _clean_text_for_llm(self, text):
        """
        Nettoie le texte brut pour le rendre optimal pour l'entraînement d'un LLM :
        - Normalise les caractères Unicode (accents, ligatures, etc.)
        - Remplace les sauts de page et sauts de ligne multiples par un seul saut de ligne
        - Remplace les espaces multiples ou tabulations par un seul espace
        - Supprime les caractères de contrôle non imprimables
        """
        if not text:
            return ""

        # 1. Normalisation Unicode NFKC (standardise les caractères équivalents)
        text = unicodedata.normalize("NFKC", text)

        # 2. Remplacer les sauts de ligne ou retours chariot multiples par un seul saut de ligne (\n)
        text = re.sub(r'[\r\n]+', '\n', text)

        # 3. Remplacer les tabulations et les espaces consécutifs par un seul espace
        text = re.sub(r'[ \t]+', ' ', text)

        # 4. Supprimer les caractères de contrôle bizarres (non imprimables)
        # On ne garde que les caractères normaux, les espaces, tabulations et sauts de ligne
        text = "".join(
            ch for ch in text
            if unicodedata.category(ch)[0] != "C" or ch in "\n\t"
        )

        return text.strip()

    def worker_processing_text_file_text_pdf(self, payload):
        """
        Détecte le format, extrait le texte, le nettoie pour l'entraînement LLM,
        l'envoie via le producer et nettoie le fichier local.
        """
        for load in payload:
            file_path = load.get("path")
            file_name = load.get("name", "document_sans_nom")
            bucket = load.get("bucket")
            name_seaweed = load.get("name_seaweed")

            # Sécurité si le téléchargement SeaweedFS avait déjà échoué
            if load.get("status") == "Failed" or not file_path or not os.path.exists(file_path):
                print(f"❌ [Worker] Fichier introuvable ou statut en échec pour : {file_name}")
                return

            extracted_text = ""
            _, ext = os.path.splitext(file_path.lower())

            try:
                # --- ÉTAPE 1 : EXTRACTION DU TEXTE SELON LE FORMAT ---
                if ext == ".pdf":
                    print(f"📄 [Worker] Extraction PDF en cours : {file_name}")
                    doc = fitz.open(file_path)
                    pages_text = []
                    for page in doc:
                        pages_text.append(page.get_text())
                    extracted_text = "\n".join(pages_text)
                    doc.close()
                else:
                    # Sinon, on traite par défaut comme du texte brut (.txt, .md, .csv, etc.)
                    print(f"📝 [Worker] Lecture du fichier texte brut : {file_name}")
                    # errors="ignore" évite les plantages si le fichier texte contient des caractères mal encodés
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        extracted_text = f.read()

                # --- ÉTAPE 2 : NETTOYAGE INTENSIF POUR LLM ---
                cleaned_text = self._clean_text_for_llm(extracted_text)

                if not cleaned_text:
                    print("Le texte extrait est vide après nettoyage.")

                # --- ÉTAPE 3 : PRÉPARATION ET ENVOI DU PAYLOAD ---
                file_path = os.path.join(self.dir_processed_file, file_name)
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(cleaned_text)

                file_texte_payload = {
                    "name": file_name,
                    "name_seaweed": name_seaweed,
                    "bucket": bucket,
                    "status": "done",
                    "path": file_path
                }

                print(f"🚀 [Worker] Envoi du texte de '{file_name}' ({len(cleaned_text)} caractères) au Producer.")

                # Utilisation de la méthode d'envoi (adapte le nom de la méthode selon ton producer Kafka)
                self.producer.send_kafka_event("this-is-text-proccessed-to-train", file_texte_payload)

            except Exception as e:
                print(f"❌ [Worker] Erreur durant le traitement de '{file_name}': {e}")

                error_payload = {
                    "name": file_name,
                    "bucket": bucket,
                    "status": "Failed",
                    "error": str(e)
                }
                self.producer.send_kafka_event("this-is-texte-proccessed-to-train-error", error_payload)

