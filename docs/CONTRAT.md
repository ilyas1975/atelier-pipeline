# 📜 Contrat d'interface — v1.1

> Source de vérité partagée par l'API, le worker, la plateforme et la CI.
> Validé dans l'issue « Contrat d'interface v1 ». Toute modification ultérieure passe par une PR relue
> par les rôles concernés.
>
> Équipe solo (autorisée par l'enseignant) : les quatre rôles sont tenus par @ilyas1975.
>
> Validé par : API ☑ · Worker ☑ · Plateforme ☑ · CI & Ops ☑

## Ressources AWS (Floci)

| Élément | Valeur |
|---|---|
| Endpoint (dans le réseau Docker) | `http://floci:4566` |
| Région | `us-east-1` |
| Bucket S3 | `uploads` |
| Queue SQS | `jobs` (`VisibilityTimeout` par défaut : 30 s) |
| Dead-letter queue | `jobs-dlq`, `maxReceiveCount=3` (RedrivePolicy posée sur `jobs`) |
| Table DynamoDB | `results`, clé de partition `job_id` (type `S`), facturation `PAY_PER_REQUEST` |
| Clé S3 d'un fichier | `<job_id>/<filename>` (`filename` passé par `secure_filename`, `fichier` s'il est vide) |

## Message SQS (JSON, publié par l'API)

```json
{
  "job_id": "3f2b8c1e-5a7d-4e2b-9c1f-0a1b2c3d4e5f",
  "bucket": "uploads",
  "key": "3f2b8c1e-5a7d-4e2b-9c1f-0a1b2c3d4e5f/rapport.txt",
  "filename": "rapport.txt",
  "submitted_at": "2026-12-12T02:30:00+00:00"
}
```

Tous les champs sont des chaînes et sont obligatoires (`submitted_at` ajouté en v1.1 : attendu par
les tests de l'API, il permet au worker de mesurer le délai d'attente dans la queue). Le worker lit l'objet S3 à partir de `bucket` et `key`.

## Item DynamoDB (`results`)

| Attribut | Type | Écrit par | Remarque |
|---|---|---|---|
| `job_id` | S | API | clé de partition (UUID v4) |
| `status` | S | API puis worker | `PENDING` (API) → `DONE` ou `FAILED` (worker) |
| `filename` | S | API, worker | nom du fichier après `secure_filename` |
| `submitted_at` | S | API | date ISO 8601 UTC du dépôt |
| `processed_at` | S | worker | date ISO 8601 UTC du traitement (`DONE` ou `FAILED`) |
| `lines` | N | worker | nombre de lignes (`str.splitlines`) |
| `words` | N | worker | nombre de mots (`str.split`) |
| `bytes` | N | worker | taille du fichier en octets |
| `sha256` | S | worker | empreinte SHA-256 hexadécimale du contenu brut |
| `error` | S | worker | message d'erreur, uniquement si `status = FAILED` |

Le contenu est décodé en UTF-8 avec `errors="replace"` : un fichier binaire est compté sans faire planter le worker.

## API HTTP (port 8000)

| Route | Requête | Réponses |
|---|---|---|
| `POST /upload` | `multipart/form-data`, champ `file` (10 Mo max) | `202 {"job_id": "…"}` · `400 {"error": …}` si `file` manque · `413` si trop gros |
| `GET /status/<job_id>` | — | `200` avec l'item DynamoDB complet (nombres en entiers) · `404 {"error": …}` si inconnu |
| `GET /healthz` | — | `200 {"status": "ok", "version": APP_VERSION}` si le bucket est joignable (`head_bucket`) · `503 {"status": "error"}` sinon |
| `GET /metrics` | — | `200`, format texte Prometheus |

Ordre des écritures dans `POST /upload` : **S3 → DynamoDB `PENDING` → SQS**, puis réponse `202`.

## Gestion des erreurs du worker

| Cas | Décision |
|---|---|
| Succès | item `DONE` écrit, `delete_message`, `jobs_processed_total` + 1 |
| Fichier S3 absent (`NoSuchKey`) | erreur définitive (`PermanentError`) : item `FAILED` avec `error`, `delete_message`, `jobs_failed_total` + 1 |
| Message illisible (JSON invalide, champ manquant) | erreur passagère : `change_message_visibility(VisibilityTimeout=0)`, `jobs_failed_total` + 1 ; après 3 réceptions, SQS déplace le message dans `jobs-dlq` |

Le worker ne plante jamais à cause d'un message. Il lit la queue en long polling (`WaitTimeSeconds=10`,
`MaxNumberOfMessages=5`) et s'arrête proprement sur `SIGTERM` (moins de 15 s).

## Métriques Prometheus

| Service | Port | Métriques |
|---|---|---|
| API | 8000 (`/metrics`) | `uploads_total` (Counter), `http_requests_total{route,code}` (Counter), `upload_bytes` (Histogram, de 100 o à 10 Mo) |
| Worker | 9100 (`/metrics`) | `jobs_processed_total` (Counter), `jobs_failed_total` (Counter), `job_processing_seconds` (Histogram) |

## Configuration commune

| Variable | Défaut |
|---|---|
| `AWS_ENDPOINT_URL` | `http://floci:4566` |
| `AWS_DEFAULT_REGION` | `us-east-1` |
| `BUCKET_NAME` | `uploads` |
| `QUEUE_NAME` | `jobs` (la DLQ s'appelle `${QUEUE_NAME}-dlq`) |
| `TABLE_NAME` | `results` |
| `APP_VERSION` (API) | `dev` (fixé au build par `ARG APP_VERSION`) |
| `METRICS_PORT` (worker) | `9100` |
| `SECRETS_DIR` | `/run/secrets` |

**Secrets** : Docker secrets `aws_access_key_id` et `aws_secret_access_key`, lus dans
`/run/secrets/<nom>` (Swarm). S'ils sont absents (mode compose), l'API, le worker et l'init se
replient sur les variables d'environnement `AWS_ACCESS_KEY_ID` et `AWS_SECRET_ACCESS_KEY`
(valeur factice `test`, acceptée par Floci).

**Utilisateur** : les images API et worker tournent sous l'uid `10001`.
