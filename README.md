# Y-THIOUNE
## README — Spécifications fonctionnelles, métier et techniques

**Version :** 1.0  
**Statut :** Spécification de référence  
**Projet :** Plateforme intégrée de commercialisation, d'approvisionnement, de distribution et de gestion financière  
**Zone de lancement :** Sénégal  
**Langue principale :** Français

---

# 1. Présentation générale

## 1.1. Vision du projet

Y-Thioune est une plateforme de commercialisation et de distribution de produits alimentaires reposant sur une organisation territoriale, un réseau de points de distribution, des commerçants partenaires et une infrastructure numérique centralisée.

La plateforme doit permettre à une entreprise de gérer l'ensemble de ses activités commerciales et financières depuis un système unifié :

- Approvisionnement auprès des fournisseurs.
- Création et gestion du catalogue de produits.
- Gestion des conditionnements et des unités de mesure.
- Facturation des achats.
- Gestion des stocks centraux et délégués.
- Commercialisation auprès des particuliers.
- Approvisionnement des restaurants et commerçants revendeurs.
- Gestion des points de distribution.
- Gestion des ventes réalisées dans les espaces de vente.
- Gestion des paiements et des règlements.
- Gestion des crédits et des marchandises consignées.
- Gestion des agents et des responsables territoriaux.
- Comptabilité générale et valorisation financière de l'entreprise.
- Suivi des opérations en temps réel.
- Production de rapports financiers, commerciaux et logistiques.

Y-Thioune ne doit donc pas être conçu comme une simple boutique en ligne. Il doit constituer un système de gestion commerciale et logistique capable de suivre la circulation des produits, de l'argent et des responsabilités depuis leur origine jusqu'à leur destination finale.

## 1.2. Principes fondamentaux

L'architecture fonctionnelle doit respecter les principes suivants :

1. Toute marchandise entrée dans le système doit avoir une origine identifiable.
2. Toute marchandise déplacée doit générer un mouvement de stock.
3. Toute vente doit être enregistrée.
4. Toute entrée ou sortie d'argent doit être justifiée et affectée à une opération.
5. Toute dette doit être associée à un acteur, une origine et une échéance.
6. Toute opération financière doit être historisée.
7. Toute modification importante doit être traçable.
8. Les stocks centraux, les stocks des points de distribution et les stocks des commerçants doivent être distingués.
9. Les catégories commerciales doivent être séparées des rôles organisationnels.
10. La comptabilité doit être alimentée automatiquement par les événements métier.
11. Les opérations sensibles doivent être soumises à des autorisations adaptées au rôle de l'utilisateur.
12. Aucun service ne doit modifier silencieusement l'historique des opérations.

---

# 2. Architecture organisationnelle et territoriale

## 2.1. Organisation territoriale

L'organisation humaine de Y-Thioune repose sur quatre niveaux :

- Département.
- Commune.
- Quartier.
- Point de distribution.

Chaque niveau possède des responsables et des périmètres d'intervention.

### Département

Le département est supervisé par un gérant de département.

Ses responsabilités comprennent :

- La supervision générale des activités du département.
- L'organisation des approvisionnements.
- La gestion des fournisseurs.
- Le suivi des stocks généraux.
- La définition des orientations commerciales.
- Le contrôle des résultats financiers.
- La supervision des responsables de commune.
- Le suivi des performances des différentes communes.

### Commune

Chaque commune est supervisée par un responsable de commune.

Ses responsabilités :

- Superviser les quartiers de la commune.
- Coordonner les responsables de quartier.
- Suivre la disponibilité des produits.
- Contrôler les activités commerciales.
- Remonter les besoins d'approvisionnement.
- Suivre les performances territoriales.

### Quartier

Chaque quartier possède un responsable de quartier.

Le responsable de quartier est le principal gestionnaire opérationnel de son territoire.

Il est chargé de :

- Recruter les responsables de point.
- Recruter les agents de terrain.
- Former les agents et responsables.
- Présenter l'application et expliquer les procédures.
- Créer ou faire créer les comptes des acteurs.
- Activer les comptes des acteurs de son quartier.
- Désactiver les comptes des acteurs de son quartier.
- Superviser les points de distribution.
- Superviser les activités des commerçants partenaires.
- Organiser les inventaires.
- Contrôler les stocks délégués.
- Suivre les règlements des commerçants.
- Récupérer les recettes quotidiennes des points de distribution.
- Contrôler les écarts de caisse.
- Remonter les besoins au responsable de commune.

Le responsable de quartier peut activer ou désactiver les comptes des agents de terrain et des responsables de point appartenant à son quartier.

Il ne doit pas pouvoir modifier les comptes d'autres quartiers sans autorisation spécifique.

### Point de distribution

Chaque quartier peut posséder plusieurs points de distribution.

Un point possède notamment :

- Un identifiant unique.
- Un code de point.
- Un nom.
- Une adresse.
- Un quartier de rattachement.
- Un responsable de point.
- Une liste de clients affiliés.
- Un historique d'activité.
- Des informations de paiement.
- Des opérations de réception et de remise de commandes.

Le point de distribution remplit deux fonctions :

1. Point de retrait des commandes préparées à partir du stock central.
2. Point de vente direct lorsque des marchandises sont effectivement disponibles sur place.

Le système ne doit pas supposer que tous les produits du catalogue sont physiquement présents dans chaque point.

---

# 3. Gestion des acteurs et des comptes

## 3.1. Distinction entre compte, profil, catégorie commerciale et rôle

Le système doit distinguer quatre notions.

### Compte utilisateur

Le compte permet à une personne de s'authentifier.

Il contient notamment :

- Identifiant technique.
- Adresse e-mail.
- État de validation de l'adresse e-mail.
- Informations d'authentification.
- État du compte.
- Dates de création et de dernière activité.

### Profil

Le profil contient les informations personnelles ou professionnelles :

- Nom.
- Prénom.
- Adresse.
- Informations de contact.
- Informations complémentaires nécessaires à l'activité.

### Catégorie commerciale

La catégorie commerciale détermine les conditions de vente et les tarifs applicables.

Les catégories initiales sont :

- Client direct.
- Revendeur transformateur.
- Revendeur direct.

### Rôle organisationnel

Le rôle organisationnel définit les permissions et responsabilités dans l'organisation.

Exemples :

- Gérant de département.
- Responsable de commune.
- Responsable de quartier.
- Responsable de point.
- Agent de terrain.

Une personne peut avoir un compte, un profil, une catégorie commerciale et un ou plusieurs rôles organisationnels selon les autorisations prévues.

Ces notions ne doivent pas être fusionnées dans un seul champ de base de données.

## 3.2. Création des comptes des clients directs

L'inscription des clients ne doit pas être librement ouverte à l'inscription autonome.

La création initiale est déclenchée par Bot Main et effectuée avec l'intervention d'un agent de terrain.

### Procédure

1. L'agent de terrain ouvre la fonctionnalité de création d'un client.
2. Il saisit uniquement l'adresse e-mail du client.
3. Il sélectionne le point de distribution auquel le client sera affilié.
4. Le système crée un compte en attente de finalisation.
5. Un lien d'activation est envoyé à l'adresse e-mail.
6. Le client ouvre sa boîte mail.
7. Il clique sur le lien.
8. Il choisit lui-même son pseudonyme.
9. Il définit lui-même son mot de passe.
10. Il complète son inscription.
11. Il renseigne ses informations personnelles.
12. Il renseigne son numéro de téléphone.
13. Le numéro de téléphone suit une procédure de vérification indépendante.
14. Une fois les étapes nécessaires validées, le compte devient pleinement opérationnel.

### Restrictions applicables à l'agent de terrain

L'agent de terrain ne doit jamais avoir accès :

- Au pseudonyme choisi par le client.
- Au mot de passe du client.
- Au numéro de téléphone du client lors de la création initiale.
- Aux informations d'authentification du client.

Il recueille uniquement l'adresse e-mail et réalise le rattachement au point de distribution.

### Vérification du téléphone

Le numéro de téléphone doit être vérifié par un mécanisme indépendant.

Le système devra prévoir un mécanisme de vérification adapté, par exemple :

- Envoi d'un code OTP.
- Validation du code par le client.
- Expiration du code.
- Limitation des tentatives.
- Historique des vérifications.
- Possibilité de recommencer une vérification.

Le téléphone ne doit pas être considéré comme vérifié simplement parce qu'il a été renseigné.

### Affiliation au point

Chaque client possède un point de distribution de rattachement actif.

Le système conserve :

- Le point initial.
- Le point actuellement associé.
- La date de début d'affiliation.
- La date de fin d'une ancienne affiliation.
- L'acteur ayant effectué le rattachement.
- L'historique des changements.

Un client ne doit avoir qu'un seul point de rattachement actif à un instant donné.

## 3.3. Création des comptes des responsables et agents

La création des comptes opérationnels passe également par Bot Main.

Bot Main doit proposer une fonctionnalité de création d'acteur.

Exemples de types d'acteurs :

- Responsable de point.
- Agent de terrain.
- Responsable de quartier.
- Responsable de commune.
- Autre acteur autorisé.

### Création d'un responsable de point

1. Le responsable habilité ouvre Bot Main.
2. Il sélectionne « Créer un nouvel acteur ».
3. Il sélectionne le type « Responsable de point ».
4. Il renseigne l'adresse e-mail.
5. Il sélectionne le point concerné.
6. Le système crée un compte en attente.
7. Un lien d'activation est envoyé.
8. Le futur responsable ouvre le lien.
9. Il définit son pseudonyme et son mot de passe.
10. Il complète son profil.
11. Le système associe le compte au point sélectionné.
12. Le responsable de quartier valide ou active le compte selon la procédure organisationnelle.

Le même principe s'applique aux agents de terrain.

### Activation et désactivation

Le responsable de quartier doit pouvoir :

- Activer un compte d'agent de terrain.
- Désactiver un compte d'agent de terrain.
- Activer un compte de responsable de point.
- Désactiver un compte de responsable de point.
- Consulter l'historique des activations.
- Consulter l'historique des désactivations.
- Connaître l'auteur de chaque opération.

La désactivation d'un compte ne doit pas supprimer son historique opérationnel.

Les opérations précédemment réalisées doivent rester consultables.

## 3.4. États des comptes

Prévoir des états distincts :

- `pending_activation` : compte créé, activation non effectuée.
- `active_incomplete` : compte activé mais profil incomplet.
- `active` : compte opérationnel.
- `suspended` : compte suspendu.
- `disabled` : compte désactivé par une autorité habilitée.
- `closed` : compte clôturé selon une procédure prévue.

