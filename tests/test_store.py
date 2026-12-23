import unittest
from support import temp_store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = temp_store(self, "commande")

    def test_aggregate_and_event_rollback_together(self):
        with self.assertRaises(RuntimeError):
            with self.store.transaction() as db:
                self.store.put(db, "commande", "1", {"statut": "PRETE"})
                self.store.emit(db, "CommandePrete", "1", {}, ["notification"])
                raise RuntimeError("panne avant commit")
        with self.store.transaction() as db:
            self.assertIsNone(self.store.get(db, "commande", "1"))
            self.assertEqual(self.store.events(db), [])

    def test_inbox_and_effect_commit_together(self):
        event = {"eventId": "e1"}
        def effect(db, _):
            self.store.put(db, "notification", "1", {"message": "prete"})
        def crash():
            raise RuntimeError("panne")
        with self.assertRaises(RuntimeError):
            self.store.consume(event, effect, crash)
        with self.store.transaction() as db:
            self.assertIsNone(self.store.get(db, "notification", "1"))
        self.assertTrue(self.store.consume(event, effect))
        self.assertFalse(self.store.consume(event, effect))


if __name__ == "__main__":
    unittest.main()
