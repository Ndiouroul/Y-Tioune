# Architecture & Spécifications — Plateforme E-Commerce Décentralisée & IA

Bienvenue dans la documentation complète de la plateforme e-commerce d'approvisionnement en denrées alimentaires. Ce document regroupe la structure technique, les workflows métiers, les règles de gouvernance, l'architecture d'IA conversationnelle ainsi que le module de comptabilité autonome.

---

## 1. Vue d'Ensemble & Vision

La plateforme est une application e-commerce décentralisée et intelligente conçue pour la vente en gros de denrées alimentaires. Elle s'organise autour d'unités territoriales découpées en **départements**, **communes**, **quartiers** et **points de revente/collecte**.

### Caractéristiques Principales
- **Architecture Microservices & Conteneurisée :** Déploiement via Docker et Docker Compose.
- **Gestion des Crédits Paliers :** Progression automatique de la capacité d'achat basée sur le remboursement ponctuel des commandes.
- **Assistant Virtuel IA :** Modèle conversationnel local ou déporté (serveur GPU sur adresse IP distante / Vast.ai) pour l'aide au panier et les informations produits.
- **Facturation Intelligente & Décompositions :** Conversion automatique des achats en gros (sacs, cartons) en unités de vente de base (kg, litres, pièces, sachets).
- **Module Comptabilité Dédié :** Microservice conteneurisé indépendant calculant en temps réel la valorisation globale de l'entreprise.

---

## 2. Infrastructure Technologique

```
+---------------------------------------------------------------------------------+
|                                 CONTENEURS DOCKER                               |
|                                                                                 |
|  +------------------+  +-------------------+  +------------------------------+  |
|  | Microservices    |  | Assistant IA      |  | Microservice                 |  |
|  | Core (Flask/Py)  |  | Proxy / Relais    |  | Comptabilité                 |  |
|  +--------+---------+  +---------+---------+  +--------------+---------------+  |
|           |                      |                           |                  |
+-----------|----------------------|---------------------------|------------------+
            |                      |                           |
            v                      v                           v
  +------------------+   +-------------------+   +------------------------------+
  | Persistance &    |   | Serveur GPU       |   | Flux Financiers              |
  | Événements       |   | Distant / IP      |   | Real-Time Consolidated       |
  | (PostgreSQL,     |   | (Vast.ai, Port    |   | Valuation                    |
  | ArangoDB, Redp.) |   | Mapping Docker)   |   +------------------------------+
  +------------------+   +-------------------+
```

- **Langage Backend :** Python (API REST Flask / Fast-HTTP)
- **Persistance des Données :**
  - **PostgreSQL :** Source de vérité relationnelle (comptes, transactions, factures, catalogues).
  - **ArangoDB :** Modélisation sous forme de graphes (relations hiérarchiques entre zones, utilisateurs et points).
  - **SeaweedFS :** Stockage d'objets distribué (factures scannées, reçus PDF, images produits).
- **Bus d'Événements :** **Redpanda** (Kafka-compatible) pour la messagerie asynchrone (création de comptes, mises à jour de stocks, transactions).

---

## 3. Hiérarchie des Comptes & Processus de Création

Le système applique une chaîne de création et de délégation de rôles stricte. 

```
  [ Bootstrap System ]
           │
           ▼
     (Compte Dash)  ◄─── Administrateur système (Maintenance infra)
           │
           ▼
    (Super Admin)   ◄─── Propriétaire / Créateur de la plateforme
           │
           ▼
(Gérant de Département)
           │
           ▼
(Responsable de Commune)
           │
           ▼
(Responsable de Quartier)
       ┌───┴────────────────────────┐
       ▼                            ▼
(Agent de Terrain)       (Responsable de Point)
       │                            │
       ▼                            ▼
 [ Client Final ]          [ Point de Revente ]
```

