from file_data.domaine.ports.port_seaweed_processing_file import PortSeaweedProcessingFile
from file_from_flask_processing.domaine.ports.port_seaweed_processing import PortSeaweedProcessingFileFromFlask
from geonames_datas.domaine.ports.port_seaweed_goenames_processing import PortSeaweedGeonamesProcessing
from era5_datas.domaine.ports.port_seaweed_era5_processing import PortSeaweedEra5Processing
import os, io
import tempfile


class AdapterSeaweedProcessingFileFromFlask(PortSeaweedProcessingFileFromFlask):
    def __init__(self, client, executor):
        self.client = client
        self.executor = executor
        self.processed_file_bucket = "processed-data-text"

        self.download_dir = os.path.join(tempfile.gettempdir(), "buffering_memory_working")
        os.makedirs(self.download_dir, exist_ok=True)

    def process_getting_file_by_name(self, doc):
        """
        Récupère une vidéo depuis SeaweedFS, la télécharge localement sur le disque
        et retourne le dictionnaire attendu par le Worker contenant le 'path'.
        """
        # 1. Définir le chemin local où le fichier sera écrit
        local_file_path = os.path.join(self.download_dir, doc['name'])

        try:
            print(f"📥 [SeaweedFS] Téléchargement de l'objet '{doc['name']}' depuis le bucket '{doc['name']}'...")

            # 2. Utilisation de fget_object du SDK SeaweedFS pour télécharger directement sur le disque
            self.client.download_file(Bucket=doc['bucket'], Key=doc['name'], Filename=local_file_path)

            print(f"✅ [SeaweedFS] Téléchargement réussi. Fichier disponible localement : {local_file_path}")

            # 3. Retourner le format exact attendu par la liste de payload de ton Worker
            return local_file_path


        except Exception as e:
            print(f"❌ [SeaweedFS] Erreur lors de la récupération de l'objet '{doc['name']}': {e}")

            # En cas d'erreur, retourner un payload marqué en échec
            return None

    def clean_update_processed_file(self, doc):
        """
        Supprime définitivement le fichier/dossier traité du bucket SeaweedFS.
        """
        try:
            name = doc['name']
            bucket = doc['bucket']

            # Sécurité : Si le reste de ton architecture a sauvegardé les répertoires
            # sous forme de ZIP (comme vu précédemment), s'assurer que l'extension est correcte.
            # Si 'name' contient déjà l'extension (.zip, .mp4, etc.), cette ligne ne changera rien.
            object_name = name if (name.endswith('.zip') or '.' in name) else f"{name}.zip"

            print(f"🗑️ [SeaweedFS] Tentative de suppression de l'objet '{object_name}' du bucket '{bucket}'...")

            # Appel officiel au SDK SeaweedFS pour supprimer l'objet
            self.client.delete_object(Bucket=bucket, Key=object_name)

            print(f"✅ [SeaweedFS] Objet '{object_name}' supprimé avec succès.")
            return True

        except Exception as e:
            print(f"❌ [SeaweedFS] Erreur lors de la suppression de l'objet : {e}")
            return False


    def process_save_processed_text(self, doc):
        """
        Reçoit le payload du texte extrait, le convertit en fichier texte brut (.txt)
        et l'enregistre dans le bucket SeaweedFS 'processed-data-text'.
        """
        # 1. Vérification du statut du document
        if doc.get("status") != "done":
            print(f"⚠️ [SeaweedFS] Le document '{doc.get('name')}' a un statut en échec. Sauvegarde annulée.")
            return False

        name = doc.get("name")
        extracted_text = doc.get("file")

        if not name or not extracted_text:
            print("❌ [SeaweedFS] Nom du fichier ou contenu textuel manquant dans le document.")
            return False

        try:
            # 2. Préparer le nom de destination
            # On s'assure que le fichier aura bien l'extension .txt dans le bucket de destination
            base_name, _ = os.path.splitext(name)
            destination_object_name = f"{base_name}.txt"

            # 3. Convertir la chaîne de caractères (UTF-8) en flux d'octets en mémoire
            text_bytes = extracted_text.encode("utf-8")
            text_stream = io.BytesIO(text_bytes)
            text_length = len(text_bytes)

            print(
                f"📤 [SeaweedFS] Envoi de '{destination_object_name}' ({text_length} octets) vers le bucket '{self.processed_file_bucket}'...")

            # 4. Upload direct dans SeaweedFS
            self.client.put_object(Bucket=self.processed_file_bucket, Key=destination_object_name, Body=text_stream, ContentType="text/plain; charset=utf-8")

            print(
                f"✅ [SeaweedFS] Fichier sauvegardé avec succès dans le bucket '{self.processed_file_bucket}' sous le nom : {destination_object_name}")
            return True

        except Exception as e:
            print(f"❌ [SeaweedFS] Erreur lors de la sauvegarde du fichier traité : {e}")
            return False