L'état du compte doit rester distinct de l'état du crédit.

Un compte peut être actif alors que son accès au crédit est bloqué.

---

# 4. Catalogue des produits et gestion des variantes commerciales

## 4.1. Principe général

Le catalogue contient les produits que l'entreprise peut commercialiser.

Un produit peut exister dans le catalogue sans être actuellement disponible en stock.

Il faut donc distinguer :

- L'existence d'un produit.
- Sa disponibilité commerciale.
- Son stock réel.
- Ses formats de vente.
- Ses prix.
- Ses unités de mesure.

## 4.2. Produit et variante commerciale

Un même produit alimentaire peut être vendu sous plusieurs formes.

Exemples :

- Huile en sachet.
- Huile en petit bidon.
- Huile en grand bidon.
- Huile en vrac.
- Eau en sachet.
- Eau en bouteille.
- Eau en bidon.
- Riz en sac de 25 kg.
- Riz en sac de 50 kg.

Chaque format commercial doit être représenté par une référence de vente spécifique.

Exemple :

**Famille : Huile alimentaire**

- Huile en sachet.
- Huile en petit bidon.
- Huile en grand bidon.
- Huile en vrac.

Ces références peuvent être rattachées à une même famille de produits, mais elles doivent posséder leurs propres paramètres commerciaux et logistiques.

Chaque référence doit pouvoir avoir :

- Un nom spécifique.
- Un identifiant unique.
- Un code QR.
- Un code-barres facultatif.
- Une unité de stock.
- Une unité de vente.
- Un format ou conditionnement.
- Un prix de vente direct.
- Un prix de vente transformateur.
- Un prix de vente revendeur direct.
- Un historique de prix.
- Des règles de conversion.
- Des informations de traçabilité.

Il ne faut pas assimiler automatiquement deux formats différents à un même article de stock.

Si une huile est achetée en vrac puis conditionnée en bouteilles, le conditionnement doit générer une opération de transformation ou de conditionnement qui consomme le stock d'huile en vrac et crée le stock de bouteilles.

## 4.3. Identification des produits

Chaque produit commercialisable doit avoir un identifiant interne unique.

Le système doit générer :

- Un code QR spécifique.
- Un code-barres spécifique si nécessaire.
- Un nom commercial.
- Une référence interne.

Le code QR et le code-barres servent notamment à :

- Identifier rapidement un produit.
- Rechercher un produit dans le catalogue.
- Ajouter un produit à un espace de vente.
- Enregistrer une vente.
- Réaliser un inventaire.
- Identifier les marchandises lors des transferts.
- Réduire les erreurs de saisie.

Le code QR ne doit pas contenir directement des informations sensibles. Il doit pointer vers une référence exploitable par le système.

---

# 5. Gestion des unités et des conversions

## 5.1. Principe

Les produits peuvent être achetés dans une unité, stockés dans une autre et vendus dans une troisième.

Le système doit donc gérer trois notions distinctes :

1. Unité d'achat.
2. Unité de stock de référence.
3. Unité de vente.

Exemple :

Un fournisseur vend des oignons en sacs de 50 kg.

L'entreprise achète 20 sacs.

Calcul :

20 × 50 kg = 1 000 kg.

Le stock de référence est le kilogramme.

L'entreprise peut commercialiser les oignons au kilogramme.

Le stock est donc augmenté de 1 000 kg et les ventes diminuent progressivement cette quantité.

## 5.2. Conditionnements multiples

Un même produit peut être acheté avec plusieurs conditionnements.

Exemple :

- Sac de riz de 25 kg.
- Sac de riz de 50 kg.
- Sac de riz de 100 kg.

Chaque conditionnement possède son propre facteur de conversion.

Le système doit conserver les informations du conditionnement réel utilisé pour chaque achat.

## 5.3. Règles de conversion

Chaque règle de conversion doit être explicitement définie.

Exemples :

- 1 sac = 50 kg.
- 1 bidon = 20 litres.
- 1 carton = 12 bouteilles.
- 1 paquet = 10 sachets.

Les conversions ne doivent pas être supposées à partir du nom du produit.

Les unités de masse, volume et quantité doivent être distinguées.

Une conversion entre kilogrammes et litres ne doit pas être effectuée sans règle de densité ou de conversion explicitement définie.

---

# 6. Approvisionnement et facturation des achats

## 6.1. Objectif

Le module d'approvisionnement doit permettre d'enregistrer les achats effectués auprès des fournisseurs et d'alimenter automatiquement le stock.

Chaque approvisionnement doit produire une facture et des mouvements de stock traçables.

## 6.2. Création d'une facture d'achat

Le gérant ou un utilisateur habilité doit pouvoir :

1. Créer une nouvelle facture.
2. Sélectionner ou créer un fournisseur.
3. Ajouter des produits.
4. Créer un produit si celui-ci n'existe pas.
5. Choisir le conditionnement d'achat.
6. Saisir les quantités achetées.
7. Saisir le poids ou volume par conditionnement.
8. Définir le prix d'achat.
9. Définir les prix de vente applicables.
10. Ajouter les frais éventuels.
11. Vérifier le montant total.
12. Valider la facture.

## 6.3. Informations d'une ligne de facture

Chaque ligne doit pouvoir contenir :

- Produit ou variante commerciale.
- Fournisseur.
- Conditionnement.
- Unité d'achat.
- Quantité de conditionnements.
- Quantité par conditionnement.
- Quantité totale normalisée.
- Unité de stock.
- Prix d'achat unitaire.
- Coût total.
- Prix de vente direct.
- Prix de vente transformateur.
- Prix de vente revendeur direct.
- Date d'achat.
- Référence du lot.
- Informations complémentaires.

Exemple :

| Information | Valeur |
|---|---:|
| Produit | Oignons |
| Conditionnement | Sac |
| Nombre de sacs | 20 |
| Poids par sac | 50 kg |
| Quantité totale | 1 000 kg |
| Prix d'achat par sac | 12 000 FCFA |
| Coût total | 240 000 FCFA |
| Prix client direct | 350 FCFA/kg |
| Prix transformateur | 300 FCFA/kg |
| Prix revendeur direct | 280 FCFA/kg |

Ces chiffres sont illustratifs.

## 6.4. Enregistrement des coûts

Les coûts d'achat doivent être conservés au niveau des lignes d'approvisionnement et des lots.

Le système ne doit pas écraser les anciens coûts lorsqu'un nouveau fournisseur propose un prix différent.

Il faut conserver :

- L'historique des achats.
- L'historique des coûts unitaires.
- Les coûts de transport.
- Les frais annexes.
- Les coûts de conditionnement.
- Les prix de vente successifs.
- Les marges estimées et réalisées.

## 6.5. Validation et alimentation du stock

Après validation de la facture :

1. Le système calcule les quantités normalisées.
2. Il crée les lots d'approvisionnement.
3. Il enregistre les mouvements d'entrée.
4. Il augmente le stock général.
5. Il transmet les événements nécessaires au module comptable.
6. Il actualise les indicateurs de valorisation.

La validation d'une facture ne doit pas provoquer plusieurs entrées de stock si la même opération est rejouée.

Chaque opération doit disposer d'une clé d'idempotence ou d'une référence unique.

---

# 7. Catégories commerciales et tarification

## 7.1. Trois catégories commerciales

Y-Thioune distingue trois catégories de clients.

### Client direct

Il achète les produits pour son usage personnel ou familial.

### Revendeur transformateur

Il achète ou reçoit des produits alimentaires qu'il utilise comme matières premières dans son activité.

Exemples :

- Restaurant.
- Fast-food.
- Pâtisserie.
- Activité de restauration.
- Autre activité de transformation alimentaire.

### Revendeur direct

Il reçoit des produits qu'il revend directement, sans transformation majeure.

Exemples :

- Boutique.
- Épicerie.
- Petit commerce.
- Point de vente indépendant.

## 7.2. Trois tarifs par produit

Chaque produit commercialisable doit pouvoir posséder trois tarifs :

- `direct_price`.
- `transformer_price`.
- `reseller_price`.

Ces tarifs peuvent être identiques ou différents.

Le tarif applicable est déterminé par le serveur selon la catégorie commerciale du compte.

Le client ne doit jamais pouvoir choisir lui-même son tarif.

L'application affiche le prix correspondant à son profil.

## 7.3. Historique des prix

Chaque modification de prix doit être historisée.

Conserver :

- Ancien prix.
- Nouveau prix.
- Date d'application.
- Auteur de la modification.
- Motif éventuel.
- Catégorie commerciale concernée.

Les commandes déjà validées doivent conserver le prix applicable au moment de leur validation.

---

# 8. Gestion des stocks

## 8.1. Principes

Le système doit distinguer plusieurs emplacements de stock.

### Stock général

Il représente les marchandises détenues par l'entreprise dans ses entrepôts ou dépôts centraux.

### Stock d'un point de distribution

Il représente les marchandises physiquement présentes dans un point de distribution.

Un point peut ne posséder aucun stock permanent.

### Stock d'un commerçant

Il représente les marchandises déléguées à un commerçant et physiquement présentes dans son établissement.

### Stock en transit

Il représente les marchandises déplacées d'un emplacement à un autre et dont la réception n'a pas encore été confirmée.

## 8.2. Mouvements de stock

Chaque mouvement doit être enregistré avec :

- Produit.
- Quantité.
- Unité.
- Emplacement source.
- Emplacement destination.
- Type de mouvement.
- Date.
- Auteur.
- Référence de l'opération.
- Lot concerné.
- Motif.
- État de validation.

Types de mouvements :

- Entrée fournisseur.
- Transfert.
- Sortie pour vente.
- Livraison.
- Retour.
- Consommation.
- Perte.
- Casse.
- Ajustement d'inventaire.
- Transformation.
- Conditionnement.

## 8.3. Traçabilité

Le stock ne doit jamais être modifié directement sans mouvement correspondant.

La quantité disponible doit pouvoir être reconstruite à partir des mouvements validés.

Les corrections doivent produire des mouvements de régularisation plutôt que modifier silencieusement les opérations historiques.

## 8.4. Inventaires

Le système doit permettre :

- L'inventaire général.
- L'inventaire d'un dépôt.
- L'inventaire d'un point.
- L'inventaire d'un commerçant.
- L'inventaire par produit.
- L'inventaire par lot.

Un inventaire doit comparer :

- Quantité théorique.
- Quantité physique.
- Écart.
- Valeur estimée de l'écart.
- Motif.
- Responsable de l'inventaire.
- Personnes ayant participé.
- Validation.

---

# 9. Commandes des clients directs

## 9.1. Parcours de commande

