# 📝 Rendu de l'équipe

> Chaque section est rédigée par le(s) titulaire(s) du rôle, **dans une PR relue par un autre
> membre**. Réponses courtes et précises : 3 à 6 lignes, avec une commande ou un extrait de
> code quand c'est utile. Le post-mortem est rédigé ensemble.

**Équipe** : solo, Ilyas ABBAS (@ilyas1975), les 4 rôles · **Dépôt** : https://github.com/ilyas1975/atelier-pipeline · **Release** : `v1.0.0`

---

## 1. Rôle API — @ilyas1975

**Q1.** Pourquoi `POST /upload` renvoie-t-il `202 Accepted` et pas `200 OK` ? Que doit faire le client ensuite ?

> …

**Q2.** Dans quel ordre l'API écrit-elle dans S3, DynamoDB et SQS ? Que se passerait-il si on envoyait le message SQS **avant** d'écrire `PENDING` ?

> …

**Q3.** Comment l'API obtient-elle ses identifiants AWS en compose, puis en Swarm ? Pourquoi garder un « repli » sur les variables d'environnement ?

> …

**Q4.** Comparez `docker history` de votre image avant / après le multi-stage. Qu'est-ce qui a disparu de l'image finale, et pourquoi la taille ne baisse-t-elle pas autant qu'espéré ?

> …

## 2. Rôle Worker — @ilyas1975

**Q1.** Que se passe-t-il si le worker plante **entre** `receive_message` et `delete_message` ? Le fichier est-il perdu ? Peut-il être traité deux fois ?

> …

**Q2.** Quelle différence faites-vous entre une erreur « définitive » (→ `FAILED`) et une erreur « passagère » (→ retry puis DLQ) ? Donnez un exemple de chaque.

> …

**Q3.** Pourquoi un long polling (`WaitTimeSeconds=10`) plutôt qu'une boucle `receive_message` + `sleep(1)` ?

> …

**Q4.** Avec 2 replicas du worker en Swarm, comment SQS évite-t-il qu'un même message soit traité par les deux en même temps ? Montrez-le avec une requête PromQL.

> …

## 3. Rôle Plateforme — @ilyas1975

**Q1.** Pourquoi le worker n'est-il **pas** sur le réseau `front` ? Quel risque concret cela évite-t-il ?

> …

**Q2.** Named volume ou bind mount : lequel avez-vous utilisé pour quoi, et pourquoi ?

> …

**Q3.** Pourquoi `docker stack deploy` a-t-il besoin d'une registry, alors que `docker compose` non ?

> …

**Q4.** Les Docker secrets n'existent qu'en mode Swarm. Où se trouve le secret dans le conteneur, et en quoi est-ce mieux qu'une variable d'environnement ?

> …

## 4. Rôle CI & Ops — @ilyas1975

**Q1.** Pourquoi scanner l'image **avant** de la pousser sur GHCR, et pas après ?

> …

**Q2.** Pourquoi la protection de `main` exige-t-elle le job `ci-ok` plutôt que directement `e2e` ? (Indice : que vaut un job *sauté* pour GitHub ?)

> …

**Q3.** Pourquoi Prometheus utilise-t-il `tasks.api` en Swarm et pas `api` ?

> …

**Q4.** Collez une capture (ou la requête PromQL) du panel Grafana le plus utile pendant `./scripts/load.sh`, et expliquez ce qu'il montre.

> …

## 5. Questions d'équipe

**E1.** Décrivez le rolling update de l'API (version affichée par `/healthz` avant/après) et le rollback sur l'image cassée : commandes, durée, y a-t-il eu une coupure ?

> Stack déployée par `./scripts/swarm-up.sh` : `pipeline_api 2/2`, `pipeline_worker 2/2`, `tests/e2e.sh` vert.
> Pendant toute la séquence, une boucle interrogeait `/healthz` toutes les 0,5 s.
>
> **Rolling update 1.0.0 → 1.1.0** (`docker service update --image localhost:5000/pipeline-api:1.1.0 pipeline_api`,
> environ 2 min build et push compris) : **253 requêtes, 253 × HTTP 200, aucune coupure**. Les réponses montrent
> les deux versions servies en même temps (51 × `1.0.0`, 1 × `1.1.0`, 28 × `1.0.0`, puis 173 × `1.1.0`) :
> c'est `order: start-first`, le nouveau replica démarre avant l'arrêt de l'ancien.
>
> **Rollback** sur une image dont la commande est `false` : `docker service inspect pipeline_api` affiche
> `rollback_completed localhost:5000/pipeline-api:1.1.0`. Le replica cassé n'a jamais passé son healthcheck,
> Swarm est revenu seul en 1.1.0 (`failure_action: rollback`) : **123 requêtes, 123 × HTTP 200**.
>
> **Sous charge** (`./scripts/load.sh 200 8`) : le premier essai a donné 47 × HTTP 500 sur 200 → issue #18,
> corrigée par #19 (tmpfs `/tmp` non inscriptible par l'uid 10001 en Swarm). Après correction : 200 × HTTP 202,
> et les 2 replicas du worker se partagent les jobs (`sum by (instance) (jobs_processed_total)` : 128 et 71).

**E2.** Quelle modification du contrat (`docs/CONTRAT.md`) avez-vous dû négocier entre rôles ? Lien vers l'issue ou la PR.

> Le contrat v1 (#4, PR #5) ne prévoyait pas de date dans le message SQS. En codant l'API, les tests fournis
> attendaient un champ `submitted_at` dans le message : le contrat est passé en **v1.1** dans la même PR que l'API
> (#11, commit `docs(docs): add submitted_at to the SQS message contract`). Côté Worker (#12), `submitted_at`
> est recopié dans l'item `DONE`, ce qui permet de mesurer le délai d'attente dans la queue.

**E3.** Quelle review vous a fait trouver un vrai problème ? Lien vers le commentaire.

> …

**E4.** Si vous deviez passer de 1 à 3 nœuds Swarm, que faudrait-il changer (registry, volumes, Floci…) ?

> …

## 6. Post-mortem d'incident (séquence 4)

| | |
|---|---|
| Issue | #… |
| PR de correction | #… |
| Détecté à / résolu à | … / … |

**Résumé** (2 lignes, compréhensible par un non-technicien) :

> …

**Chronologie** :

| Heure | Événement |
|---|---|
| | |

**Cause racine** (les « 5 pourquoi ») :

> …

**Ce qui a bien marché / ce qui a mal marché** :

> …

**Actions pour que ça ne se reproduise pas** (avec un responsable chacune) :

- [ ] …
