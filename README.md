# Maison d'incubation

> Plateforme de gestion d'activité de vente et de distribution, avec système de prêts de produits à paliers.

<!-- Emplacement réservé pour le logo -->
<p align="center">
  <img src="docs/assets/logo.png" alt="Logo Maison d'incubation" width="160" />
</p>

**Thème visuel :** une nuance de vert (teinte exacte à définir).
**Stack :** Python · Flask · architecture hexagonale · PostgreSQL · ArangoDB · SeaweedFS · Docker.

---

## Table des matières

1. [Présentation](#1-présentation)
2. [Acteurs et rôles](#2-acteurs-et-rôles)
3. [Droits d'accès par rôle](#3-droits-daccès-par-rôle)
4. [Points de vente](#4-points-de-vente)
5. [Clients](#5-clients)
6. [Système de prêts](#6-système-de-prêts)
7. [Niveau de confiance](#7-niveau-de-confiance)
8. [Tableau de bord et analyses](#8-tableau-de-bord-et-analyses)
9. [Architecture et stack technique](#9-architecture-et-stack-technique)
10. [Design et identité visuelle](#10-design-et-identité-visuelle)
11. [Installation et lancement](#11-installation-et-lancement)
12. [Points restant à définir](#12-points-restant-à-définir)

---

## 1. Présentation

**Maison d'incubation** est un site web de gestion d'activité de vente et de distribution. Il met en relation :

- des **points de vente**,
- des **responsables de points**,
- des **agents de terrain**,
- des **produits**,
- des **clients**,
- une équipe de **RH** et un **administrateur** qui pilotent l'ensemble.

Le système permet notamment :

- de gérer le stock global et les inventaires par point de vente ;
- d'enregistrer les ventes et les prêts de produits ;
- de suivre les paiements et le respect des délais ;
- de gérer automatiquement le **palier** de chaque client (de 15 000 F à 150 000 F) selon son comportement de paiement ;
- de limiter le volume total de prêts accordés à **un cinquième de l'actif global** ;
- de suivre le recrutement, la formation, l'intégration et l'évaluation du personnel de terrain ;
- de fournir des données socio-économiques sur la consommation à des comptes de consultation dédiés, avec export.

---

## 2. Acteurs et rôles

Le système comporte **quatre niveaux de responsabilité** et un type de compte de consultation, avec un **découpage strict** des responsabilités et des droits d'accès.

| Niveau | Rôle | Description |
|---|---|---|
| 1 | **Admin** | Accès à tout. Seul à pouvoir recruter un RH. Seul à pouvoir réhabiliter un client bloqué. |
| 2 | **RH** | Gère le stock global, la comptabilité, le recrutement, la formation, etc. |
| 3 | **Responsable de point** | Gère un point de vente : ventes, prêts, paiements. |
| 4 | **Agent de terrain** | Inscrit les nouveaux clients et valide leur compte. |
| - | **Extra** (3 comptes maximum) | Consulte et exporte les données socio-économiques. |

À ces rôles s'ajoutent les **clients**, qui ont un compte mais ne font pas partie du personnel.

### Chaîne de recrutement

```
Admin ──recrute──▶ RH ──recrutent──▶ Responsables de points
                                 └──▶ Agents de terrain
```

- Seul l'**admin** peut recruter un **RH**.
- Les **RH** gèrent le recrutement, la formation, l'intégration sur le terrain et l'évaluation des **responsables de points** et des **agents de terrain**.

---

## 3. Droits d'accès par rôle

### Admin
- Accès complet à toutes les fonctionnalités et à toutes les données.
- Recrutement des RH.
- **Réhabilitation des clients bloqués** (voir [6.6](#66-client-bloqué-et-réhabilitation)).

### RH
- Suivi du **stock global**.
- Suivi de la **comptabilité**.
- Suivi de la **cohérence** des données.
- Suivi des **inventaires** sur les points de vente.
- Suivi des **travaux des agents et des responsables**.
- Recrutement, formation, intégration sur le terrain et évaluation des responsables de points et des agents de terrain.
- Accès à un **tableau de bord** de synthèse.

### Responsable de point
- Effectuer une **vente**.
- **Accepter un prêt**, dans les limites du profil du client (voir [6.7](#67-conditions-pour-accorder-un-prêt)).
- Accéder aux **produits** de son point.
- Accéder aux **clients**.
- **Valider les paiements** (enregistrer les versements des clients).

### Agent de terrain
Droits volontairement limités :
- **Ajouter un nouveau client**.
- **Renseigner ses informations**.
- **Valider le compte** du client.

### Compte Extra
- **Maximum trois comptes** dans le système.
- Consultation des informations socio-économiques (voir [section 8](#8-tableau-de-bord-et-analyses)).
- **Export** des données et des rapports.

---

## 4. Points de vente

- Un point de vente est **créé** dans le système.
- Une fois créé, il doit être **lié** :
  - à un **responsable de point** ;
  - à des **produits**.
- Chaque point dispose d'un **inventaire** suivi par les RH.
- Les clients empruntent des produits **disponibles dans les points de vente**.

---

## 5. Clients

### Comptes clients
Les clients ont **un compte**. L'inscription **ne se fait pas librement** : elle n'est pas ouverte à tout le monde.

### Inscription
**Seuls les agents de terrain** peuvent inscrire un nouveau client. Informations à renseigner :

| Champ | Détail |
|---|---|
| Nom | |
| Prénom | |
| Adresse | |
| Photo de profil | Stockée sur SeaweedFS |
| Photo de carte d'identité | Stockée sur SeaweedFS |

Le compte est ensuite **validé** par l'agent de terrain. Un nouveau client démarre au **palier 0**.

> **Données sensibles :** les photos de carte d'identité sont des données personnelles sensibles. Leur accès doit être strictement restreint aux rôles qui en ont besoin, et leur stockage et leur transport doivent être protégés.

---

## 6. Système de prêts

### 6.1 Principe

Les clients peuvent **emprunter des produits** disponibles dans les points de vente. Le montant d'un prêt est exprimé en francs (F) et plafonné selon le **palier** du client.

- Un client ne peut avoir **qu'un seul prêt en cours** à la fois.
- Le **plafond de son palier** s'applique à ce prêt.
- Le montant d'un prêt ne dépasse **jamais 150 000 F**.

### 6.2 Les paliers

| Palier | Plafond du prêt | Remarque |
|---|---|---|
| **-1** | Aucun prêt | Client **bloqué** |
| **0** | 15 000 F | Palier de départ d'un nouveau client |
| **1** | 30 000 F | |
| **2** | 50 000 F | |
| **3** | 75 000 F | |
| **4** | 100 000 F | |
| **5** | 150 000 F | Palier maximum |

### 6.3 Délai et remboursement

- Le délai de remboursement est de **15 jours**, à compter de la **date de l'accord du prêt** (acceptation par le responsable de point).
- Une **marge de 3 jours** est tolérée, soit un maximum de **18 jours**.
- Le remboursement se fait en **plusieurs versements, libres** : le client paie le montant qu'il veut, à la date qu'il veut, ou règle tout en une seule fois. Le prêt doit être soldé dans le délai.
- Les versements sont enregistrés par le responsable de point (validation des paiements).

### 6.4 Progression de palier

- Un client monte d'un palier après **trois prêts consécutifs en règle**, c'est-à-dire soldés dans le délai de **15 jours**.
- La règle est **identique à chaque palier**.
- **Tout retard remet le compteur à zéro**, y compris un paiement dans la marge de 3 jours.

### 6.5 Retards : chronologie depuis l'accord du prêt

| Jour | Situation | Effet |
|---|---|---|
| 1 à 15 | En règle | Le prêt compte pour la progression |
| 16 à 18 | Marge de tolérance | Pas de rétrogradation. Si le prêt est soldé dans la marge : le client **garde son palier** mais le **compteur repart à 0** |
| Dès le jour 19 | Impayé hors délai | **Rétrogradation d'un palier** |
| Chaque semaine ensuite | Toujours impayé | **Un palier de moins**, jusqu'au palier 0 |
| Un mois après l'arrivée au palier 0, sans paiement | Impayé prolongé | **Palier -1 : client bloqué** |

**Exemple : client au palier 5 qui ne paie pas**

| Jour (depuis l'accord) | Palier |
|---|---|
| 19 | 4 |
| 26 | 3 |
| 33 | 2 |
| 40 | 1 |
| 47 | 0 |
| 77 (un mois plus tard) | -1 : bloqué |

### 6.6 Client bloqué et réhabilitation

- Au palier **-1**, le client **n'a plus le droit de contracter un prêt**.
- Seul l'**admin** peut le **réhabiliter**, et **uniquement après que le client a soldé sa dette**.
- Un client réhabilité **repart au palier 0**.

### 6.7 Conditions pour accorder un prêt

Le responsable de point accepte un prêt **uniquement si** :

1. le client n'est **pas bloqué** (palier 0 à 5) ;
2. le client n'a **aucun prêt en cours** ;
3. le montant demandé ne dépasse pas le **plafond de son palier** ;
4. les produits sont **disponibles** dans le point ;
5. la **limite globale** est respectée (voir 6.8).

### 6.8 Limite globale du volume de prêts

Le volume de prêts accordés est limité par l'**actif global** de l'activité :

```
actif global   = valeur du stock (au prix d'achat) + prêts en cours + liquidités restantes
plafond global = actif global / 5
```

Un nouveau prêt n'est accordé que si :

```
prêts en cours + montant du nouveau prêt  ≤  plafond global
```

Une fois ce plafond atteint, **aucun nouveau prêt** n'est accordé. La place se libère au fil des remboursements. Le système doit donc **estimer en continu** la valeur du stock, la somme des prêts en cours et le montant des liquidités.

### 6.9 Traitement automatique (conséquence technique)

Les rétrogradations hebdomadaires et le passage au palier -1 dépendent du temps qui passe, et non d'une action d'un utilisateur. Le système doit donc comporter un **traitement planifié** (par exemple quotidien) qui parcourt les prêts impayés et applique les règles de la section 6.5. Les règles elles-mêmes restent dans le domaine, indépendantes de l'outil de planification.

---

## 7. Niveau de confiance

Le niveau de confiance d'un client repose sur trois éléments :

- son **palier** (0 à 5) ;
- son **compteur de prêts consécutifs en règle** (0 à 3) ;
- son **blocage** éventuel (palier -1).

L'**assiduité** désigne le respect des délais de paiement : ce n'est pas un critère distinct.

---

## 8. Tableau de bord et analyses

### Tableau de bord RH
Vue de synthèse pour le suivi du stock global, de la comptabilité, de la cohérence, des inventaires par point et du travail des agents et responsables.

### Analyses socio-économiques (comptes Extra)
Les trois comptes Extra au maximum accèdent à des indicateurs tels que :

- le **pourcentage de personnes** achetant chaque produit, **par denrée** ;
- ces mêmes indicateurs **par semaine** et **par mois** ;
- le **besoin** sur chaque produit ;
- la **consommation par produit** ;
- d'autres indicateurs socio-économiques à préciser.

Ces comptes peuvent **exporter** les données et les rapports.

---

## 9. Architecture et stack technique

### 9.1 Stack

| Composant | Choix |
|---|---|
| Langage | **Python** |
| Interface et point d'entrée | **Flask** (un seul service) |
| Architecture | **Hexagonale** (ports et adaptateurs) |
| Base relationnelle | **PostgreSQL** |
| Base de graphes | **ArangoDB** |
| Stockage de fichiers | **SeaweedFS** |
| Conteneurisation | **Docker** |

Un **bootstrap** existe déjà : il initialise Flask, les conteneurs et Docker. Il reste à implémenter les fonctionnalités.

### 9.2 Un seul service, architecture hexagonale

L'application Flask sert à la fois l'interface et la logique. Flask n'est qu'un **adaptateur d'entrée** : le domaine et les cas d'usage ne dépendent ni de Flask, ni des bases de données.

```
        Adaptateurs d'entrée                      Adaptateurs de sortie
   ┌──────────────────────────┐            ┌──────────────────────────────┐
   │ Flask (pages, formulaires)│            │ PostgreSQL (dépôts)           │
   │ Traitement planifié       │            │ ArangoDB (relations, analyses)│
   └────────────┬─────────────┘            │ SeaweedFS (fichiers)          │
                │                          └───────────────▲──────────────┘
                ▼                                          │
        Ports d'entrée ──▶  CAS D'USAGE  ──▶ DOMAINE ──▶ Ports de sortie
                       (inscrire un client,   (paliers, délais,
                        accorder un prêt,      plafond global,
                        enregistrer un paiement) rétrogradations)
```

### 9.3 Répartition des données

| Stockage | Contenu |
|---|---|
| **PostgreSQL** | Données structurées et transactionnelles : comptes, points de vente, produits, stock, ventes, **prêts, paliers, compteurs, paiements** |
| **ArangoDB** | **Relations** entre acteurs (recrutement, rattachement des points, suivi des clients) et **analyses socio-économiques** des comptes Extra |
| **SeaweedFS** | Photos de profil et de carte d'identité |

### 9.4 Organisation du code (proposition, à adapter au bootstrap)

```
src/
├── domain/              # règles métier pures : paliers, délais, plafond global
│   ├── clients/
│   ├── prets/
│   ├── points_de_vente/
│   └── ...
├── application/         # cas d'usage et ports (interfaces)
└── adapters/
    ├── in/
    │   ├── web/         # Flask : routes, templates
    │   └── planifie/    # traitement planifié des retards
    └── out/
        ├── postgres/
        ├── arango/
        └── seaweedfs/
tests/
```

Les règles de la section 6 vivent dans `domain/prets/` sous forme de fonctions pures, testables sans base de données.

---

## 10. Design et identité visuelle

- **Nom :** Maison d'incubation
- **Couleur principale :** une nuance de **vert** (teinte exacte à définir)
- **Logo :** emplacement réservé, à fournir (`docs/assets/logo.png`)

---

## 11. Installation et lancement

### Prérequis

- Docker et Docker Compose.
- Aucune installation Python sur la machine hôte n'est nécessaire : toutes les
  dépendances sont installées dans l'image.

### Lancement

```bash
# Cloner le dépôt
git clone https://github.com/Ndiouroul/Y-Tioune.git
cd Y-Tioune

# Configuration (facultative : les valeurs par défaut fonctionnent en local)
cp .env.example .env

# Construire et lancer l'interface (port 5000)
docker compose up --build -d flask

# Vérifier
curl http://localhost:5000/health
```

L'application est ensuite disponible sur **http://localhost:5000/**.

Pour activer le **traitement planifié des retards** (README §6.9) en continu :

```bash
docker compose up -d scheduler
```

Le traitement peut aussi être déclenché manuellement depuis le tableau de bord
par un compte admin (bouton « Traiter les retards maintenant »).

### Comptes de démonstration

| Rôle | Identifiant | Mot de passe |
|---|---|---|
| Admin | `admin` | `admin123` |
| RH | `rh` | `rh123` |
| Responsable de point | `resp1` | `resp123` |
| Agent de terrain | `agent1` | `agent123` |
| Compte Extra | `extra1` | `extra123` |

Les clients disposent aussi d'un compte : l'identifiant est affiché lors de
l'inscription (`client<id>`) et le mot de passe initial est `client123`.

### Données

- **Par défaut** : base SQLite dans le volume `storage/` (`storage/ytioune.db`),
  ce qui permet de démarrer sans base externe.
- **PostgreSQL** : définir `DATABASE_URL` (ou `POSTGRES_DSN`) dans `.env`, par
  exemple `postgresql+psycopg2://cons:cons@postgres:5432/y_tioune`. Les tables
  sont créées automatiquement au démarrage.
- **SeaweedFS** : les photos de profil et de carte d'identité sont stockées dans
  le bucket `y-tioune-documents` (repli local dans `storage/uploads/` si
  SeaweedFS n'est pas joignable).
- **Redpanda / ArangoDB** : services du bootstrap, disponibles pour les
  traitements et analyses à venir.

### Tests rapides

```bash
# Les règles métier sont pures et testables sans base
python -c "from interface.domain.prets import *; print(palier_apres_retard(5, 77))"
```

---

## 12. Points restant à définir

- **Design** : teinte de vert, logo et identité visuelle définitive.
- **Installation et déploiement** : à documenter à partir du bootstrap.
- **Retour de palier après rétrogradation** : un client rétrogradé remonte-t-il uniquement par la règle des trois prêts consécutifs (hypothèse actuelle), ou peut-il retrouver son palier d'origine autrement ?
- **Ventes** : règles de la vente simple (hors prêt) : paiement comptant ou non, remises.
- **Liquidités** : comment le montant des liquidités restantes est-il saisi et mis à jour ?
- **Stock** : mouvements entre le stock global et les points de vente, et alimentation des inventaires.
- **Indicateurs socio-économiques** : liste exacte et formats d'export.
- **Alertes et notifications** : retards, plafond global proche, blocage d'un client.
- **Recrutement, formation et évaluation** : déroulement détaillé du suivi du personnel par les RH.
- **Pièces d'identité** : durée de conservation et règles d'accès précises.