Le client direct utilise l'application pour :

1. Consulter les produits.
2. Rechercher un produit.
3. Consulter les formats disponibles.
4. Consulter son prix.
5. Ajouter les produits au panier.
6. Modifier les quantités.
7. Valider le panier.
8. Confirmer sa commande.

La commande est automatiquement rattachée au point de distribution associé au compte du client.

## 9.2. Vérification de disponibilité

La commande est transmise au responsable du point.

Le responsable consulte :

- Les produits commandés.
- Les quantités.
- Les tarifs.
- La disponibilité dans le stock général.
- Les éventuelles contraintes logistiques.

Il vérifie si les produits peuvent être préparés.

Si les produits sont disponibles, la commande est validée pour préparation.

Si un produit n'est pas disponible, le système doit prévoir un mécanisme de refus, de modification ou de proposition alternative.

Aucune quantité ne doit être considérée comme disponible simplement parce qu'elle existe dans le catalogue.

## 9.3. Préparation et acheminement

Après validation :

1. Les produits sont réservés selon les règles de stock.
2. Une demande de préparation est créée.
3. Les produits sont prélevés dans le stock source.
4. Ils sont acheminés vers le point.
5. Le responsable de point confirme leur réception.
6. Le client est informé que sa commande est disponible.

## 9.4. Paiement et retrait

Le client se présente au point lorsque sa commande est disponible.

Le paiement est effectué au niveau du point selon le moyen de paiement autorisé.

Le responsable de point dispose d'un compte Wave utilisé pour recevoir les paiements.

Le système doit enregistrer :

- La référence de commande.
- Le montant attendu.
- Le moyen de paiement.
- La référence de transaction.
- Le compte destinataire.
- La date du paiement.
- L'état du paiement.
- L'acteur ayant confirmé la remise.

Une fois le paiement confirmé, le responsable de point remet les produits au client.

La remise doit être enregistrée dans le système.

## 9.5. Achat direct au point

Un client peut également se présenter directement au point pour acheter.

Toutefois, le point n'est pas nécessairement un magasin possédant un stock permanent.

Le système doit donc distinguer :

- Commande préalable avec retrait.
- Achat immédiat sur stock réellement disponible.

Une vente directe ne peut être réalisée que si la quantité est physiquement disponible et correctement enregistrée.

---

# 10. Gestion des paiements Wave et Orange Money

## 10.1. Paiement au point

Chaque responsable de point doit disposer d'un compte Wave destiné à recevoir les paiements des clients.

Le système doit conserver les informations du compte de paiement associé au point.

Le paiement peut être effectué au moyen d'un QR code ou d'un mécanisme de paiement compatible avec le fournisseur.

Orange Money pourra également être intégré selon les possibilités techniques et contractuelles disponibles.

## 10.2. Confirmation du paiement

Le système doit distinguer :

- Paiement initié.
- Paiement en attente.
- Paiement confirmé.
- Paiement refusé.
- Paiement annulé.
- Paiement remboursé.
- Paiement faisant l'objet d'une vérification.

Le responsable de point ne doit pas pouvoir déclarer arbitrairement un paiement réussi sans preuve ou procédure de validation autorisée.

L'intégration des prestataires de paiement devra privilégier les confirmations serveur à serveur et les références de transaction vérifiables.

## 10.3. Historique des paiements

Le responsable de point doit pouvoir consulter les paiements reçus.

Le responsable de quartier doit pouvoir consulter les paiements de tous les points de son territoire.

Le système doit permettre de rapprocher :

- Les commandes.
- Les ventes.
- Les paiements.
- Les remboursements.
- Les sommes encaissées.
- Les sommes reversées.

---

# 11. Remise quotidienne des recettes des points

## 11.1. Principe

Le responsable de point doit reverser quotidiennement au responsable de quartier les sommes collectées.

Le versement est réalisé en fin de journée, avant que le responsable de point ne quitte son activité.

Les recettes doivent être rapprochées des produits vendus et des commandes payées.

## 11.2. Procédure quotidienne

1. Le responsable de point consulte les ventes de la journée.
2. Le système calcule les sommes encaissées.
3. Les paiements sont regroupés par moyen de paiement.
4. Le responsable vérifie les transactions.
5. Le système établit un état de caisse.
6. Le responsable de point procède au reversement.
7. Le responsable de quartier confirme la réception.
8. Le système enregistre le versement.
9. Le système compare les sommes attendues et reçues.
10. Tout écart est signalé.

## 11.3. Journal de caisse

Le journal doit contenir :

- Solde initial.
- Ventes de la journée.
- Paiements reçus.
- Remboursements.
- Dépenses autorisées.
- Montant attendu.
- Montant reversé.
- Montant réellement reçu.
- Écart.
- Commentaire.
- Responsable de point.
- Responsable de quartier.
- Date et heure de clôture.

Une journée ne doit pas être considérée comme correctement clôturée tant que les écarts éventuels n'ont pas été identifiés.

---

# 12. Espaces de vente et enregistrement des ventes

## 12.1. Principe général

Chaque acteur qui réalise des ventes ou gère des marchandises doit disposer d'un espace de vente adapté à son activité.

Cela concerne notamment :

- Les responsables de point.
- Les revendeurs directs.
- Les commerçants transformateurs lorsque leur activité nécessite un suivi de consommation et de vente.

Les consommateurs directs ne disposent pas d'un espace de vente professionnel. Ils disposent d'un espace client permettant de consulter leurs commandes et achats.

## 12.2. Espace de vente d'un point

Le responsable de point doit pouvoir :

- Rechercher un produit.
- Scanner un code QR.
- Scanner un code-barres.
- Ajouter un produit à une vente.
- Saisir la quantité.
- Vérifier le prix applicable.
- Calculer le montant.
- Enregistrer le paiement.
- Valider la vente.
- Générer une facture.
- Consulter l'historique des ventes.

## 12.3. Espace de vente d'un revendeur direct

Le commerçant dispose d'un espace dédié au suivi de son stock.

Il doit pouvoir :

- Consulter les produits reçus.
- Consulter les quantités restantes.
- Identifier les produits.
- Enregistrer ses ventes.
- Saisir les quantités vendues.
- Enregistrer les prix appliqués selon les règles contractuelles.
- Consulter ses recettes.
- Consulter les quantités restantes.
- Consulter ses obligations financières.
- Consulter son historique.

Les ventes enregistrées alimentent le suivi de stock et le calcul des sommes dues selon le régime contractuel.

## 12.4. Espace de suivi des transformateurs

Le transformateur doit disposer d'un espace adapté à son activité.

Il doit pouvoir consulter :

- Les matières premières reçues.
- Les quantités disponibles.
- Les quantités consommées.
- Les quantités restantes.
- Les pertes déclarées.
- Les demandes de réapprovisionnement.
- Les obligations financières.
- Les règlements effectués.

La consommation d'une matière première ne doit pas être assimilée automatiquement à une vente directe de cette matière première.

Le système doit distinguer la consommation professionnelle de la vente au client final.

## 12.5. Factures de vente

Chaque vente validée doit générer une facture ou un justificatif de vente.

La facture doit contenir :

- Numéro unique.
- Date.
- Point ou commerçant vendeur.
- Client si identifié.
- Produits.
- Quantités.
- Prix unitaires.
- Montants par ligne.
- Total.
- Réduction éventuelle.
- Moyen de paiement.
- Référence de paiement.
- État de paiement.

La facture doit pouvoir être envoyée au client :

- Par WhatsApp.
- Par adresse e-mail.

L'envoi ne doit pas modifier l'état financier de la facture.

Une facture émise, envoyée, payée ou annulée doit conserver un historique distinct.

---

# 13. Gestion des commerçants partenaires

## 13.1. Deux types de commerçants

Y-Thioune distingue :

1. Revendeurs directs.
2. Revendeurs transformateurs.

Ils ne doivent pas être gérés exactement comme les clients directs.

Leur activité implique une relation commerciale contractuelle, une mise à disposition de marchandises et un suivi régulier.

## 13.2. Recrutement et validation

Le responsable de quartier est chargé de recruter les commerçants de son territoire.

La procédure comprend :

1. Identification du commerçant.
2. Visite de son établissement.
3. Discussion sur son activité.
4. Évaluation de ses besoins.
5. Évaluation de ses capacités commerciales.
6. Négociation des conditions initiales.
7. Définition du montant ou de la valeur de marchandises à allouer.
8. Signature du contrat.
9. Création ou activation du compte.
10. Association au quartier.
11. Mise à disposition initiale des marchandises.

Le responsable de quartier est chargé de suivre le commerçant dans la durée.

## 13.3. Demande de mise à disposition

Le commerçant ne reçoit pas automatiquement un plafond initial identique à celui des autres commerçants.

La procédure est la suivante :

1. Le commerçant exprime son besoin auprès de son point de contact.
2. Le responsable de point transmet la demande.
3. Le responsable de quartier consulte la demande.
4. Il examine le commerçant et son établissement.
5. Il échange avec le commerçant.
6. Il évalue les besoins et les risques.
7. Il négocie la valeur initiale des marchandises.
8. Il définit les conditions de règlement.
9. Il valide la mise à disposition.
10. Le système crée le contrat ou l'accord correspondant.

Le montant initial est donc défini individuellement par négociation entre le responsable de quartier et le commerçant.

Il ne faut pas imposer un palier initial universel de 10 000 FCFA aux commerçants.

## 13.4. Deux régimes de mise à disposition

Le système doit supporter deux régimes contractuels.

### Régime A : vente à crédit

Dès que les marchandises sont livrées et acceptées, elles sont considérées comme vendues au commerçant selon les conditions du contrat.

Le commerçant devient redevable de leur valeur.

Le stock détenu par le commerçant et la dette commerciale doivent être suivis séparément.

### Régime B : consignation

Les marchandises restent sous le régime de propriété défini par le contrat.

Le commerçant ne devient redevable que des quantités vendues ou consommées selon son activité et les conditions contractuelles.

Les marchandises restantes peuvent être conservées ou restituées selon les conditions du contrat.

Le système doit identifier clairement le régime appliqué à chaque mise à disposition.

Il ne faut jamais confondre :

- Propriété des marchandises.
- Emplacement physique.
- Quantité disponible.
- Quantité vendue.
- Quantité consommée.
- Quantité restante.
- Dette exigible.

## 13.5. Gestion des revendeurs directs

Le revendeur direct reçoit des produits qu'il vend dans son propre établissement.

Son espace de vente permet d'enregistrer les ventes et de suivre les quantités.

Le système doit calculer :

