from exceptions.exceptions import DomainException
import re


class Admin:
    def __init__(self, nom, prenom, email, pseudo, pwd1, pwd2, role='admin'):
        self.nom = nom.strip()
        self.prenom = prenom.strip()
        self.email = email.strip()
        self.pseudo = pseudo.strip()
        self.pwd1 = pwd1.strip()
        self.pwd2 = pwd2.strip()
        self.role = role

    def valider(self):
        self._valider_nom()
        self._valider_prenom()
        self._valider_email()
        self._valider_pseudo()
        self._valider_password()
        return True

    def _valider_nom(self):
        if not self.nom:
            raise DomainException("Le champ nom est obligatoire")

    def _valider_prenom(self):
        if not self.prenom:
            raise DomainException("Le prénom est obligatoire")

    def _valider_email(self):
        regex_email = r'^[\w\.-]+@[\w\.-]+\.\w+$'

        if not self.email:
            raise DomainException("Une adresse mail est obligatoire.")

        if not re.match(regex_email, self.email):
            raise DomainException("Adresse mail invalide.")

    def _valider_pseudo(self):
        if not self.pseudo:
            raise DomainException("Un pseudo est requis")

        if len(self.pseudo) < 5:
            raise DomainException("Le pseudo doit contenir au moins 5 caractères")

    def _valider_password(self):
        regex_password = r'^(?=.*[a-z])(?=.*[A-Z]).{7,}$'

        if not self.pwd1 or not self.pwd2:
            raise DomainException("Le mot de passe est obligatoire")

        if self.pwd1 != self.pwd2:
            raise DomainException("Les mots de passe ne correspondent pas")

        if not re.match(regex_password, self.pwd1):
            raise DomainException(
                "Mot de passe invalide : minimum 7 caractères requis, avec au moins "
                "une majuscule (A-Z) et une minuscule (a-z).")