class AdapterSeaweedProcessingFile(PortSeaweedProcessingFile):
    def __init__(self, client, executor):
        self.client = client
        self.executor = executor
        self.bucket_name = "file"
        self.download_dir = os.path.join(tempfile.gettempdir(), "buffering_memory_working")
        os.makedirs(self.download_dir, exist_ok=True)


    def process_getting_uploaded_file(self, name):

        local_file_path = os.path.join(self.download_dir, name)

        try:
            print(f"📥 [SeaweedFS] Téléchargement de l'objet '{name}' depuis le bucket '{self.bucket_name}'...")

            # 2. Utilisation de fget_object du SDK SeaweedFS pour télécharger directement sur le disque
            self.client.download_file(Bucket=self.bucket_name, Key=name, Filename=local_file_path)

            print(f"✅ [SeaweedFS] Téléchargement réussi. Fichier disponible localement : {local_file_path}")

            # 3. Retourner le format exact attendu par la liste de payload de ton Worker
            return {
                "name": name,
                "status": "Finished",
                "bucket": self.bucket_name,
                "path": local_file_path
            }

        except Exception as e:
            print(f"❌ [SeaweedFS] Erreur lors de la récupération de l'objet '{name}': {e}")

            # En cas d'erreur, retourner un payload marqué en échec
            return {
                "name": name,
                "status": "Failed",
                "error": f"Impossible de récupérer le fichier depuis SeaweedFS: {str(e)}",
                "path": None
            }

    def clean_processed_file(self, doc):
        """
        Supprime définitivement le fichier/dossier traité du bucket SeaweedFS.
        """
        try:
            name = doc['name']
            bucket = doc['bucket']

            # Sécurité : Si le reste de ton architecture a sauvegardé les répertoires
            # sous forme de ZIP (comme vu précédemment), s'assurer que l'extension est correcte.
            # Si 'name' contient déjà l'extension (.zip, .mp4, etc.), cette ligne ne changera rien.
            object_name = name if (name.endswith('.zip') or '.' in name) else f"{name}.zip"

            print(f"🗑️ [SeaweedFS] Tentative de suppression de l'objet '{object_name}' du bucket '{bucket}'...")

            # Appel officiel au SDK SeaweedFS pour supprimer l'objet
            self.client.delete_object(Bucket=bucket, Key=object_name)

            print(f"✅ [SeaweedFS] Objet '{object_name}' supprimé avec succès.")
            return True

        except Exception as e:
            print(f"❌ [SeaweedFS] Erreur lors de la suppression de l'objet : {e}")
            return False


class AdapterSeaweedGeonamesProcessing(PortSeaweedGeonamesProcessing):
    def __init__(self, client, executor):
        self.client = client
        self.executor = executor

    def process_getting_file(self, name, bucket):
        return self.executor.get_object_ingestion_layer(bucket, name, self.client)

    def process_cleaning_file(self, doc):
        pass


class AdapterSeaweedEra5Processing(PortSeaweedEra5Processing):
    def __init__(self, client, executor):
        self.client = client
        self.executor = executor

    def process_getting_era5_file(self, doc):
        try:
            print(f"📥 [SeaweedFS] Téléchargement de l'objet '{doc['name']}' depuis le bucket '{doc['bucket']}'...")

            return self.executor.get_object_ingestion_layer(doc['bucket'], doc['name'], self.client)

        except Exception as e:
            print(f"❌ [SeaweedFS] Erreur lors de la récupération de l'objet '{doc['name']}': {e}")


    def process_cleaning_era5_file(self, doc):
        return self.executor.remove_object_ingestion_layer(doc['bucket'], doc['name'], self.client)