- Marchandises reçues.
- Marchandises vendues.
- Marchandises restantes.
- Retours.
- Pertes.
- Montants encaissés.
- Sommes dues à Y-Thioune.
- Paiements effectués.

Le responsable de quartier organise les inventaires et contrôle la situation.

## 13.6. Gestion des transformateurs

Le transformateur reçoit des matières premières qu'il utilise dans son activité.

Le système doit suivre :

- Marchandises reçues.
- Matières premières consommées.
- Quantités restantes.
- Pertes.
- Éventuelles restitutions.
- Obligations financières.
- Paiements.

L'inventaire doit permettre de comparer les quantités reçues, les quantités restantes et les quantités consommées ou justifiées.

## 13.7. Inventaires périodiques des commerçants

Le responsable de quartier organise les inventaires.

Il peut constituer une équipe pour vérifier :

- Les marchandises reçues.
- Les quantités présentes.
- Les ventes enregistrées.
- Les consommations déclarées.
- Les pertes.
- Les anomalies.
- Les recettes.
- Les sommes dues.

Les écarts doivent être documentés et soumis à validation.

---

# 14. Gestion des packages professionnels et de la confiance

## 14.1. Principe

Le système doit posséder un moteur de confiance permettant d'évaluer progressivement la fiabilité des commerçants.

Les plafonds et conditions ne doivent pas dépendre uniquement du volume d'activité.

Le moteur doit prendre en compte :

- Ponctualité des paiements.
- Historique des règlements.
- Nombre de transactions conformes.
- Volume de marchandises reçu.
- Fréquence des renouvellements.
- Résultats des inventaires.
- Écarts constatés.
- Pertes inexpliquées.
- Ancienneté.
- Garanties éventuelles.
- Incidents.
- Impayés.
- Régularité de l'activité.

## 14.2. Plafonds maximaux

Les plafonds professionnels sont :

| Catégorie | Plafond maximal |
|---|---:|
| Revendeur transformateur | 1 000 000 FCFA |
| Revendeur direct | 5 000 000 FCFA |

Ces montants sont des limites maximales du programme.

Ils ne représentent pas des montants automatiquement accordés.

Le montant initial est défini par négociation et validation du responsable de quartier.

## 14.3. Progression

La progression repose sur trois règlements consécutifs intégralement effectués dans les délais.

Après trois règlements conformes :

1. Le commerçant devient éligible à une augmentation.
2. Il peut demander une augmentation de son plafond.
3. Le système vérifie les trois dernières transactions.
4. Le responsable habilité examine la demande.
5. Une augmentation de 10 000 FCFA peut être accordée.
6. Le nouveau plafond est enregistré.
7. Le compteur de progression repart de zéro.

L'augmentation n'est pas automatique.

Le commerçant n'est pas obligé de demander une augmentation.

## 14.4. Contrôle des plafonds

Le système doit vérifier qu'une augmentation ne dépasse jamais le plafond maximal de la catégorie.

Le plafond accordé doit également tenir compte des engagements déjà en cours et des risques identifiés.

---

# 15. Programme de crédit des clients directs

## 15.1. Principe

Le crédit client direct constitue un mécanisme distinct des marchandises professionnelles mises à disposition des commerçants.

Il s'agit d'un programme de crédit financier destiné aux clients particuliers.

Le système doit distinguer :

- Plafond autorisé.
- Montant effectivement emprunté.
- Dette restante.
- Échéance.
- Paiements.
- Historique de crédit.
- Statut du compte de crédit.

## 15.2. Plafond

Le plafond maximal du programme est de 150 000 FCFA.

Le palier initial est de 5 000 FCFA.

Les augmentations se font par incréments de 5 000 FCFA.

Le client peut emprunter un montant inférieur à son plafond.

Exemple :

Un client disposant d'un plafond de 50 000 FCFA peut emprunter :

- 5 000 FCFA.
- 10 000 FCFA.
- 20 000 FCFA.
- 35 000 FCFA.
- 50 000 FCFA.

Le montant emprunté dépend de son besoin et des règles de validation.

Le plafond n'est pas un montant que le client doit obligatoirement emprunter.

## 15.3. Conditions de progression

Pour être éligible à une augmentation :

- Les trois dernières transactions de crédit doivent avoir été intégralement remboursées.
- Les trois remboursements doivent avoir été effectués dans les délais.
- Les trois opérations doivent être consécutives.
- Aucun remboursement partiel ne doit être considéré comme une transaction réussie.
- Une seule minute de retard suffit à invalider la série.

Le client doit demander une augmentation.

Après validation, le plafond augmente de 5 000 FCFA.

Le compteur des trois remboursements repart ensuite de zéro.

Le plafond ne peut jamais dépasser 150 000 FCFA.

## 15.4. Échéance des prêts

Le délai de remboursement est négocié ou défini avec le client au moment de chaque prêt.

Il ne s'agit pas d'une durée fixe de 15 jours.

La durée peut être inférieure ou égale à 45 jours.

Aucune échéance ne peut dépasser 45 jours dans le cadre de cette politique.

Chaque prêt doit enregistrer :

- Date d'octroi.
- Montant.
- Durée convenue.
- Date d'échéance.
- Conditions applicables.
- Montant remboursé.
- Solde restant.
- État du prêt.

La ponctualité est calculée par rapport à l'échéance contractuelle précise.

## 15.5. Retard et rétrogradation

À la date d'échéance, si le prêt n'est pas intégralement remboursé :

- Le crédit passe en état de retard.
- Le compte de crédit devient rouge.
- Le système commence à suivre le retard.

Après 15 jours supplémentaires sans remboursement intégral :

- Le plafond autorisé diminue de 5 000 FCFA.

Chaque nouvelle période de 15 jours sans remboursement intégral entraîne une nouvelle diminution de 5 000 FCFA.

La diminution continue jusqu'au plafond initial de 5 000 FCFA.

Exemple :

| Situation | Plafond |
|---|---:|
| Plafond initial | 50 000 FCFA |
| Première période de retard de 15 jours | 45 000 FCFA |
| Deuxième période | 40 000 FCFA |
| Troisième période | 35 000 FCFA |
| Quatrième période | 30 000 FCFA |
| Cinquième période | 25 000 FCFA |
| Sixième période | 20 000 FCFA |
| Septième période | 15 000 FCFA |
| Huitième période | 10 000 FCFA |
| Neuvième période | 5 000 FCFA |

Le calcul doit être effectué à partir de la date d'échéance contractuelle, et non à partir de la date de création du prêt.

## 15.6. Remboursement avant blocage

Si le client rembourse intégralement sa dette avant le blocage définitif :

- Le crédit redevient régularisé.
- Le client conserve le plafond après rétrogradations.
- Le système ne rétablit pas automatiquement l'ancien plafond.

Exemple :

Un client disposait de 50 000 FCFA.

Après plusieurs périodes de retard, son plafond est descendu à 30 000 FCFA.

S'il rembourse intégralement avant le blocage, il reprend avec un plafond de 30 000 FCFA.

Il ne retrouve pas automatiquement ses 50 000 FCFA.

## 15.7. Blocage du crédit

Si le plafond atteint 5 000 FCFA et que le client reste en défaut pendant une nouvelle période de 15 jours sans remboursement intégral, son compte de crédit est bloqué.

Le blocage du crédit doit être distinct de la désactivation du compte utilisateur.

Les modalités précises de réactivation après blocage définitif devront être définies dans la politique de crédit.

---

# 16. Comptabilité générale et valorisation en temps réel

## 16.1. Principe fondamental

La comptabilité constitue un service indépendant.

Elle doit fonctionner dans un conteneur dédié, séparé des services de facturation, de stock, de vente, de paiement et de crédit.

Sa mission est de suivre en permanence la situation financière globale de l'entreprise.

Elle doit pouvoir répondre à tout moment à la question :

**Quelle est la valeur de l'ensemble des actifs, des stocks, des liquidités, des créances, des dettes, des dépenses et des résultats de Y-Thioune à cet instant précis ?**

La comptabilité doit être alimentée automatiquement à chaque événement ayant un impact financier.

## 16.2. Éléments suivis

Le service comptable doit suivre notamment :

### Produits et stocks

- Valeur des marchandises achetées.
- Valeur du stock général.
- Valeur du stock dans les points.
- Valeur des stocks délégués.
- Valeur des stocks en transit.
- Valeur des marchandises consignées.
- Valeur des marchandises vendues.
- Valeur des pertes et dépréciations.

### Liquidités

- Argent disponible.
- Encaissements.
- Paiements reçus.
- Dépôts.
- Retraits.
- Transferts.
- Règlements des points.
- Règlements des commerçants.

### Créances

- Crédits accordés aux clients.
- Créances commerciales sur les revendeurs.
- Créances sur les transformateurs.
- Créances diverses.
- Retards.
- Créances en litige.

### Dettes

- Dettes fournisseurs.
- Dettes commerciales.
- Engagements contractuels.
- Autres obligations financières.

### Dépenses et charges

- Transport.
- Logistique.
- Salaires.
- Rémunérations.
- Loyers.
- Frais de fonctionnement.
- Maintenance.
- Communication.
- Frais bancaires.
- Frais de paiement.
- Pertes.
- Autres charges.

## 16.3. Traçabilité de l'argent

Toute entrée ou sortie d'argent doit être affectée à une opération.

Exemple :

Le gérant retire 300 000 FCFA pour acheter des marchandises.

Le système doit enregistrer :

- Montant retiré.
- Compte ou caisse source.
- Auteur du retrait.
- Date.
- Motif.
- Opération concernée.
- Fournisseur prévu.
- Référence justificative.

Lorsque l'achat est effectué, le système rapproche le retrait avec :

- La facture fournisseur.
- Le montant réellement payé.
- Les marchandises reçues.
- Les frais éventuels.
- Le reliquat.

L'argent ne doit jamais disparaître du système sans justification.

Si le montant retiré est supérieur au montant effectivement utilisé, le reliquat doit être identifié et réaffecté ou reversé.

## 16.4. Suivi des bénéfices

Le système doit calculer les résultats sur différentes périodes :

- Journée.
- Semaine.
- Mois.
- Trimestre.
- Année.
- Période personnalisée.

Il doit permettre de suivre :

- Coût des marchandises vendues.
- Chiffre d'affaires.
- Marge brute.
- Charges.
- Résultat opérationnel.
- Résultat net selon les règles comptables retenues.
- Créances.
- Dettes.
- Valeur des stocks.
- Trésorerie disponible.

La valeur des stocks ne doit pas être confondue avec le bénéfice réalisé.

Une marchandise achetée mais non vendue constitue un stock et non un bénéfice.

