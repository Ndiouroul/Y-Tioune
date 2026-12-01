import threading
import time
from file_from_flask_processing.handler.consumers.consumer_processing import ConsumerKafkaProcessing
from file_from_flask_processing.handler.producers.producer_processing import ProducerKafkaProcessing
from geonames_datas.handler.consumer_geonames_processing.consumer_geonames_processing import ConsumerGeonamesProcessing

if __name__ == "__main__":
    producer_kafka = ProducerKafkaProcessing()
    consumer = ConsumerKafkaProcessing()
    consumer_goenames_processing = ConsumerGeonamesProcessing()

    print("🎬 Démarrage du conteneur de processing Dash...")

    # 1. Lancement du Consumer dans un Thread dédié (arrière-plan)
    # On ajoute daemon=True pour qu'il s'arrête proprement si le main s'arrête
    consumer_thread_1 = threading.Thread(target=consumer.run_multi_topic_consumer_check_finished_torrent_downlodding, daemon=True).start()
    consumer_thread_2 = threading.Thread(target=consumer.run_topic_consumer_processing_text_file_from_flask, daemon=True).start()
    consumer_thread_3 = threading.Thread(target=consumer.run_topic_consumer_processing_video_file_from_flask, daemon=True).start()
    consumer_thread_4 = threading.Thread(target=consumer.run_topic_consumer_processed_text_pdf, daemon=True).start()
    consumer_thread_5 = threading.Thread(target=consumer_goenames_processing.run_topic_starting_geonames_data_processing, daemon=True).start()


    print("🧵 Threads Consumer démarrés.")

    time.sleep(60)

    try:

        # producer_kafka.send_kafka_event(
        #     topic="torrent-start-downloading",
        #     payload={"get_up": "starting"},
        #     key="test_init_starting"
        # )
        producer_kafka.send_kafka_event(
            topic="downloading-geonames-data-SN-complete",
            payload={},
            key="starting-processing_geinames"
        )
        print("main_ingestion atteint !")
    except Exception as e:
        print(f"⚠️ Échec de l'envoi du message de test initial : {e}")

    # 4. Blocage du thread principal (MainThread)
    # Sans cela, le script Python se terminerait immédiatement et le conteneur Docker crasherait avec un Status 0.
    print("🔄 Conteneur actif et à l'écoute des événements (Faire Ctrl+C pour quitter)...")
    try:
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\n🛑 Signal d'arrêt reçu...")
    finally:
        # 🔒 Sécurité Event Sourcing : On vide les buffers mémoire du producer avant de couper le conteneur
        producer_kafka.flush_kafka()
        print("🔌 Conteneur arrêté proprement. Bye!")