import re
from exceptions.exceptions import DomainException


class Shhop:
    def __init__(self, nom, telephone, adresse, logo, categorie, email):
        self.nom = nom.strip()
        self.telephone = telephone.strip()
        self.logo = logo.strip()
        self.categorie = categorie.strip()
        self.adresse = adresse.strip()
        self.email = email.strip()

    def valider(self):
        self._valider_nom()
        self._valider_email()
        self._valider_telephone()
        self._valider_adresse()
        self._valider_categorie()
        self._valider_logo()
        return True

    def _valider_nom(self):
        if not self.nom:
            raise DomainException("Un nom est requis pour la boutique.")

    def _valider_email(self):
        regex_email = r'^[\w\.-]+@[\w\.-]+\.\w+$'

        if not self.email:
            raise DomainException("Une adresse mail est obligatoire.")

        if not re.match(regex_email, self.email):
            raise DomainException("Adresse mail invalide.")

    def _valider_telephone(self):
        regex_telphone = r'^(77|78|75|76|70|71)[0-9]{7}$'

        if not self.telephone:
            raise DomainException("Un numéro de téléphone est obligatoire.")

        if not re.match(regex_telphone, self.telephone):
            raise DomainException("Numéro de téléphone invalide.")

    def _valider_adresse(self):
        if not self.adresse:
            raise DomainException("Une adresse est obligatoire.")

        if len(self.adresse) < 10:
            raise DomainException("Adresse trop courte.")

    def _valider_categorie(self):
        if not self.categorie:
            raise DomainException("Une catégorie est obligatoire.")

        if self.categorie not in ['direct', 'usinage']:
            raise DomainException("Catégorie invalide.")

    def _valider_logo(self):
        regex_logo = r'^.+\.(png|jpg|jpeg|svg|webp)$'

        if not self.logo:
            raise DomainException("Un logo est obligatoire.")

        if not re.match(regex_logo, self.logo.lower()):
            raise DomainException("Format de logo invalide.")