## 16.5. Journal comptable

Chaque événement financier doit générer une écriture ou un événement comptable identifiable.

Exemples :

- Facture fournisseur validée.
- Paiement fournisseur.
- Réception de marchandises.
- Vente validée.
- Paiement client.
- Remboursement de crédit.
- Mise à disposition à un commerçant.
- Reconnaissance d'une créance.
- Règlement d'un commerçant.
- Dépense logistique.
- Reversement quotidien d'un point.
- Perte de stock.
- Ajustement d'inventaire.

Les écritures comptables validées doivent être immuables.

Une correction doit être réalisée par une écriture de régularisation liée à l'écriture initiale.

## 16.6. Valorisation des stocks

La méthode de valorisation doit être définie explicitement.

Le système devra supporter une méthode de valorisation cohérente, par exemple :

- Coût moyen pondéré.
- FIFO.

Le choix définitif devra être validé selon les besoins comptables et les règles applicables.

Les lots d'approvisionnement doivent rester identifiables afin de conserver la traçabilité des coûts.

## 16.7. Tableaux de bord comptables

Le service doit exposer des indicateurs actualisés :

- Valeur totale des stocks.
- Valeur du stock central.
- Valeur des stocks délégués.
- Valeur des stocks en transit.
- Trésorerie disponible.
- Créances clients.
- Créances commerçants.
- Dettes fournisseurs.
- Chiffre d'affaires.
- Coût des ventes.
- Marge brute.
- Charges.
- Résultat.
- Paiements en attente.
- Impayés.
- Écarts de caisse.
- Pertes de stock.

Les rapports doivent pouvoir être filtrés par :

- Département.
- Commune.
- Quartier.
- Point de distribution.
- Catégorie de produit.
- Produit.
- Fournisseur.
- Commerçant.
- Période.

---

# 17. Architecture technique générale

## 17.1. Architecture distribuée

Y-Thioune doit être développé comme un ensemble de services indépendants, organisés en conteneurs.

Chaque service possède une responsabilité métier précise.

Les services communiquent par API et par messagerie interne.

L'architecture doit éviter de regrouper toutes les responsabilités dans une seule application monolithique.

## 17.2. Bases de données

L'infrastructure commune des projets doit utiliser trois systèmes principaux.

### PostgreSQL

PostgreSQL est la base relationnelle principale.

Il doit stocker notamment :

- Comptes.
- Profils.
- Rôles.
- Permissions.
- Organisations territoriales.
- Points de distribution.
- Produits et variantes.
- Fournisseurs.
- Factures.
- Commandes.
- Ventes.
- Paiements.
- Contrats.
- Crédits.
- Remboursements.
- Stocks et mouvements.
- Écritures comptables.
- Journaux d'audit.

Les données transactionnelles nécessitant des contraintes d'intégrité doivent être gérées dans PostgreSQL.

### ArangoDB

ArangoDB est utilisé pour les données et relations adaptées à son modèle multi-modèle.

Il pourra notamment servir à représenter :

- Relations complexes entre acteurs.
- Réseaux organisationnels.
- Relations territoriales.
- Graphes de dépendances.
- Relations entre produits, familles et variantes.
- Structures de navigation ou de recommandation.

Les données financières faisant autorité ne doivent pas être dupliquées dans ArangoDB sans mécanisme de cohérence explicite.

### SeaweedFS

SeaweedFS est le système de stockage des fichiers.

Il doit accueillir notamment :

- Factures numérisées.
- Justificatifs.
- Photos de profil.
- Photos de produits.
- Images de documents.
- Contrats.
- Documents administratifs.
- Pièces justificatives comptables.
- Documents générés.
- Fichiers exportés.

Les métadonnées et références des fichiers sont conservées dans PostgreSQL.

Les fichiers ne doivent pas être stockés directement dans les tables relationnelles.

## 17.3. Redis

Redis doit être utilisé pour les besoins nécessitant des accès rapides.

Exemples :

- Cache.
- Sessions temporaires.
- Données éphémères.
- Verrous distribués.
- Limitation de fréquence.
- Informations temporaires de traitement.
- Gestion de certaines files rapides lorsque cela est approprié.

Redis ne doit pas être considéré comme la source de vérité des données financières ou des transactions commerciales.

## 17.4. Redpanda

Redpanda doit assurer la communication événementielle entre les services.

Il permet aux services de publier et de consommer des événements sans dépendre directement les uns des autres.

Exemples d'événements :

- `account.created`
- `account.activated`
- `account.disabled`
- `product.created`
- `product.updated`
- `purchase.invoice.created`
- `purchase.invoice.validated`
- `stock.increased`
- `stock.transferred`
- `stock.decreased`
- `order.created`
- `order.validated`
- `order.prepared`
- `order.delivered_to_point`
- `sale.completed`
- `payment.received`
- `payment.confirmed`
- `payment.failed`
- `cash.deposit.recorded`
- `merchant.inventory.completed`
- `merchant.repayment.received`
- `credit.issued`
- `credit.repaid`
- `credit.overdue`
- `accounting.entry.created`

Les événements doivent contenir :

- Identifiant unique.
- Type d'événement.
- Date et heure.
- Service émetteur.
- Identifiant de l'entité concernée.
- Référence de corrélation.
- Version du schéma.
- Données nécessaires au traitement.

Les consommateurs doivent être idempotents.

Un même événement reçu plusieurs fois ne doit pas créer plusieurs ventes, plusieurs paiements ou plusieurs écritures comptables.

---

# 18. Service Bootstrap

## 18.1. Objectif

Un service Bootstrap central doit démarrer avant les autres services applicatifs.

Il a pour mission de vérifier et préparer l'infrastructure avant le démarrage normal de l'application.

Il ne doit pas être un service métier.

Il doit être un service d'initialisation et de contrôle de disponibilité.

## 18.2. Ordre de démarrage

Le démarrage global doit respecter une séquence contrôlée :

1. Démarrage de l'environnement conteneurisé.
2. Démarrage des bases de données.
3. Démarrage de Redis.
4. Démarrage de Redpanda.
5. Démarrage de SeaweedFS.
6. Démarrage du service Bootstrap.
7. Vérification des dépendances.
8. Initialisation des bases et schémas.
9. Vérification des tables et index.
10. Vérification des services de stockage.
11. Initialisation des topics Redpanda nécessaires.
12. Vérification des accès et permissions.
13. Publication de l'état global de disponibilité.
14. Autorisation du démarrage des services métier.

## 18.3. Vérification PostgreSQL

Le Bootstrap doit vérifier :

- Connexion au serveur.
- Existence de la base attendue.
- Existence des schémas.
- Existence des tables.
- Existence des index.
- Existence des contraintes.
- État des migrations.
- Permissions des utilisateurs applicatifs.

Les migrations doivent être versionnées.

Le Bootstrap ne doit pas supprimer ou recréer une base contenant des données de production.

## 18.4. Vérification ArangoDB

Le Bootstrap doit vérifier :

- Connexion.
- Existence de la base.
- Existence des collections.
- Existence des index.
- Existence des graphes nécessaires.
- Permissions.

## 18.5. Vérification SeaweedFS

Le Bootstrap doit vérifier :

- Disponibilité du service.
- Connexion.
- Configuration des volumes.
- Accessibilité du stockage.
- Permissions d'écriture et de lecture.

## 18.6. Vérification Redis et Redpanda

Le Bootstrap doit vérifier :

- Connexion Redis.
- Disponibilité Redis.
- Connexion Redpanda.
- Disponibilité du cluster.
- Existence des topics requis.
- Configuration des permissions.
- Possibilité de publier et consommer un message de test si nécessaire.

## 18.7. Comportement en cas d'échec

Si une dépendance indispensable est indisponible :

- Le Bootstrap ne doit pas déclarer l'environnement prêt.
- Il doit produire un journal explicite.
- Il doit identifier le service défaillant.
- Il doit permettre une nouvelle tentative.
- Il ne doit pas laisser les services métier démarrer dans un état incohérent.

Le service Bootstrap doit pouvoir terminer son travail et laisser ensuite les autres services fonctionner normalement.

Il ne doit pas rester un verrou permanent empêchant l'exécution de l'application.

---

# 19. Découpage fonctionnel des services

L'architecture cible doit prévoir des services indépendants.

## 19.1. Service Identity

Responsabilités :

- Création des comptes.
- Authentification.
- Activation par e-mail.
- Gestion des pseudonymes.
- Gestion des mots de passe.
- Vérification des téléphones.
- Gestion des sessions.
- Gestion des rôles et permissions.
- Activation et désactivation des comptes.

## 19.2. Service Organization

Responsabilités :

- Départements.
- Communes.
- Quartiers.
- Points de distribution.
- Affectation des responsables.
- Affectation des agents.
- Relations territoriales.
- Historique des affectations.

## 19.3. Service Bot Main

Responsabilités :

- Interface de création d'acteurs.
- Initialisation des comptes.
- Sélection du type d'acteur.
- Collecte des informations autorisées.
- Association aux structures territoriales.
- Déclenchement des e-mails d'activation.
- Transmission des demandes aux services concernés.

Bot Main ne doit pas contourner les permissions du service Identity.

## 19.4. Service Product Catalog

Responsabilités :

- Création des produits.
- Gestion des familles.
- Gestion des variantes commerciales.
- Unités.
- Conditionnements.
- Codes QR.
- Codes-barres.
- Prix.
- Historique des prix.
- Disponibilité commerciale.

## 19.5. Service Procurement

Responsabilités :

- Fournisseurs.
- Approvisionnements.
- Factures d'achat.
- Lignes de facture.
- Lots.
- Coûts.
- Validation des achats.
- Transmission des entrées de stock.

## 19.6. Service Inventory

Responsabilités :

- Stocks.
- Emplacements.
- Lots.
- Transferts.
- Réceptions.
- Sorties.
- Réservations.
- Inventaires.
- Ajustements.
- Pertes.
- Traçabilité.

## 19.7. Service Orders

Responsabilités :

- Paniers.
- Commandes.
- Validation.
- Préparation.
- Acheminement.
- Disponibilité au point.
- Retrait.
- Annulation.
- Historique.

## 19.8. Service Sales

Responsabilités :

- Espaces de vente.
- Enregistrement des ventes.
- Identification des produits.
- Calcul des prix.
- Factures de vente.
- Justificatifs.
- Historique des ventes.
- Transfert des événements au stock et à la comptabilité.

## 19.9. Service Merchant Management

Responsabilités :

