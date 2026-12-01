import io
import zipfile
import xarray as xr
import pandas as pd


class WorkerERA5Processing:
    def __init__(self):
        pass

    def worker_era5_processing(self, localities: list[dict], file_era5_selected: bytes) -> list[dict]:
        """
        Extrait le fichier ERA5 et ajoute le tableau des séries météo horaires
        dans le dictionnaire de chaque localité pour insertion/mise à jour dans ArangoDB.

        :param localities: Liste de dictionnaires des localités (avec '_key', 'latitude', 'longitude'...)
        :param file_era5_selected: Fichier ZIP binaire contenant le fichier ERA5 (.nc ou .grib)
        :return: Liste de dictionnaires mis à jour prête pour ArangoDB
        """
        if not localities:
            print("⚠️ Aucune localité fournie.")
            return []

        # 1. Extraction du fichier NetCDF / GRIB du ZIP ERA5 en mémoire
        with zipfile.ZipFile(io.BytesIO(file_era5_selected)) as zip_file:
            era5_files = [
                f for f in zip_file.namelist()
                if f.endswith('.nc') or f.endswith('.grib') or f.endswith('.nc4')
            ]
            if not era5_files:
                raise FileNotFoundError("Aucun fichier NetCDF (.nc) ou GRIB (.grib) trouvé dans le ZIP ERA5.")

            raw_era5_bytes = zip_file.read(era5_files[0])

        # 2. Ouverture du Dataset ERA5 avec Xarray
        # Auto-détection de l'engine (h5netcdf ou netcdf4)
        engine = 'h5netcdf' if raw_era5_bytes.startswith(b'\x89HDF') else 'netcdf4'
        ds = xr.open_dataset(io.BytesIO(raw_era5_bytes), engine=engine)

        # Identification dynamique des noms de coordonnées
        lat_key = 'latitude' if 'latitude' in ds.coords else 'lat'
        lon_key = 'longitude' if 'longitude' in ds.coords else 'lon'
        time_key = 'valid_time' if 'valid_time' in ds.coords else 'time'

        # 3. Récupération des latitudes et longitudes de toutes les localités
        lats = [loc['latitude'] for loc in localities]
        lons = [loc['longitude'] for loc in localities]

        # Sélection vectorisée ultra-rapide (méthode nearest) pour toutes les localités
        ds_selected = ds.sel({
            lat_key: xr.DataArray(lats, dims="point"),
            lon_key: xr.DataArray(lons, dims="point")
        }, method="nearest")

        updated_localities = []

        # 4. Parcours et mise à jour de chaque document localité
        for idx, loc in enumerate(localities):
            # Copie du dictionnaire de la localité pour ne pas altérer l'original
            updated_loc = dict(loc)

            # Extraction du sous-dataset pour cette localité spécifique
            ds_loc = ds_selected.isel(point=idx)
            df_loc = ds_loc.to_dataframe().reset_index()

            # Horodatages au format ISO 8601 UTC
            timestamps = pd.to_datetime(df_loc[time_key]).dt.strftime('%Y-%m-%dT%H:%M:%SZ').tolist()

            # Noms des variables météo présentes dans le fichier ERA5 (ex: t2m, tp, u10, v10, r, etc.)
            weather_vars = list(ds.data_vars.keys())

            # Construction des données horaires sur tout le mois
            hourly_weather = []
            for t_idx, t_str in enumerate(timestamps):
                weather_entry = {"time": t_str}
                for var in weather_vars:
                    val = df_loc[var].iloc[t_idx]
                    weather_entry[var] = float(val) if pd.notna(val) else None

                hourly_weather.append(weather_entry)

            # Mise à jour de la clé météo dans le dictionnaire de la localité
            updated_loc["hourly_weather"] = hourly_weather

            # Optionnel : Ajout d'une clé de métadonnées
            updated_loc["weather_updated_at"] = pd.Timestamp.now().strftime('%Y-%m-%dT%H:%M:%SZ')

            updated_localities.append(updated_loc)

        ds.close()

        print(f"✅ [ERA5 Processing] {len(updated_localities)} localités mises à jour avec leurs données météo du mois.")
        return updated_localities