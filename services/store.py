"""Transactions locales MongoDB : document, outbox et inbox dans la meme base."""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
import threading
import uuid

from pymongo import MongoClient

# Une seule instance par service : ce verrou serialise ses transactions,
# comme le faisait BEGIN IMMEDIATE, et evite les conflits d'ecriture MongoDB.
LOCK = threading.Lock()
MONGO_URL = "mongodb://mongo:27017/?replicaSet=rs0"


def now():
    return datetime.now(timezone.utc).isoformat()


class Transaction:
    """Base du service et session de la transaction en cours."""

    def __init__(self, database, session):
        self.database, self.session = database, session

    def collection(self, name):
        return self.database[name.replace("-", "_")]


class Store:
    def __init__(self, name, service, url=None):
        self.name, self.service = str(name), service
        # Les transactions multi-documents exigent un replica set.
        self.client = MongoClient(url or os.getenv("MONGO_URL", MONGO_URL), w="majority",
                                  journal=True, serverSelectionTimeoutMS=10000)
        self.database = self.client[self.name]
        self.database.outbox.create_index("eventId", unique=True)
        self.database.outbox.create_index([("sentAt", 1), ("_id", 1)])

    def ping(self):
        self.database.command("ping")

    @contextmanager
    def transaction(self):
        with LOCK, self.client.start_session() as session:
            # Validation a la sortie normale, annulation sur toute exception.
            with session.start_transaction():
                yield Transaction(self.database, session)

    @staticmethod
    def get(db, kind, identifier):
        document = db.collection(kind).find_one({"_id": identifier}, session=db.session)
        if document is None:
            return None
        del document["_id"]
        return document

    @staticmethod
    def put(db, kind, identifier, body):
        db.collection(kind).replace_one({"_id": identifier}, dict(body, _id=identifier),
                                        upsert=True, session=db.session)

    @staticmethod
    def all(db, kind):
        documents = db.collection(kind).find({}, {"_id": 0}, session=db.session).sort("_id", 1)
        return list(documents)

    def emit(self, db, name, aggregate_id, data, receivers):
        event = dict(eventId=str(uuid.uuid4()), eventVersion=1, type=name,
                     serviceEmetteur=self.service, serviceRecepteurs=receivers,
                     agregatId=aggregate_id, occurredAt=now(), data=data)
        counter = db.collection("counters").find_one_and_update(
            {"_id": "outbox"}, {"$inc": {"sequence": 1}}, upsert=True,
            return_document=True, session=db.session)
        db.collection("outbox").insert_one(
            {"_id": counter["sequence"], "eventId": event["eventId"],
             "event": event, "sentAt": None}, session=db.session)
        return event

    @staticmethod
    def next_unsent(db):
        return db.collection("outbox").find_one({"sentAt": None}, sort=[("_id", 1)],
                                                session=db.session)

    @staticmethod
    def mark_sent(db, sequence):
        db.collection("outbox").update_one({"_id": sequence}, {"$set": {"sentAt": now()}},
                                           session=db.session)

    @staticmethod
    def events(db):
        rows = db.collection("outbox").find({}, session=db.session).sort("_id", 1)
        return [row["event"] for row in rows]

    def consume(self, event, handler, after_effect=None):
        with self.transaction() as db:
            inbox = db.collection("inbox")
            if inbox.find_one({"_id": event["eventId"]}, session=db.session):
                return False
            handler(db, event)
            if after_effect:
                after_effect()
            inbox.insert_one({"_id": event["eventId"], "processedAt": now()}, session=db.session)
        return True

    def quarantine(self, message_id, payload, reason):
        with self.transaction() as db:
            db.collection("dead_letters").update_one(
                {"_id": message_id},
                {"$setOnInsert": {"payload": payload, "reason": reason, "createdAt": now()}},
                upsert=True, session=db.session)

    @staticmethod
    def operations(db):
        outbox, session = db.collection("outbox"), db.session
        letters = db.collection("dead_letters").find({}, session=session).sort("createdAt", -1).limit(20)
        return dict(
            outboxPending=outbox.count_documents({"sentAt": None}, session=session),
            outboxSent=outbox.count_documents({"sentAt": {"$ne": None}}, session=session),
            inboxProcessed=db.collection("inbox").count_documents({}, session=session),
            deadLetters=[dict(message_id=row["_id"], payload=row["payload"], reason=row["reason"],
                              created_at=row["createdAt"]) for row in letters])