- Gestion des commerçants.
- Recrutement.
- Contrats.
- Négociation des montants initiaux.
- Mise à disposition.
- Régimes de vente à crédit et consignation.
- Inventaires.
- Suivi des obligations.
- Demandes de renouvellement.
- Suivi des performances.

## 19.10. Service Payments

Responsabilités :

- Wave.
- Orange Money.
- QR codes de paiement.
- Références de transactions.
- Confirmation.
- Remboursement.
- Rapprochement.
- Historique.
- Gestion des erreurs.

## 19.11. Service Cash Management

Responsabilités :

- Caisses des points.
- Recettes quotidiennes.
- Reversements.
- Réception par le responsable de quartier.
- Écarts de caisse.
- Clôtures journalières.
- Historique des versements.

## 19.12. Service Credit

Responsabilités :

- Plafonds.
- Prêts.
- Échéances.
- Remboursements.
- Progression.
- Retards.
- Rétrogradations.
- Blocages.
- Historique de crédit.

## 19.13. Service Accounting

Responsabilités :

- Journal comptable.
- Écritures.
- Créances.
- Dettes.
- Valorisation des stocks.
- Liquidités.
- Charges.
- Résultats.
- Rapports.
- Tableaux de bord.
- Historique financier.

Ce service doit être indépendant et recevoir les événements des autres services.

## 19.14. Service Notification

Responsabilités :

- E-mails.
- Notifications applicatives.
- WhatsApp selon intégration disponible.
- Notifications de commande.
- Notifications de paiement.
- Notifications de retrait.
- Notifications d'échéance.
- Notifications d'incident.

## 19.15. Service Document

Responsabilités :

- Génération des factures.
- Génération des contrats.
- Génération des reçus.
- Génération des rapports.
- Stockage dans SeaweedFS.
- Gestion des métadonnées.
- Distribution des liens de consultation autorisés.

---

# 20. Gestion des commandes : états et transitions

Le système doit utiliser des états explicites.

Exemple de cycle de vie :

- `draft`
- `submitted`
- `pending_review`
- `approved`
- `rejected`
- `preparing`
- `ready_for_dispatch`
- `in_transit`
- `received_at_point`
- `awaiting_payment`
- `paid`
- `ready_for_pickup`
- `collected`
- `cancelled`
- `refunded`

Toutes les transitions doivent être contrôlées par des règles métier.

Une commande ne doit pas être marquée comme retirée avant la confirmation de remise.

Une commande payée ne doit pas être considérée comme livrée automatiquement.

Les paiements, la préparation et la remise doivent rester des événements distincts.

---

# 21. Sécurité et permissions

## 21.1. Contrôle d'accès

Toutes les opérations doivent être contrôlées côté serveur.

Le masquage d'un bouton dans l'application ne constitue pas une protection suffisante.

Chaque service doit vérifier les permissions nécessaires.

## 21.2. Principe du moindre privilège

Chaque acteur ne doit accéder qu'aux données nécessaires à son activité.

Exemples :

- Un agent de terrain ne voit pas les mots de passe des clients.
- Un responsable de point ne peut pas modifier les comptes d'autres quartiers.
- Un responsable de quartier ne peut gérer que son périmètre.
- Un commerçant ne consulte que ses propres marchandises et opérations.
- Un client ne consulte que ses propres commandes et paiements.
- Les opérations comptables sensibles sont réservées aux profils habilités.

## 21.3. Journal d'audit

Toute opération sensible doit être historisée :

- Création.
- Modification.
- Validation.
- Annulation.
- Désactivation.
- Activation.
- Transfert.
- Paiement.
- Remboursement.
- Ajustement.
- Inventaire.
- Modification de plafond.
- Modification de prix.

Le journal doit contenir :

- Identifiant de l'acteur.
- Action.
- Ressource concernée.
- Date et heure.
- Valeur précédente si pertinente.
- Nouvelle valeur.
- Motif.
- Référence de corrélation.
- Origine de la requête.

Les mots de passe, secrets et données d'authentification ne doivent jamais apparaître dans les journaux.

---

# 22. Cohérence transactionnelle et communication interservices

## 22.1. Principe

Les services peuvent posséder leurs propres bases ou schémas de données.

Ils doivent cependant maintenir une cohérence globale.

Un service ne doit pas modifier directement les tables internes d'un autre service.

Les interactions doivent passer par les API ou les événements prévus.

## 22.2. Événements et transactions

Pour éviter qu'une transaction métier soit validée sans que son événement soit publié, prévoir un mécanisme de type Transactional Outbox dans les services concernés.

Exemple :

1. Une facture est validée dans PostgreSQL.
2. La transaction enregistre la facture et l'événement à publier.
3. Un processus publie l'événement dans Redpanda.
4. Les autres services consomment l'événement.
5. Chaque consommateur enregistre son traitement.

## 22.3. Idempotence

Chaque événement et chaque opération sensible doivent posséder un identifiant unique.

Le système doit empêcher :

- La création répétée d'une même vente.
- Le double enregistrement d'un paiement.
- La double entrée de stock.
- Le double remboursement.
- La double écriture comptable.

## 22.4. Gestion des erreurs

Les services doivent prévoir :

- Réessais contrôlés.
- Délais d'attente.
- Gestion des messages invalides.
- File de messages en échec.
- Journalisation.
- Alertes.
- Procédures de reprise.

Les opérations financières ne doivent jamais être considérées comme réussies simplement parce qu'une requête HTTP a été envoyée.

---

# 23. Modèle de données fonctionnel

Les entités suivantes constituent une base de conception. Elles ne représentent pas nécessairement les noms définitifs des tables.

## 23.1. Identité et organisation

- `users`
- `user_profiles`
- `user_emails`
- `phone_verifications`
- `roles`
- `permissions`
- `user_roles`
- `departments`
- `communes`
- `neighborhoods`
- `distribution_points`
- `organizational_assignments`
- `customer_point_affiliations`
- `account_activation_tokens`

## 23.2. Produits

- `product_families`
- `products`
- `product_variants`
- `product_identifiers`
- `product_units`
- `unit_conversions`
- `product_prices`
- `product_price_history`
- `product_packaging`

## 23.3. Approvisionnement

- `suppliers`
- `purchase_invoices`
- `purchase_invoice_lines`
- `purchase_lots`
- `purchase_expenses`
- `supplier_payments`

## 23.4. Stock

- `stock_locations`
- `stock_balances`
- `stock_movements`
- `stock_reservations`
- `stock_transfers`
- `stock_transfer_lines`
- `stock_inventories`
- `stock_inventory_lines`
- `stock_adjustments`
- `stock_losses`

## 23.5. Commandes et ventes

- `carts`
- `cart_items`
- `orders`
- `order_items`
- `order_status_history`
- `sales`
- `sale_items`
- `sales_invoices`
- `sales_invoice_lines`
- `customer_receipts`

## 23.6. Commerçants

- `merchants`
- `merchant_contracts`
- `merchant_credit_terms`
- `merchant_stock_allocations`
- `merchant_stock_movements`
- `merchant_inventories`
- `merchant_sales`
- `merchant_consumptions`
- `merchant_losses`
- `merchant_repayments`
- `merchant_limit_history`
- `merchant_trust_assessments`

## 23.7. Paiements et caisse

- `payment_accounts`
- `payments`
- `payment_transactions`
- `payment_confirmations`
- `refunds`
- `point_cash_sessions`
- `point_cash_movements`
- `daily_cash_closings`
- `cash_deposits`
- `cash_discrepancies`

## 23.8. Crédit client

- `credit_accounts`
- `credit_applications`
- `credit_contracts`
- `credit_loans`
- `credit_repayments`
- `credit_due_dates`
- `credit_limit_history`
- `credit_delinquencies`
- `credit_restrictions`
- `credit_progression_history`

## 23.9. Comptabilité

- `accounting_accounts`
- `accounting_journals`
- `accounting_entries`
- `accounting_entry_lines`
- `financial_transactions`
- `receivables`
- `payables`
- `expenses`
- `cash_accounts`
- `financial_periods`
- `stock_valuations`
- `accounting_reconciliations`

## 23.10. Documents et audit

- `documents`
- `document_versions`
- `document_links`
- `audit_logs`
- `outbox_events`
- `processed_events`

---

# 24. API et contrats interservices

Les services doivent exposer des API documentées et versionnées.

Exemples de domaines d'API :

### Identité

- `POST /api/v1/accounts`
- `POST /api/v1/accounts/activate`
- `POST /api/v1/accounts/disable`
- `POST /api/v1/phone-verifications`
- `POST /api/v1/phone-verifications/confirm`

### Organisation

- `POST /api/v1/distribution-points`
- `GET /api/v1/distribution-points/{id}`
- `POST /api/v1/organizational-assignments`

### Produits

- `POST /api/v1/products`
- `GET /api/v1/products`
- `POST /api/v1/products/{id}/variants`
- `POST /api/v1/products/{id}/identifiers`
- `PUT /api/v1/products/{id}/prices`

### Approvisionnement

- `POST /api/v1/purchase-invoices`
- `POST /api/v1/purchase-invoices/{id}/lines`
- `POST /api/v1/purchase-invoices/{id}/validate`

### Stock

- `GET /api/v1/stock`
- `POST /api/v1/stock/transfers`
- `POST /api/v1/stock/inventories`
- `POST /api/v1/stock/adjustments`

### Commandes

- `POST /api/v1/orders`
- `GET /api/v1/orders/{id}`
- `POST /api/v1/orders/{id}/approve`
- `POST /api/v1/orders/{id}/prepare`
- `POST /api/v1/orders/{id}/receive-at-point`
- `POST /api/v1/orders/{id}/collect`

### Ventes

- `POST /api/v1/sales`
- `GET /api/v1/sales/{id}`
- `POST /api/v1/sales/{id}/validate`
- `GET /api/v1/sales/{id}/invoice`

### Paiements

- `POST /api/v1/payments`
- `GET /api/v1/payments/{id}`
- `POST /api/v1/payments/{id}/confirm`
- `POST /api/v1/payments/{id}/refund`

### Commerçants

- `POST /api/v1/merchants`
- `POST /api/v1/merchants/{id}/allocation-requests`
- `POST /api/v1/merchants/{id}/allocations`
- `POST /api/v1/merchants/{id}/inventories`
- `GET /api/v1/merchants/{id}/account`

### Comptabilité

- `GET /api/v1/accounting/dashboard`
- `GET /api/v1/accounting/stock-valuation`
- `GET /api/v1/accounting/cash-position`
- `GET /api/v1/accounting/receivables`
- `GET /api/v1/accounting/payables`
- `GET /api/v1/accounting/results`

