from workers.worker_get_countries import WorkerScrappingCountriesData
from workers.worker_treatement_data_seaweed import WorkerTreatementDataSeaweed
from workers.worker_getting_data_meteo import WorkerGetDataMeteo
from workers.worker_cleaning_data_meteo import WorkerCleaningDataMeteo


class WorkerExecutor:
    def __init__(self):
        self.worker = WorkerScrappingCountriesData()

    def process_getting_countries(self, code):
        return self.worker.process_get_country_scraping(code)


class WorkerExecutorTreatementData:
    def __init__(self):
        self.worker = WorkerTreatementDataSeaweed()

    def process_treatement_countries(self, file, path):
        return self.worker.process_treatement_data_coutries(file, path)


class WorkerExecutorGettingDataMeteoCounty:
    def __init__(self):
        self.worker = WorkerGetDataMeteo()

    def process_getting_data_meteo_country(self, code, bbox, annee, month):
        return self.worker.download_africa_weather_to_csv(code, bbox, annee, month)


class workerCleaningDataMeteo:
    def __init__(self):
        self.worker = WorkerCleaningDataMeteo()

    def process_executor_cleaning_data_meteo(self, code, localite, file):
        return self.worker.process_cleaning_data_meteo(code, localite, file)