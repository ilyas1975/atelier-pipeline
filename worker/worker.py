"""Worker du pipeline : consomme la queue SQS, analyse le fichier S3, écrit le résultat dans DynamoDB.

Contrat : voir docs/CONTRAT.md (source de vérité partagée avec l'API).
"""

import hashlib
import json
import logging
import os
import signal
import time
from datetime import UTC, datetime

import boto3
from botocore.config import Config
from prometheus_client import Counter, Histogram, start_http_server

BUCKET_NAME = os.environ.get("BUCKET_NAME", "uploads")
QUEUE_NAME = os.environ.get("QUEUE_NAME", "jobs")
TABLE_NAME = os.environ.get("TABLE_NAME", "results")
METRICS_PORT = int(os.environ.get("METRICS_PORT", "9100"))
SECRETS_DIR = os.environ.get("SECRETS_DIR", "/run/secrets")

logging.basicConfig(level=logging.INFO, format="%(asctime)s worker %(levelname)s %(message)s")
log = logging.getLogger("worker")

JOBS_PROCESSED = Counter("jobs_processed_total", "Jobs traités avec succès (DONE)")
JOBS_FAILED = Counter("jobs_failed_total", "Jobs en échec (FAILED définitif ou message à retenter)")
PROCESSING_SECONDS = Histogram(
    "job_processing_seconds",
    "Durée de traitement d'un message (secondes)",
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)


class PermanentError(Exception):
    """Erreur définitive (fichier absent...) : inutile de réessayer le message."""


running = True


def stop(signum, _frame):
    """SIGTERM (docker stop, rolling update) : on finit le message en cours puis on sort."""
    global running
    log.info("signal %s reçu, arrêt après le message en cours", signum)
    running = False


def read_secret(name, env_var):
    """Lit un Docker secret (/run/secrets/<name>), sinon la variable d'environnement."""
    try:
        with open(os.path.join(SECRETS_DIR, name), encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return os.environ.get(env_var)


def aws(service, kind="client"):
    """Crée un client (ou une ressource) boto3 pointant vers Floci."""
    factory = boto3.client if kind == "client" else boto3.resource
    return factory(
        service,
        endpoint_url=os.environ.get("AWS_ENDPOINT_URL"),
        region_name=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"),
        aws_access_key_id=read_secret("aws_access_key_id", "AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=read_secret("aws_secret_access_key", "AWS_SECRET_ACCESS_KEY"),
        config=Config(connect_timeout=2, read_timeout=15, retries={"max_attempts": 2}),
    )


def compute_stats(data):
    """Calcule les statistiques du contrat pour le contenu `data` (bytes)."""
    text = data.decode("utf-8", errors="replace")  # un binaire ne fait jamais planter le worker
    return {
        "lines": len(text.splitlines()),
        "words": len(text.split()),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),  # empreinte du contenu BRUT, pas du texte décodé
    }


def process(body, s3, table):
    """Traite un message SQS. Lève PermanentError si le job ne pourra jamais réussir."""
    msg = json.loads(body)  # JSON invalide : l'exception remonte -> retry puis DLQ
    job_id, bucket, key = msg["job_id"], msg["bucket"], msg["key"]
    try:
        data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except s3.exceptions.NoSuchKey as exc:
        # Le fichier n'existera jamais : réessayer ne sert à rien
        raise PermanentError(f"fichier s3://{bucket}/{key} introuvable") from exc
    stats = compute_stats(data)
    table.put_item(
        Item={
            "job_id": job_id,
            "status": "DONE",
            "filename": msg.get("filename") or key.rsplit("/", 1)[-1],
            "processed_at": datetime.now(UTC).isoformat(),
            **({"submitted_at": msg["submitted_at"]} if msg.get("submitted_at") else {}),
            **stats,
        }
    )
    log.info("job %s DONE (%d octets)", job_id, stats["bytes"])


def handle(message, sqs, queue_url, s3, table):
    """Traite un message et décide de son sort : supprimé, FAILED, ou retenté (→ DLQ)."""
    receipt = message["ReceiptHandle"]
    try:
        with PROCESSING_SECONDS.time():
            process(message["Body"], s3, table)
    except PermanentError as exc:
        # Erreur définitive : on enregistre FAILED et on retire le message (inutile de le rejouer)
        job_id = _job_id(message["Body"])
        log.warning("job %s FAILED : %s", job_id, exc)
        try:
            table.put_item(
                Item={
                    "job_id": job_id,
                    "status": "FAILED",
                    "error": str(exc),
                    "processed_at": datetime.now(UTC).isoformat(),
                }
            )
            sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt)
        except Exception as inner:  # noqa: BLE001 - si DynamoDB échoue, le message sera rejoué
            log.error("job %s : impossible d'enregistrer FAILED (%s)", job_id, inner)
        JOBS_FAILED.inc()
    except Exception as exc:  # noqa: BLE001 - le worker ne doit jamais planter
        # Erreur passagère ou message illisible : retry immédiat ; après 3 réceptions -> DLQ
        log.warning("message %s en erreur (%s), retry", message.get("MessageId"), exc)
        JOBS_FAILED.inc()
        try:
            sqs.change_message_visibility(QueueUrl=queue_url, ReceiptHandle=receipt, VisibilityTimeout=0)
        except Exception as inner:  # noqa: BLE001
            log.error("change_message_visibility impossible (%s)", inner)
    else:
        sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt)  # acquittement
        JOBS_PROCESSED.inc()


def _job_id(body):
    """job_id du message s'il est lisible, sinon « inconnu »."""
    try:
        return json.loads(body)["job_id"]
    except Exception:  # noqa: BLE001
        return "inconnu"


def get_queue_url(sqs):
    """Attend que la queue existe (l'init infra peut être en retard au démarrage)."""
    while running:
        try:
            return sqs.get_queue_url(QueueName=QUEUE_NAME)["QueueUrl"]
        except Exception as exc:  # noqa: BLE001
            log.warning("queue %s indisponible (%s), nouvel essai dans 2 s", QUEUE_NAME, exc)
            time.sleep(2)
    return None


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    start_http_server(METRICS_PORT)
    sqs, s3 = aws("sqs"), aws("s3")
    table = aws("dynamodb", "resource").Table(TABLE_NAME)
    queue_url = get_queue_url(sqs)
    log.info("en écoute sur %s, métriques sur :%d", queue_url, METRICS_PORT)
    while running:
        try:
            # Long polling : la requête attend jusqu'à 10 s qu'un message arrive (pas de boucle active)
            resp = sqs.receive_message(QueueUrl=queue_url, WaitTimeSeconds=10, MaxNumberOfMessages=5)
        except Exception as exc:  # noqa: BLE001 - Floci indisponible : on attend et on réessaie
            log.warning("receive_message impossible (%s), nouvel essai dans 2 s", exc)
            time.sleep(2)
            continue
        for message in resp.get("Messages", []):
            handle(message, sqs, queue_url, s3, table)
    log.info("arrêt propre")


if __name__ == "__main__":
    main()