Ces routes constituent des exemples de contrats. Leur implémentation définitive doit respecter les responsabilités de chaque service.

---

# 25. Notifications

Le système doit informer les acteurs aux moments importants.

## Clients directs

- Compte créé.
- Lien d'activation envoyé.
- Activation réussie.
- Vérification téléphonique nécessaire.
- Commande reçue.
- Commande validée.
- Commande préparée.
- Commande arrivée au point.
- Paiement confirmé.
- Commande disponible.
- Facture disponible.

## Responsables de point

- Nouvelle commande.
- Paiement reçu.
- Commande à préparer.
- Commande à remettre.
- Stock insuffisant.
- Clôture quotidienne à effectuer.
- Reversement attendu.

## Responsables de quartier

- Nouvelle demande de commerçant.
- Demande d'allocation.
- Inventaire à réaliser.
- Paiement commerçant attendu.
- Reversement quotidien attendu.
- Écart de caisse.
- Compte à activer ou désactiver.
- Incident opérationnel.

## Commerçants

- Marchandises allouées.
- Stock disponible.
- Inventaire prévu.
- Échéance de paiement.
- Retard.
- Demande de renouvellement.
- Modification du plafond.

## Gérant et responsables supérieurs

- État des stocks.
- Évolution des ventes.
- Alertes financières.
- Retards de paiement.
- Pertes.
- Anomalies.
- Résultats périodiques.

---

# 26. Tableaux de bord

## 26.1. Gérant de département

Le tableau de bord doit présenter :

- Situation globale du département.
- Chiffre d'affaires.
- Valeur des stocks.
- Valeur des créances.
- Liquidités.
- Dettes.
- Résultats.
- Performances des communes.
- Approvisionnements.
- Dépenses.
- Alertes.

## 26.2. Responsable de commune

Il doit consulter :

- Quartiers.
- Points actifs.
- Ventes par quartier.
- Disponibilité des produits.
- Stocks.
- Créances.
- Incidents.
- Performances territoriales.

## 26.3. Responsable de quartier

Il doit consulter :

- Points de distribution.
- Responsables de point.
- Agents de terrain.
- Clients affiliés.
- Commerçants.
- Demandes de marchandises.
- Stocks délégués.
- Paiements.
- Reversements.
- Inventaires.
- Écarts.
- Comptes à activer ou désactiver.

## 26.4. Responsable de point

Il doit consulter :

- Commandes de ses clients.
- État des préparations.
- Produits attendus.
- Produits disponibles.
- Ventes réalisées.
- Paiements reçus.
- Factures.
- Caisse.
- Reversements.
- Clients affiliés.

## 26.5. Commerçant

Il doit consulter :

- Stock reçu.
- Stock restant.
- Ventes ou consommations.
- Historique.
- Dette.
- Paiements.
- Échéances.
- Plafond.
- Demandes de réapprovisionnement.

## 26.6. Client direct

Il doit consulter :

- Catalogue.
- Prix applicables.
- Panier.
- Commandes.
- Paiements.
- Factures.
- Point de rattachement.
- Crédit éventuel.
- Historique.

---

# 27. Exigences de fiabilité et de performance

## 27.1. Disponibilité

Les services critiques doivent être surveillés.

Une panne d'un service non critique ne doit pas provoquer la perte des données d'un autre service.

## 27.2. Sauvegardes

Prévoir :

- Sauvegardes PostgreSQL.
- Sauvegardes ArangoDB.
- Sauvegardes des métadonnées.
- Protection des fichiers SeaweedFS.
- Sauvegardes de configuration.
- Procédures de restauration.
- Tests réguliers de restauration.

## 27.3. Observabilité

Chaque service doit exposer :

- État de santé.
- État de disponibilité.
- Métriques.
- Journaux structurés.
- Erreurs.
- Temps de réponse.
- État des connexions.
- État des consommateurs Redpanda.

Les événements doivent pouvoir être suivis à travers les services grâce à des identifiants de corrélation.

## 27.4. Séparation des environnements

Prévoir au minimum :

- Développement.
- Test.
- Préproduction.
- Production.

Les données réelles ne doivent pas être copiées dans un environnement de test sans politique de protection adaptée.

---

# 28. Scénarios métier de référence

## Scénario A : achat de marchandises

1. Le gérant crée une facture.
2. Il sélectionne le fournisseur.
3. Il ajoute les produits.
4. Il renseigne les conditionnements.
5. Le système calcule les quantités normalisées.
6. Le gérant renseigne les prix d'achat.
7. Il renseigne les prix de vente par catégorie.
8. Il valide la facture.
9. Le stock général est augmenté.
10. Le module comptable reçoit les événements.
11. La valeur des stocks est actualisée.

## Scénario B : commande d'un client direct

1. Le client consulte le catalogue.
2. Il ajoute des produits au panier.
3. Il valide la commande.
4. Le système identifie son point de rattachement.
5. Le responsable de point reçoit la commande.
6. Il vérifie la disponibilité.
7. La commande est validée.
8. Les produits sont préparés.
9. Ils sont acheminés vers le point.
10. Le responsable confirme leur réception.
11. Le client reçoit une notification.
12. Le client se présente.
13. Il paie.
14. Le paiement est confirmé.
15. Le responsable remet les produits.
16. La vente et les mouvements de stock sont enregistrés.
17. La comptabilité est actualisée.

## Scénario C : achat immédiat dans un point

1. Le client se présente au point.
2. Le responsable recherche ou scanne les produits.
3. Il vérifie le stock réellement disponible.
4. Il crée la vente.
5. Le système calcule le montant.
6. Le client paie.
7. Le paiement est confirmé.
8. Le responsable remet les produits.
9. La facture est générée.
10. Le stock est diminué.
11. Les recettes sont intégrées à la caisse.

## Scénario D : ouverture d'un commerçant

1. Le responsable de quartier identifie un commerçant.
2. Il se rend dans son établissement.
3. Il évalue ses besoins.
4. Il discute des conditions.
5. Il négocie le montant initial de marchandises.
6. Il définit le régime contractuel.
7. Il fait signer le contrat.
8. Le compte est créé.
9. Le commerçant finalise son inscription.
10. Le responsable valide l'affiliation.
11. Les marchandises sont allouées.
12. Le stock et l'obligation financière sont enregistrés.

## Scénario E : renouvellement d'un commerçant

1. Le commerçant signale un besoin de réapprovisionnement.
2. Le responsable de quartier examine la demande.
3. Un inventaire est organisé.
4. Les marchandises restantes sont vérifiées.
5. Les ventes ou consommations sont rapprochées.
6. Les pertes et anomalies sont identifiées.
7. Les sommes dues sont calculées.
8. Le commerçant règle sa dette exigible.
9. Le paiement est confirmé.
10. La situation est actualisée.
11. Le responsable examine la demande de réapprovisionnement.
12. Une nouvelle allocation est validée si les conditions sont remplies.

## Scénario F : clôture quotidienne d'un point

1. Le responsable de point consulte ses ventes.
2. Le système calcule les recettes.
3. Les paiements sont rapprochés.
4. Le responsable vérifie les sommes.
5. Il effectue le reversement au responsable de quartier.
6. Le responsable de quartier confirme la réception.
7. Le système enregistre le versement.
8. Les éventuels écarts sont signalés.
9. La journée est clôturée.

## Scénario G : progression du crédit client

1. Le client dispose d'un plafond autorisé.
2. Il effectue un prêt.
3. Une échéance est définie.
4. Il rembourse intégralement dans les délais.
5. Le système enregistre la conformité.
6. Le processus se répète jusqu'à trois remboursements consécutifs conformes.
7. Le client demande une augmentation.
8. Le système vérifie son historique.
9. La demande est examinée.
10. Le plafond peut augmenter de 5 000 FCFA.
11. Le nouveau plafond est enregistré.
12. Le compteur repart de zéro.

---

# 29. Règles métier non négociables

Les règles suivantes doivent être respectées dans toute l'implémentation.

1. Un produit peut exister sans être en stock.
2. Un produit vendu dans un format distinct doit disposer d'une référence commerciale spécifique.
3. Les unités d'achat, de stock et de vente doivent être séparées.
4. Les conversions doivent être explicites.
5. Les coûts d'achat doivent être historisés.
6. Les prix dépendent de la catégorie commerciale.
7. Le serveur détermine le prix applicable.
8. Un client direct est affilié à un seul point actif.
9. L'agent de terrain ne connaît ni le pseudonyme, ni le mot de passe, ni le téléphone du client lors de la création initiale.
10. Le client finalise lui-même son inscription.
11. Les responsables de quartier gèrent les agents et responsables de point de leur territoire.
12. Les stocks physiques doivent être représentés par emplacement.
13. Tout déplacement de marchandises génère un mouvement.
14. Les commerçants disposent d'un espace de suivi de leur activité.
15. La vente à crédit et la consignation sont deux régimes différents.
16. Le montant initial des commerçants est défini par négociation avec le responsable de quartier.
17. Les transformateurs ont un plafond maximal de 1 000 000 FCFA.
18. Les revendeurs directs ont un plafond maximal de 5 000 000 FCFA.
19. Trois règlements professionnels consécutifs dans les délais peuvent ouvrir droit à une progression de 10 000 FCFA, sur demande et validation.
20. Le plafond du crédit client direct est de 150 000 FCFA.
21. Le crédit client direct commence à 5 000 FCFA et progresse par paliers de 5 000 FCFA.
22. Le crédit client direct exige trois remboursements consécutifs complets et ponctuels pour être éligible à une augmentation.
23. Chaque prêt possède sa propre échéance contractuelle.
24. La durée maximale d'un prêt client direct est de 45 jours.
25. Les rétrogradations commencent après l'échéance contractuelle.
26. Les rétrogradations du crédit client direct se font par paliers de 5 000 FCFA tous les 15 jours de retard supplémentaires.
27. Le plafond du crédit client direct ne descend pas sous 5 000 FCFA avant blocage.
28. Les paiements reçus au point doivent être enregistrés.
29. Les recettes des points doivent être reversées quotidiennement au responsable de quartier.
30. Toute entrée ou sortie d'argent doit être affectée à une opération.
31. La comptabilité doit être alimentée par les événements des services.
32. Les écritures comptables validées ne doivent pas être supprimées ou modifiées silencieusement.
33. Les factures doivent être conservées et traçables.
34. Les fichiers sont stockés dans SeaweedFS.
35. PostgreSQL constitue la base relationnelle transactionnelle.
36. ArangoDB gère les données et relations adaptées à son modèle multi-modèle.
37. Redis assure les fonctions de cache et de données temporaires.
38. Redpanda assure la communication événementielle interservices.
39. Bootstrap vérifie et initialise l'infrastructure avant le démarrage des services métier.
40. Les services ne doivent pas contourner les permissions des autres services.