### Ordre d'Initialisation et Dérivation
1. **Bootstrap Initial :** Au lancement du système, le script de bootstrap génère le **Compte Dash** (Administrateur système).
2. **Super Admin :** Le compte Dash crée le premier **Super Admin** (Propriétaire de l'application).
3. **Gérant de Département :** Le Super Admin crée les Gérants de chaque département.
4. **Responsable de Commune :** Chaque Gérant de Département crée les Responsables des communes de son ressort.
5. **Responsable de Quartier :** Le Responsable de Commune crée les Responsables de Quartier.
6. **Double Rôle du Responsable de Quartier :** Le Responsable de Quartier est habilité à créer et administrer :
   - Les **Agents de Terrain** (chargés d'enrôler et de rattacher géographiquement les clients).
   - Les **Responsables de Point** (chargés de la tenue opérationnelle des points de collecte/revente).

### Processus de Vérification & Activation des Comptes
1. **Inscription / Ingestion :** Création du compte via l'adresse e-mail par l'autorité supérieure.
2. **Notification :** L'utilisateur reçoit un e-mail contenant un **lien de validation sécurisé**.
3. **Finalisation :** Le clic sur le lien redirige l'utilisateur vers la page de **finalisation du compte** (définition du mot de passe, informations personnelles, adresse et validation).

---

## 4. Flux Métiers & Workflows Opérationnels

### A. Processus de Commande Standard
1. **Création du profil :** L'agent de terrain inscrit le client et le rattache au point de revente local approprié.
2. **Passation :** Le client passe commande via l'interface web ou l'Assistant IA.
3. **Traitement Logistique :**
   - Le Responsable de Commune réceptionne l'ordre.
   - Déstockage de la réserve départementale/communale.
   - Acheminement du lot vers le point de collecte ciblé.
4. **Retrait & Clôture :** Le client retire son colis auprès du Responsable de Point et confirme la réception.

### B. Système de Prêt & Progression des Paliers

Pour encourager l'approvisionnement régulier, la plateforme propose un système de prêt évolutif.

- **Capital Initial :** Tout compte client éligible démarre avec une capacité de prêt de **5 000 FCFA**.
- **Paliers d'Élévation :** Augmentation de **5 000 FCFA** par palier jusqu'à un plafond maximal de **150 000 FCFA**.
- **Condition de Progression :** Finaliser et rembourser intégralement **3 commandes consécutives** sans aucun retard.
- **Sanctions & Régulation :**
  - *Retard de paiement :* Réinitialisation immédiate du compteur de progression du palier en cours.
  - *Non-paiement hebdomadaire :* Rétrogradation d'un ou plusieurs paliers.
  - *Défaut de 3 mois :* Blocage définitif du compte et suspension des facilités de crédit.

---

## 5. Facturation Intelligente & Gestion des Stocks

Pour pallier la disparité des conditionnements à l'achat en gros, le module de facturation applique une conversion automatique des unités.

### Workflow d'Approvisionnement
1. Le Gérant ou Responsable enregistre une facture d'achat fournisseur dans le module **Facturation**.
2. Il saisit le coût global de la facture et les éléments achetés (ex: 10 sacs d'oignons de 25 kg à 200 000 FCFA, 10 cartons de 25 sachets d'huile à 150 000 FCFA).
3. **Calcul Automatique du Prix Unitaire de Base :**
   $$\text{Prix Unitaire (kg)} = \frac{\text{Prix Total du Lot}}{\text{Nombre de Sacs} \times \text{Poids par Sac (kg)}}$$
   $$\text{Prix Unitaire (Sachet)} = \frac{\text{Prix Total du Lot}}{\text{Nombre de Cartons} \times \text{Nombre de Sachets par Carton}}$$
4. **Mise à Jour du Catalogue :** Les prix unitaires calculés sont immédiatement répercutés dans le catalogue client (prix au kg, au litre, au sachet ou à la pièce).

---

## 6. Assistant IA Conversationnel (GPU & Inférence)

L'assistant aide l'utilisateur à parcourir le catalogue, obtenir des informations sur les produits et composer son panier d'achat.

```
[ Client / WebUI ] ──(Prompt / Recommandation)──► [ Service Backend Flask ]
                                                         │
                                                         ▼
                                             [ Proxy de Communication ]
                                                         │
                                        ┌────────────────┴────────────────┐
                                        ▼                                 ▼
                             (Mode Local / Dev)               (Mode Production)
                             Ports Docker exposés             Serveur GPU Distant
                             localhost:8000/v1                IP Externe (ex: Vast.ai)
```

- **Déploiement Local (Dev) :** Communication réseau inter-conteneurs via les ports de l'instance Docker dédiée.
- **Déploiement Distant (Prod) :** Envoi des requêtes HTTP/gRPC sécurisées vers une instance avec accélération GPU hébergée chez un fournisseur externe (ex: Vast.ai).

---

## 7. Module Comptabilité Dédié

Le microservice de comptabilité s'exécute dans un conteneur isolé et écoute les événements transmis par Redpanda.

### Fonctionnalités
- **Suivi des Flux en Temps Réel :** Ingestion automatique de chaque facture fournisseur, prêt accordé, vente réalisée ou reçu émis.
- **Bilan de Valorisation Instantané ($V_{total}$) :**
  Calcul en temps réel de la valeur globale de l'entreprise à l'instant $T$ :

$$V_{total} = \text{Trésorerie Liquide} + \text{Encours des Prêts Clients} + \text{Valorisation des Stocks en Réserve}$$

---

## 8. Démarrage Rapide en Local

### Prérequis
- Docker Engine `>= 24.0` & Docker Compose `>= 2.20`

### Lancement des Services
```bash
# Clone du dépôt
git clone https://github.com/votre-organisation/ecommerce-platform.git
cd ecommerce-platform

# Lancement de la stack complète en local
docker-compose up -d --build
```

### Initialisation du Système (Bootstrap)
```bash
# Exécution du script de bootstrap pour créer le compte Dash initial
docker exec -it core-app-service python scripts/bootstrap.py
```