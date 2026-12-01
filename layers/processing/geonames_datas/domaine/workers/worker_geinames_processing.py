import io
import zipfile


class WorkerGeonamesProcessing:
    def __init__(self, min_population: int = 0):
        self.min_population = min_population

    def worker_geonames_processing(self, data: bytes) -> list[dict]:
        try:
            print("Début du traitement GeoNames...")
            localities = []

            with zipfile.ZipFile(io.BytesIO(data)) as zip_file:
                # 1. Cibler spécifiquement 'SN.txt' (ou le premier .txt qui n'est PAS readme.txt)
                target_file = None
                for name in zip_file.namelist():
                    if name.endswith('SN.txt'):
                        target_file = name
                        break
                    elif name.endswith('.txt') and 'readme' not in name.lower():
                        target_file = name

                if not target_file:
                    print("❌ Fichier SN.txt non trouvé dans le ZIP.")
                    return []

                print(f"Extraction à partir de : {target_file}")

                # 2. Lecture du fichier SN.txt
                with zip_file.open(target_file) as file:
                    for line in file:
                        decoded_line = line.decode('utf-8', errors='ignore').strip()
                        if not decoded_line:
                            continue

                        columns = decoded_line.split('\t')

                        # Vérification du nombre minimum de colonnes
                        if len(columns) < 15:
                            continue

                        # Colonne 6 : feature_class ('P' = lieu habité / ville / village)
                        feature_class = columns[6].strip()

                        # On extrait uniquement les lieux habités (villes, villages, communes)
                        if feature_class == 'P':
                            geonameid = columns[0].strip()
                            name = columns[1].strip()
                            lat_str = columns[4].strip()
                            lon_str = columns[5].strip()
                            feature_code = columns[7].strip()  # PPL, PPLA, PPLC, etc.

                            # Population (colonne 14)
                            try:
                                pop = int(columns[14].strip())
                            except ValueError:
                                pop = 0

                            if lat_str and lon_str:
                                try:
                                    lat = float(lat_str)
                                    lon = float(lon_str)

                                    localities.append({
                                        "_key": geonameid,
                                        "geonameid": geonameid,
                                        "name": name,
                                        "latitude": lat,
                                        "longitude": lon,
                                        "population": pop,
                                        "feature_code": feature_code,
                                        "admin1_code": columns[10].strip() if len(columns) > 10 else None  # Code région
                                    })
                                except ValueError:
                                    continue

            print(f"✅ {len(localities)} localités du Sénégal extraites avec succès !")
            return localities

        except Exception as e:
            print(f"❌ Erreur processing GeoNames: {e}")
            return []