---

# 30. Points à préciser avant la mise en production

Les éléments suivants doivent être définis dans les contrats techniques et les politiques opérationnelles avant leur activation définitive.

- Méthode comptable de valorisation des stocks : FIFO ou coût moyen pondéré.
- Politique de remboursement et de réactivation après blocage définitif d'un crédit client.
- Conditions détaillées des contrats de consignation.
- Conditions détaillées des contrats de vente à crédit professionnels.
- Durées et fréquences d'inventaire par catégorie de commerçant.
- Gestion des pertes, casses et marchandises périmées.
- Politique de retours clients.
- Procédures de remboursement des commandes.
- Conditions de validation des paiements Wave et Orange Money.
- Modalités techniques de reversement des recettes.
- Règles de transfert des marchandises entre entrepôts et points.
- Gestion des produits transformés ou reconditionnés.
- Gestion des taxes et obligations comptables applicables.
- Politique de conservation des documents.
- Politique de sauvegarde et de restauration.
- Gestion des conflits entre événements distribués.
- Gestion des indisponibilités temporaires des services de paiement.
- Définition des indicateurs de performance des responsables et commerçants.

Ces points ne doivent pas être remplacés par des hypothèses arbitraires dans le code. Ils doivent être configurables ou faire l'objet d'une décision métier documentée.

---

# 31. Ordre recommandé de développement

Le développement doit suivre les dépendances métier et techniques.

## Phase 1 — Infrastructure commune

- Environnement conteneurisé.
- PostgreSQL.
- ArangoDB.
- SeaweedFS.
- Redis.
- Redpanda.
- Bootstrap.
- Gestion des migrations.
- Logs et observabilité.
- Configuration et secrets.

## Phase 2 — Identité et organisation

- Comptes.
- Activation e-mail.
- Vérification téléphonique.
- Rôles.
- Permissions.
- Départements.
- Communes.
- Quartiers.
- Points.
- Affectations.
- Bot Main.

## Phase 3 — Catalogue et approvisionnement

- Fournisseurs.
- Produits.
- Familles.
- Variantes.
- Unités.
- Conversions.
- Prix.
- Factures d'achat.
- Lots.
- Entrées de stock.

## Phase 4 — Gestion des stocks

- Emplacements.
- Stocks centraux.
- Stocks des points.
- Transferts.
- Réceptions.
- Inventaires.
- Ajustements.
- Pertes.
- Traçabilité.

## Phase 5 — Commandes et ventes

- Catalogue client.
- Panier.
- Commandes.
- Validation.
- Préparation.
- Acheminement.
- Retrait.
- Ventes directes.
- Factures de vente.
- Envoi des justificatifs.

## Phase 6 — Paiements et caisse

- Comptes Wave.
- Intégration des paiements.
- QR codes.
- Confirmation.
- Historique.
- Caisse des points.
- Reversements quotidiens.
- Rapprochement.

## Phase 7 — Commerçants

- Recrutement.
- Contrats.
- Négociation des allocations.
- Vente à crédit.
- Consignation.
- Espaces de vente.
- Consommation.
- Inventaires.
- Règlements.
- Packages de confiance.

## Phase 8 — Crédit client

- Plafonds.
- Prêts.
- Échéances.
- Remboursements.
- Progression.
- Retards.
- Rétrogradations.
- Blocages.

## Phase 9 — Comptabilité

- Journal comptable.
- Écritures.
- Valorisation.
- Liquidités.
- Créances.
- Dettes.
- Charges.
- Résultats.
- Tableaux de bord.
- Rapports périodiques.

## Phase 10 — Finalisation

- Tests fonctionnels.
- Tests d'intégration.
- Tests de charge.
- Tests de sécurité.
- Tests de restauration.
- Vérification des permissions.
- Vérification de la cohérence des stocks.
- Vérification de la cohérence comptable.
- Documentation des API.
- Déploiement progressif.

---

# 32. Objectif final

Y-Thioune doit devenir une infrastructure complète de gestion commerciale et de distribution.

Le système doit permettre à l'entreprise de connaître à tout moment :

- Ce qu'elle possède.
- Où se trouvent ses marchandises.
- À qui elles ont été confiées.
- Ce qui a été vendu.
- Ce qui a été consommé.
- Ce qui reste disponible.
- Ce qui a été payé.
- Ce qui reste dû.
- Ce qui a été dépensé.
- Ce qui a été encaissé.
- Ce qui a été reversé.
- Ce que chaque point a vendu.
- Ce que chaque commerçant doit.
- Ce que chaque quartier réalise.
- Quelle est la valeur globale de l'entreprise.

La plateforme doit relier les opérations physiques aux opérations numériques et financières.

Chaque produit, chaque mouvement, chaque vente, chaque paiement, chaque dette et chaque dépense doit pouvoir être retrouvé, expliqué et audité.

**La règle centrale de Y-Thioune est simple : aucune marchandise ne doit circuler sans traçabilité, aucun argent ne doit circuler sans justification et aucune opération ne doit échapper au suivi global de l'entreprise.**

# Annexe — Pile de données et préparation de la version 2

*Ajoutée le 2026-12-06. Décision du propriétaire. Règles communes : `readme_cons.md` §35.*

## Trois systèmes de données, propres à Y-Thioune

La pile Docker de Y-Thioune a **ses propres** instances. Aucune base n'est partagée avec un autre projet.

- **PostgreSQL** : la source de vérité, avec une base séparée pour la comptabilité. Toute écriture métier commence ici.
- **SeaweedFS**, bucket `ytioune-files` : tous les fichiers (images des produits, contrats des commerçants, factures, documents). Ce stockage est toujours actif (`YTI_STORAGE_BACKEND=s3` par défaut). Les fichiers sont servis par l'application après contrôle d'accès. Y-GPU les lit par un lien signé qui expire après 15 minutes (`/media/t`). À l'initialisation, les fichiers de l'ancien stockage local sont repris dans le bucket sans rien écraser.
- **ArangoDB**, base `ytioune` : les **relations entre entités**. C'est une projection de PostgreSQL, réconciliée par le worker toutes les `GRAPH_SYNC_SECONDS` (300 s par défaut) et reconstructible à tout moment. Une panne d'ArangoDB ne bloque aucune opération.

Identifiants dans `.env` (générés par `socle/integrate_datastack.py`, mode 600) : `YTI_SEAWEED_ACCESS_KEY`, `YTI_SEAWEED_SECRET_KEY`, `YTI_ARANGO_PASSWORD`. La configuration S3 de SeaweedFS (`seaweedfs-s3.local.json`) est générée et n'est pas versionnée. Les sauvegardes chiffrées comprennent PostgreSQL, le bucket et l'export JSONL du graphe.

## Graphe des relations (`services/graph.py`, graphe `ytioune`)

Le graphe ne contient aucune donnée personnelle : ni e-mail, ni téléphone, ni nom de personne, ni adresse, ni coordonnées, ni montant de paiement. Le test `tests/test_graph.py` le vérifie.

Sommets :

| Collection | Table source | Attributs copiés |
|---|---|---|
| `users` | `User` | state, commercial_category |
| `departments` | `Department` | name, code |
| `communes` | `Commune` | name, code |
| `quartiers` | `Quartier` | name, code |
| `points` | `Point` | code, name, active |
| `merchants` | `Merchant` | kind, activity, status |
| `contracts` | `MerchantContract` | regime, status, signed_at |
| `families` | `ProductFamily` | name, category |
| `products` | `Product` | name, sku, available, archived |
| `suppliers` | `Supplier` | name, active |
| `locations` | `StockLocation` | kind, name, active |
| `orders` | `Order` | number, category, status, created_at |
| `sales` | `Sale` | number, channel, category, status, created_at |

Arêtes :

| Relation | Sens | Source (clé → clé) |
|---|---|---|
| `in_department` | `communes` → `departments` | `Commune` (id → department_id) |
| `in_commune` | `quartiers` → `communes` | `Quartier` (id → commune_id) |
| `point_in` | `points` → `quartiers` | `Point` (id → quartier_id) |
| `affiliated` | `users` → `points` | `Affiliation` (customer_id → point_id) |
| `is_user` | `merchants` → `users` | `Merchant` (id → user_id) |
| `merchant_in` | `merchants` → `quartiers` | `Merchant` (id → quartier_id) |
| `served_by` | `merchants` → `points` | `Merchant` (id → contact_point_id) |
| `contracted` | `merchants` → `contracts` | `MerchantContract` (merchant_id → id) |
| `in_family` | `products` → `families` | `Product` (id → family_id) |
| `supplied` | `suppliers` → `products` | `Lot` (supplier_id → product_id) |
| `location_of_point` | `locations` → `points` | `StockLocation` (id → point_id) |
| `location_of_merchant` | `locations` → `merchants` | `StockLocation` (id → merchant_id) |
| `location_in` | `locations` → `departments` | `StockLocation` (id → department_id) |
| `stocked` | `locations` → `products` | `StockBalance` (location_id → product_id) |
| `ordered` | `users` → `orders` | `Order` (customer_id → id) |
| `order_at` | `orders` → `points` | `Order` (id → point_id) |
| `contains` | `orders` → `products` | `OrderLine` (order_id → product_id) |
| `sold_at` | `sales` → `points` | `Sale` (id → point_id) |
| `sold_to_merchant` | `sales` → `merchants` | `Sale` (id → merchant_id) |
| `sale_contains` | `sales` → `products` | `SaleLine` (sale_id → product_id) |
| `fulfils` | `sales` → `orders` | `Sale` (id → order_id) |

Lecture des relations : `graph.neighbors("<collection>", "<id>", depth)`.

## Version 2 : architecture hexagonale

La version 2 réorganisera Y-Thioune en ports et adaptateurs, selon la cible commune de `readme_cons.md` §35.4 :
- `domain/` : règles métier en Python pur ;
- `application/` : cas d'usage ;
- `ports/` : interfaces ;
- `adapters/` : PostgreSQL, SeaweedFS, ArangoDB, Y-GPU, paiements, e-mail, comptabilité, web.

Pour la migration :
- le module de stockage actuel devient l'adaptateur SeaweedFS du port `FileStore` ;
- `services/graph.py` devient la déclaration du graphe côté domaine et l'adaptateur ArangoDB du port `RelationGraph` ;
- les modules `services/*.py` se répartissent entre `domain/` et `application/` ;
- les tests actuels restent le filet de sécurité de la migration.

La pile de données ne change pas.
