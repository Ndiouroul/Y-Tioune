# Y-Thioune — état de l'implémentation

Refonte complète sur l'architecture de Y-Shops (Flask 3, SQLAlchemy 2, PostgreSQL, service comptable
indépendant), charte bleue Cons. Sauvegarde de l'ancien code : `../Y-Tioune_backup_avant_refonte_2026-12-05.tar.gz`.

## Démarrage

```bash
cp .env.example .env      # remplir tous les secrets (voir commentaires)
docker compose up -d --build
# application : http://127.0.0.1:${APP_PORT:-5003}  (à placer derrière un reverse proxy HTTPS)
```

Le conteneur `bootstrap` s'exécute une fois : schéma opérationnel, compte de direction, rôle PostgreSQL
`ytioune_outbox_reader` (SELECT sur `outbox_events` uniquement), schéma comptable, topic Redpanda, bucket S3.

Tests : `docker run --rm -v "$PWD/app:/src:ro" -w /src -e PYTHONPATH=/src y-tioune/app:dev sh -c "pip install pytest && python -m pytest tests"`
(67 tests : parcours métier complets, comptabilité, sécurité, rendu de toutes les pages).

## Services (docker-compose.yml)

| Service | Rôle |
|---|---|
| `web` | Application (gunicorn), publiée sur 127.0.0.1 uniquement |
| `worker` | Retards de crédit, dettes commerçants en retard, relais outbox → Redpanda |
| `accounting` | API comptable interne (jeton `ACCOUNTING_API_TOKEN`), jamais publiée |
| `accounting-worker` | Consomme l'outbox en lecture seule, écritures chaînées, clôtures signées |
| `postgres`, `accounting-db` | Bases séparées (opérations / comptabilité), sans port publié |
| `redis`, `redpanda`, `seaweedfs` (profil `s3`) | Limiteurs de débit, événements, stockage objet |

Réseaux `backend` et `accounting` internes ; conteneurs applicatifs non-root, lecture seule, `cap_drop: ALL`,
`no-new-privileges`. Les secrets sont obligatoires (`${VAR:?}`) ; l'application refuse de démarrer en
production avec une configuration faible (`check_production`).

## Fonctionnalités

- **Organisation** : départements (dépôt central + transit), communes, quartiers, points de distribution.
- **Acteurs** (Bot Main) : création par la chaîne habilitée, lien d'activation à usage unique (haché),
  pseudo + mot de passe, profil, vérification du téléphone par code SMS ; validation des responsables de point
  et agents par le responsable de quartier ; désactivation / réactivation motivées ; rattachement des clients.
- **Catalogue** : unités, familles, prix par catégorie (direct / transformateur / revendeur) avec historique,
  conditionnements, règles de transformation (vrac → bouteilles), QR codes et étiquettes, scanner.
- **Achats** : fournisseurs, factures avec colis, répartition des frais au prorata, validation idempotente
  (lots + entrées de stock), paiement fournisseur, avances à justifier.
- **Stocks** : uniquement par mouvements, coût moyen pondéré, stock jamais négatif, transferts via transit
  (écart à la réception = perte tracée), pertes / casse / péremption, inventaires physiques avec régularisation.
- **Commandes** : panier, prix figé, machine d'états (§20), réservation au dépôt, préparation, expédition,
  réception au point, paiement, remise au client distincts.
- **Ventes au point** : uniquement sur le stock présent, prix calculé côté serveur, idempotentes, factures
  (lien privé, email, WhatsApp), annulation par contre-passation.
- **Paiements** : espèces, Wave, Orange Money (référence unique, « en vérification » jusqu'au webhook HMAC ou à
  la confirmation par un autre responsable), crédit, portefeuille GPU ; remboursements.
- **Caisse** : remise quotidienne déclarée par le point, réception par une autre personne, écarts justifiés,
  dépenses avec justificatif obligatoire dès 10 000 FCFA.
- **Commerçants** : revendeurs et transformateurs, régime A (vente à crédit) ou B (consignation), plafonds
  (1 M / 5 M), +10 000 après 3 règlements à temps, demandes de marchandises, espace `/commerce`.
- **Crédit client** : 5 000 → 150 000 FCFA, prêts ≤ 45 jours, rétrogradation de 5 000 par 15 jours de retard
  puis blocage, régularisation sans restauration automatique du plafond.
- **Comptabilité** (exigence commune Cons) : partie double, chaîne SHA-256, contre-passations, écritures
  manuelles justifiées, clôtures journalières signées HMAC, anomalies, tableaux de bord filtrés par périmètre.
- **Allocation GPU** (exigence commune) : contributions créditées par Workshop Cloud (jeton de service,
  idempotentes), portefeuille, retraits traités par la direction (recrédit en cas d'échec), paiement de commandes.
- **Gestion locale** (exigence commune) : appareils autorisés (jeton haché affiché une fois, révocable),
  instantané catalogue / tarifs / stock, synchronisation par lots idempotente, droits revérifiés à chaque appel.

## Sécurité

CSRF sur tous les formulaires ; CSP stricte (`script-src 'self'`), `frame-ancestors 'none'`, `no-store` sur
les espaces privés ; mots de passe et jetons hachés ; limitation de débit (connexion, OTP, réinitialisation)
via Redis ; contrôle de périmètre sur chaque action ; séparation des tâches (paiement mobile, caisse) ;
justificatifs privés lisibles uniquement s'ils sont rattachés à un objet du périmètre de l'utilisateur ;
fichiers envoyés vérifiés (extension + signature binaire + taille) ; redirections limitées au site ;
journal d'audit sans secrets ; comptabilité isolée en base séparée, accès en lecture seule à l'outbox.

## Non réalisé / à brancher

- Intégration réelle Wave / Orange Money (le webhook signé HMAC est prêt ; manquent les contrats et API).
- Fournisseur SMS réel (passerelle HTTP générique `SMS_GATEWAY_URL` ; en développement le code est journalisé).
- ArangoDB : non utilisé (aucun besoin identifié dans le cahier des charges).
- Application desktop / mobile hors connexion : l'API (`/api/v1/local/*`) est prête, le client reste à écrire.
