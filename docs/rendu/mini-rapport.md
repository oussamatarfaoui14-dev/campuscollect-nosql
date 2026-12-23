# CampusCollect

Mini-rapport du projet NoSQL · Oussama Tarfaoui, Abderrazaq Makran, Chahed Loussayef et Khaled Djait · Enseignant : M. Charroux

## 1. Objet de l'application

CampusCollect est une application de click & collect pour un campus. Un étudiant commande un repas dans un point de vente et le récupère à un créneau choisi. Le vendeur gère son catalogue et fait passer la commande à l'état prête, puis retirée.

L'application est découpée en quatre services programmés en Python (Flask), lancés dans des conteneurs séparés. Chacun possède sa propre base et aucun ne lit celle d'un autre.

| Service | Agrégat dont il est propriétaire | Réplique reçue par événements |
|---|---|---|
| Catalogue | Produit (prix, stock, réservations) | aucune |
| Commande | Commande (lignes, statut, total) | Produit |
| Notification | Notification (message à envoyer) | Commande |
| Statistique | Ventes par produit et par jour | Commande retirée |

## 2. Structures de données

**Agrégats.** Chaque agrégat est un document : il regroupe tout ce qui est modifié ensemble dans une même opération métier. Les lignes de la commande sont imbriquées dans le document, sans jointure. L'identifiant métier sert de `_id`.

```json
{ "_id": "p1", "produitId": "p1", "nom": "Sandwich poulet",
  "prixCentimes": 450, "stockDisponible": 4, "version": 1 }

{ "_id": "c1", "commandeId": "c1", "utilisateurId": "etu-123",
  "statut": "EN_PREPARATION",
  "lignes": [ { "produitId": "p1", "nomProduitAchat": "Sandwich poulet",
                "prixUnitaireCentimes": 450, "quantite": 2 } ],
  "montantTotalCentimes": 900, "version": 2 }
```

**Réplique.** Le service commande garde une copie locale du produit dans sa collection `replica`, pour répondre sans appeler le catalogue. Elle est créée par l'événement `ProduitCree` et mise à jour par `ProduitModifie` et `StockProduitModifie`, seulement si la version reçue est plus récente. Le prix d'une ligne achetée est au contraire figé : si le produit passe de 4,50 € à 6 €, la commande de deux repas reste à 9 €.

**Événement.** Chaque changement est publié sous forme d'un message JSON : `eventId`, `type`, `serviceEmetteur`, `serviceRecepteurs`, `agregatId` et `data` (l'état complet de l'agrégat avec sa version).

**Organisation dans les deux bases.**

| Base | Structure | Contenu |
|---|---|---|
| MongoDB `campuscollect_catalogue` | Collections `produit`, `reservation` | Agrégats du catalogue |
| MongoDB `campuscollect_commande` | Collections `commande`, `replica` | Commandes et répliques des produits |
| MongoDB `campuscollect_notification` | Collections `notification`, `replica` | Messages et répliques des commandes |
| MongoDB `campuscollect_statistique` | Collection `statistique` | Ventes par jour et par produit |
| MongoDB, dans chaque base | Collections `outbox`, `inbox` | Événements à publier, événements déjà traités |
| Redis | Stream `campuscollect:v2:events` | Journal des événements échangés |

## 3. Bases NoSQL utilisées et justification

**MongoDB, base orientée documents.** Elle stocke les agrégats et les répliques de chaque service. Nous l'avons choisie pour trois raisons. Un agrégat est déjà un document JSON avec des lignes imbriquées : MongoDB l'enregistre tel quel, sans le découper en tables. Un service lit toujours un agrégat entier par son identifiant, ce qui correspond à une lecture par `_id`. Enfin, MongoDB propose des transactions sur plusieurs documents : le service écrit le document et son événement ensemble (Transactional Outbox), donc un changement ne peut pas être enregistré sans son événement. Pour cela, MongoDB tourne en replica set à un nœud.

**Redis, base clé-valeur en mémoire.** Elle transporte les événements entre les services avec Redis Streams. Contrairement à une simple file, le Stream conserve les messages, chaque service les lit avec son propre groupe de consommateurs, et un message non acquitté est repris après une panne. C'est ce qui met à jour les répliques sans appel direct entre services. La première étape du projet (`scripts/demo_redis.py`) utilise aussi Redis comme magasin clé-valeur : agrégats en String JSON lus par leur clé, compteurs de ventes dans un Hash et classement des produits dans un Sorted set.

Les deux bases ont donc des rôles distincts : MongoDB garde l'état durable de chaque service, Redis fait circuler les changements.

## 4. Vérification

Le catalogue et la réplique du service commande renvoient le même produit après un changement de prix propagé par événement.

![Réponses HTTP du catalogue et de la réplique](captures/replique-catalogue.png)

Pendant un arrêt de Redis, le produit est enregistré dans MongoDB et son événement reste dans l'Outbox. À la reprise, il est publié et la réplique est créée.

![Sortie de la vérification de la panne et de la reprise](captures/reprise-redis.png)

Les 21 tests automatisés, le parcours HTTP complet et le scénario de panne Redis passent dans GitHub Actions avec MongoDB et Redis réels.

Dépôt Git : [github.com/oussamatarfaoui14-dev/campuscollect-nosql](https://github.com/oussamatarfaoui14-dev/campuscollect-nosql)
