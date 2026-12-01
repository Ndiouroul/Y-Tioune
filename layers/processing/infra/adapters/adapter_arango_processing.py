from file_from_flask_processing.domaine.ports.port_arango_processing import PortArangoProcessing
from geonames_datas.domaine.ports.port_arango_geonames_processing import PortArangoGeonamesProcessing
from era5_datas.domaine.ports.port_arango_era5_processing import PortArangoEra5Processing


class AdapterArangoProcessing(PortArangoProcessing):
    def __init__(self, conn_no, executor):
        self.conn_no = conn_no
        self.executor = executor

    def process_saving_conversation(self, doc):
        """
        Fusionne les données du traitement et insère un document unique
        dans la collection 'conversations' via l'executor.
        """
        try:
            # 1. Extraction et structuration des informations
            batch_name = doc.get('name', 'Sans nom')
            bucket_origin = doc.get('bucket', 'Inconnu')
            status = doc.get('status', 'Finished')

            all_transcripts = []
            for transcript in doc.get('transcripts', []):
                all_transcripts.append({
                    "video_name": transcript.get("video_name"),
                    "language": transcript.get("language", "unknown"),
                    "conversation": transcript.get("conversation", [])
                })

            # 2. Préparation du dictionnaire contenant les données à insérer
            arango_document = {
                "batch_name": batch_name,
                "bucket_origin": bucket_origin,
                "status": status,
                "videos_count": len(all_transcripts),
                "transcripts": all_transcripts
            }

            query = "INSERT @document INTO conversations"

            params = {"document": arango_document}

            return self.executor.fetch(query, params, self.conn_no)

        except Exception as e:
            print(f"❌ [ArangoDB] Erreur lors de la sauvegarde de la conversation : {e}")
            return False

class AdapterArangoGeonamesProcessing(PortArangoGeonamesProcessing):
    def __init__(self, conn_no, executor):
        self.conn_no = conn_no
        self.executor = executor
        self.collection = 'localities'

    def process_save_localities(self, doc):
        query = "INSERT @document INTO localities"

        for document in doc:
            params = {"document": document}
            self.executor.fetch(query, params, self.conn_no)
        return True

class AdapterArangoEra5Processing(PortArangoEra5Processing):
    def __init__(self, conn_no, executor):
        self.conn_no = conn_no
        self.executor = executor

    def process_getting_localities(self):
        query = "FOR doc IN localities RETURN doc"
        params = {}

        return self.executor.fetch_all(query, params, self.conn_no)


    def process_update_localities_data_meteo(self, doc):
        query = """
            FOR d IN (IS_ARRAY(@doc) ? @doc : [@doc])
                UPDATE d IN localities
                RETURN NEW
            """
        params={'doc': doc}

        return self.executor.fetch(query, params, self.conn_no)