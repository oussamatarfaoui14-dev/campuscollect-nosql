"""Chaque test recoit une base MongoDB a son nom, supprimee a la fin."""
import uuid
from services.store import Store


def temp_store(test, service, name=None):
    store = Store(name or "test_" + uuid.uuid4().hex, service)
    test.addCleanup(store.client.close)
    if name is None:
        test.addCleanup(store.client.drop_database, store.name)
    return store
