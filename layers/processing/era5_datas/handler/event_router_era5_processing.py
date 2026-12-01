
from era5_datas.handler.wrapper_era5_processing.wrapper_era5_processing import WrapperERA5Processing


class EventRouterEventEra5Processing:
    def __init__(self):
        self.wrapper = WrapperERA5Processing()


    def router_event_kafka(self, topic, payload):
        print(topic)
        if topic == "download-era5-meteo-datas-year-completed":
            wrapper_output = self.wrapper.init_processing_era5()
            wrapper_output.service_era5_processing()
