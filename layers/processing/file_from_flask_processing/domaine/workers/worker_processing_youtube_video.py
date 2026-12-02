import os
import gc
import shutil
import zipfile
import tempfile
import torch
import whisperx


class WorkerProcessingYoutubeVideo:
    def __init__(self, producer):
        """
        Injection du producer et initialisation des modèles IA (une seule fois).
        """
        self.producer = producer

        # Configuration Matérielle IA
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.compute_type = "float16" if self.device == "cuda" else "float32"
        print(f"🤖 [IA Worker] Initialisation sur le matériel : {self.device.upper()}")

        # Pré-chargement WhisperX et Token Pyannote
        self.model_size = "small"
        self.model = whisperx.load_model(self.model_size, self.device, compute_type=self.compute_type)
        self.hf_token = os.getenv("HF_TOKEN")

        # Extensions vidéo supportées
        self.video_extensions = (".mp4", ".avi", ".mkv", ".mov", ".flv", ".webm", ".wav", ".mp3")

    def process_extracting_text_form_video(self, payload_list):
        """
        Prend en entrée un dictionnaire unique (ou une liste) venant de SeaweedFS.
        Explore le contenu (vidéo, dossier, ZIP), extrait les conversations,
        supprime les fichiers du disque et renvoie le texte final.
        """
        bucket = payload_list['bucket']
        # Sécurité : Si l'adaptateur envoie un dictionnaire unique, on le met dans une liste pour la boucle
        if isinstance(payload_list, dict):
            payload_list = [payload_list]

        processed_results = []

        for index, payload in enumerate(payload_list):
            root_path = payload.get("path")
            base_name = payload.get("name", f"Batch_{index}")

            if not root_path or not os.path.exists(root_path):
                print(f"❌ [IA Worker] Chemin introuvable : {root_path}")
                payload["status"] = "Failed"
                payload["error"] = "Chemin local introuvable"
                processed_results.append(payload)
                continue

            videos_to_process = []
            temp_dirs_to_clean = []

            try:
                # --- ÉTAPE 1 : EXPLORATION ET RÉCUPÉRATION DE TOUTES LES VIDÉOS ---

                # Cas A : C'est un REPERTOIRE complet
                if os.path.isdir(root_path):
                    print(f"📁 [IA Worker] Analyse du répertoire : {root_path}")
                    for root, _, files in os.walk(root_path):
                        for file in files:
                            if file.lower().endswith(self.video_extensions):
                                videos_to_process.append(os.path.join(root, file))

                # Cas B : C'est une archive ZIP
                elif zipfile.is_zipfile(root_path):
                    print(f"📦 [IA Worker] Détection d'une archive ZIP. Extraction...")
                    extract_dir = os.path.join(tempfile.gettempdir(), f"extracted_{base_name}_{index}")
                    os.makedirs(extract_dir, exist_ok=True)
                    temp_dirs_to_clean.append(extract_dir)

                    with zipfile.ZipFile(root_path, 'r') as zip_ref:
                        zip_ref.extractall(extract_dir)

                    for root, _, files in os.walk(extract_dir):
                        for file in files:
                            if file.lower().endswith(self.video_extensions):
                                videos_to_process.append(os.path.join(root, file))

                # Cas C : C'est une VIDÉO SIMPLE
                elif root_path.lower().endswith(self.video_extensions):
                    print(f"📄 [IA Worker] Détection d'un fichier vidéo unique.")
                    videos_to_process.append(root_path)

                else:
                    print(f"⚠️ [IA Worker] Format non supporté : {root_path}")
                    payload["status"] = "Failed"
                    payload["error"] = "Format de fichier non supporté"
                    processed_results.append(payload)
                    continue

                # --- ÉTAPE 2 : TRAITEMENT DE TOUTES LES VIDÉOS TROUVÉES ---
                print(f"🎬 [IA Worker] {len(videos_to_process)} vidéo(s) à transcrire pour {base_name}")

                transcripts_bundle = []
                for v_path in videos_to_process:
                    v_name = os.path.basename(v_path)
                    print(f"🎙️ [IA Worker] Transcription de : {v_name}")

                    # Extraction WhisperX
                    audio = whisperx.load_audio(v_path)
                    result = self.model.transcribe(audio, batch_size=16)

                    # Alignement
                    model_a, metadata = whisperx.load_align_model(language_code=result["language"], device=self.device)
                    result = whisperx.align(result["segments"], model_a, metadata, audio, self.device,
                                            return_char_alignments=False)
                    del model_a
                    self._clean_memory()

                    # Diarisation (Locuteurs)
                    if self.hf_token:
                        diarize_model = whisperx.DiarizationPipeline(use_auth_token=self.hf_token, device=self.device)
                        diarize_segments = diarize_model(audio)
                        result = whisperx.assign_word_speakers(diarize_segments, result)
                        del diarize_model
                        self._clean_memory()

                    # Structuration du texte
                    formatted_transcript = []
                    for segment in result["segments"]:
                        formatted_transcript.append({
                            "speaker": segment.get("speaker", "INCONNU"),
                            "start": segment.get("start", 0.0),
                            "end": segment.get("end", 0.0),
                            "text": segment.get("text", "").strip()
                        })

                    transcripts_bundle.append({
                        "video_name": v_name,
                        "language": result.get("language", "unknown"),
                        "conversation": formatted_transcript
                    })

                # --- ÉTAPE 3 : MISE À JOUR DU PAYLOAD ---
                payload["transcripts"] = transcripts_bundle
                payload["status"] = "Finished"
                payload['bucket'] = bucket
                processed_results.append(payload)

            except Exception as e:
                print(f"❌ [IA Worker] Erreur pendant le traitement de {base_name}: {e}")
                payload["status"] = "Failed"
                payload["error"] = str(e)
                processed_results.append(payload)

            finally:
                # --- ÉTAPE 4 : NETTOYAGE ABSOLU DU DISQUE LOCAL ---
                print(f"🧹 [IA Worker] Nettoyage des fichiers temporaires pour : {base_name}")

                # 1. Suppression du fichier ou dossier initial téléchargé depuis SeaweedFS
                if root_path and os.path.exists(root_path):
                    try:
                        if os.path.isdir(root_path):
                            shutil.rmtree(root_path)
                        else:
                            os.remove(root_path)
                        print(f"🗑️ [IA Worker] Source locale supprimée : {root_path}")
                    except Exception as clean_err:
                        print(f"⚠️ Impossible de supprimer la source : {clean_err}")

                # 2. Suppression des résidus d'extraction ZIP si applicables
                for t_dir in temp_dirs_to_clean:
                    if os.path.exists(t_dir):
                        shutil.rmtree(t_dir)

                self._clean_memory()

        # --- ÉTAPE 5 : UNIQUE ENVOI KAFKA FINALE (Contient le texte, disque lavé) ---
        if processed_results:
            print(f"🚀 [IA Worker] Envoi du payload de conversation final au Topic.")
            self.producer.send_event_kafka("file_processed_text_converssasion", {"results": processed_results})

        return processed_results


    def _clean_memory(self):
        """Force la libération de la RAM et VRAM GPU"""
        if self.device == "cuda":
            torch.cuda.empty_cache()
        gc.collect()